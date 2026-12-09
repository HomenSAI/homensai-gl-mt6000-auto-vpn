/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * history.c: the switch-history journal (schema 2), a line-by-line port of native_history.History (the reference)
 * - same files, same bytes as Python and lua/history.lua. See hv_history.h and
 * docs/architecture/HISTORY-JOURNAL-2026-11-01.ru.md. Python names are kept (record, _writer_load, rebuild, ...)
 * so a reviewer can read both side by side.
 */
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "hv_canon.h"
#include "hv_history.h"

long hv_history_crash_at = 0;

static const char *const METRICS[] = {"attempts", "committed", "manual_attempts", "manual_committed", "trials_passed",
    "rollbacks", "returns", "blocked_episodes", "automatic_attempts", "automatic_committed", "server_switches",
    "channel_switches", "protocol_switches", "rate_limited_episodes", NULL};
#define N_METRICS 14
#define TWO53 9007199254740992.0

static int bad(hv_err *e, const char *code) { return hv_err_set(e, HV_REFUSED, code); }

/* ------------------------------------------------------------------------------------- value helpers */
static int isnum(const jv *v) { return v && (v->kind == JV_INT || v->kind == JV_FLOAT); }
static double dn(const jv *v) { return v->kind == JV_INT ? (double)v->u.i : v->kind == JV_FLOAT ? v->u.f : v->kind == JV_TRUE ? 1 : 0; }
static int pyint(const jv *v) { return v && v->kind == JV_INT; }
/* number or bool (Python: bool is an int subclass for == and +) */
static int numlike(const jv *v) { return v && (isnum(v) || v->kind == JV_TRUE || v->kind == JV_FALSE); }

/* Python a == b for JSON values; a missing value (NULL) is None */
static int peq(const jv *a, const jv *b)
{
    if (jv_isnone(a) || jv_isnone(b)) return jv_isnone(a) && jv_isnone(b);
    if (numlike(a) || numlike(b)) return numlike(a) && numlike(b) && dn(a) == dn(b);
    if (a->kind != b->kind) return 0;
    if (a->kind == JV_STR) return a->len == b->len && memcmp(a->u.s, b->u.s, a->len) == 0;
    if (a->kind == JV_ARR) {
        if (a->len != b->len) return 0;
        for (uint32_t i = 0; i < a->len; i++) if (!peq(a->u.a[i], b->u.a[i])) return 0;
        return 1;
    }
    if (a->len != b->len) return 0;
    for (uint32_t i = 0; i < a->len; i++) {
        jv *o = jv_getn(b, a->u.o[i].k, a->u.o[i].klen);
        if (!o || !peq(a->u.o[i].v, o)) return 0;
    }
    return 1;
}

static int str_is(const jv *v, const char *lit)
{
    size_t n = strlen(lit);
    return jv_is_str(v) && v->len == n && memcmp(v->u.s, lit, n) == 0;
}
static int str_in(const jv *v, const char *const *set)
{
    for (; *set; set++) if (str_is(v, *set)) return 1;
    return 0;
}
static int starts(const jv *v, const char *lit)
{
    size_t n = strlen(lit);
    return jv_is_str(v) && v->len >= n && memcmp(v->u.s, lit, n) == 0;
}
static int all_digits(const char *s, size_t n)
{
    if (!n) return 0;
    for (size_t i = 0; i < n; i++) if (s[i] < '0' || s[i] > '9') return 0;
    return 1;
}
/* CODE: ^[A-Z0-9_-]{1,96}$ */
static int is_code(const jv *v)
{
    if (!jv_is_str(v) || v->len < 1 || v->len > 96) return 0;
    for (uint32_t i = 0; i < v->len; i++) {
        char c = v->u.s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) return 0;
    }
    return 1;
}
/* PROFILE: openvpn:[0-9]+_[0-9]+ | wireguard:peer_[0-9]+ */
static int is_profile(const jv *v)
{
    if (!jv_is_str(v)) return 0;
    const char *s = v->u.s;
    size_t n = v->len;
    if (n > 15 && memcmp(s, "wireguard:peer_", 15) == 0) return all_digits(s + 15, n - 15);
    if (n > 8 && memcmp(s, "openvpn:", 8) == 0) {
        const char *u = memchr(s + 8, '_', n - 8);
        if (!u) return 0;
        return all_digits(s + 8, (size_t)(u - s - 8)) && all_digits(u + 1, n - (size_t)(u - s) - 1);
    }
    return 0;
}
/* (?:wgclient|ovpnclient)<first>[0-9]{0,max-1}: first_nonzero -> [1-9] first */
static int iface_ok(const jv *v, int first_nonzero, size_t max)
{
    if (!jv_is_str(v)) return 0;
    const char *s = v->u.s;
    size_t n = v->len, p;
    if (n >= 8 && memcmp(s, "wgclient", 8) == 0) p = 8;
    else if (n >= 10 && memcmp(s, "ovpnclient", 10) == 0) p = 10;
    else return 0;
    if (n - p < 1 || n - p > max || !all_digits(s + p, n - p)) return 0;
    return !first_nonzero || s[p] != '0';
}
static int hex32(const jv *v)
{
    if (!jv_is_str(v) || v->len != 32) return 0;
    for (int i = 0; i < 32; i++) {
        char c = v->u.s[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;
    }
    return 1;
}
/* [A-Za-z0-9_]{1,64} */
static int order_word(const jv *v)
{
    if (!jv_is_str(v) || v->len < 1 || v->len > 64) return 0;
    for (uint32_t i = 0; i < v->len; i++) {
        char c = v->u.s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return 0;
    }
    return 1;
}
static int metric_index(const jv *v)
{
    for (int i = 0; METRICS[i]; i++) if (str_is(v, METRICS[i])) return i;
    return -1;
}
/* Python `needle in container`: list (element ==), str (substring), dict (key); other -> -1 (TypeError) */
static int py_in(const char *needle, const jv *c)
{
    size_t n = strlen(needle);
    if (!c) return -1;
    if (c->kind == JV_ARR) {
        for (uint32_t i = 0; i < c->len; i++) if (str_is(c->u.a[i], needle)) return 1;
        return 0;
    }
    if (c->kind == JV_STR) return n <= c->len && memmem(c->u.s, c->len, needle, n) != NULL;
    if (c->kind == JV_OBJ) return jv_getn(c, needle, n) != NULL;
    return -1;
}
/* Python x + k for an int/float/bool x (bool + int is int) */
static jv *num_add(hv_arena *a, const jv *x, long long k)
{
    if (x->kind == JV_FLOAT) return jv_float(a, x->u.f + (double)k);
    return jv_int(a, (int64_t)dn(x) + k);
}
static jv *new_obj_copy(hv_arena *a, const jv *src) /* dict(src) */
{
    jv *o = jv_obj(a);
    if (jv_is_obj(src)) for (uint32_t i = 0; i < src->len; i++) jv_append_pair(a, o, src->u.o[i].k, src->u.o[i].klen, src->u.o[i].v);
    return o;
}

/* local dates (time.strftime(fmt, time.localtime(t))): floor of t like Python */
static int localdate(double t, const char *fmt, char *out, size_t n, hv_err *e)
{
    double f = floor(t);
    if (!(f >= -6e10 && f <= 2.5e11)) return bad(e, "HISTORY-CLOCK");
    time_t tt = (time_t)f;
    struct tm tm;
    if (!localtime_r(&tt, &tm) || strftime(out, n, fmt, &tm) == 0) return bad(e, "HISTORY-CLOCK");
    return 0;
}

static char *encode(hv_arena *a, const jv *v, size_t *len, hv_err *e)
{
    char *s = hv_canon_encode_a(a, v, len, e);
    if (!s) hv_err_set(e, HV_REFUSED, "HISTORY-VALUE");
    return s;
}

/* -------------------------------------------------------------------------------------------- files */
static int crash_step(void)
{
    if (hv_history_crash_at > 0 && --hv_history_crash_at == 0) return 1;
    return 0;
}

static int is_symlink(const char *path)
{
    struct stat st;
    return lstat(path, &st) == 0 && S_ISLNK(st.st_mode);
}

static int ensure_dir(const hv_history *h, hv_err *e)
{
    /* Path.mkdir(mode=0o700, parents=True, exist_ok=True) */
    char tmp[sizeof h->dir];
    snprintf(tmp, sizeof tmp, "%s", h->dir);
    for (char *p = tmp + 1; *p; p++) {
        if (*p != '/') continue;
        *p = 0;
        if (mkdir(tmp, 0700) < 0 && errno != EEXIST) return bad(e, "HISTORY-IO");
        *p = '/';
    }
    if (mkdir(tmp, 0700) < 0 && errno != EEXIST) return bad(e, "HISTORY-IO");
    return 0;
}

static int path_guard(const hv_history *h, const char *path, hv_err *e)
{
    if (ensure_dir(h, e) < 0) return -1;
    if (is_symlink(path) || is_symlink(h->dir)) return bad(e, "HISTORY-PATH");
    return 0;
}

static int fsync_dir(const char *dir)
{
    int fd = open(dir, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -1;
    int rc = fsync(fd);
    close(fd);
    return rc;
}

static int write_all(int fd, const char *p, size_t n)
{
    while (n) {
        ssize_t w = write(fd, p, n);
        if (w < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        p += w;
        n -= (size_t)w;
    }
    return 0;
}

/* atomic_bytes: unique pending file in the same directory, fsync, rename, fsync of the directory */
static int atomic_bytes(const hv_history *h, const char *path, const char *raw, size_t n, hv_err *e)
{
    if (path_guard(h, path, e) < 0) return -1;
    if (crash_step()) return bad(e, "HISTORY-CRASH");
    const char *name = strrchr(path, '/');
    name = name ? name + 1 : path;
    char pending[700];
    snprintf(pending, sizeof pending, "%s/.%s.XXXXXX.pending", h->dir, name);
    int fd = mkstemps(pending, 8);
    if (fd < 0) return bad(e, "HISTORY-IO");
    if (write_all(fd, raw, n) < 0 || fsync(fd) < 0) {
        close(fd);
        unlink(pending);
        return bad(e, "HISTORY-IO");
    }
    if (close(fd) < 0 || rename(pending, path) < 0) {
        unlink(pending);
        return bad(e, "HISTORY-IO");
    }
    if (fsync_dir(h->dir) < 0) return bad(e, "HISTORY-IO");
    return 0;
}

/* append_bytes: one archive line, O_APPEND + fsync (+ the directory when the file is new) */
static int append_bytes(const hv_history *h, const char *path, const char *raw, size_t n, hv_err *e)
{
    if (path_guard(h, path, e) < 0) return -1;
    struct stat st;
    int created = lstat(path, &st) != 0;
    int crash = crash_step();
    int fd = open(path, O_WRONLY | O_APPEND | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return bad(e, "HISTORY-IO");
    if (crash) { /* a power cut in the middle of the append: half a line */
        (void)write_all(fd, raw, n / 2);
        close(fd);
        return bad(e, "HISTORY-CRASH");
    }
    if (write_all(fd, raw, n) < 0 || fsync(fd) < 0) {
        close(fd);
        return bad(e, "HISTORY-IO");
    }
    close(fd);
    if (created && fsync_dir(h->dir) < 0) return bad(e, "HISTORY-IO");
    return 0;
}

static int replace_file(const hv_history *h, const char *from, const char *to, hv_err *e)
{
    if (crash_step()) return bad(e, "HISTORY-CRASH");
    if (rename(from, to) < 0) return bad(e, "HISTORY-IO");
    return 0;
}

enum { RD_OK = 0, RD_ABSENT, RD_SYMLINK, RD_TOOBIG, RD_ERROR };
/* whole file, at most limit bytes (a bigger one is RD_TOOBIG, never read) */
static int read_file(hv_arena *a, const char *path, size_t limit, char **out, size_t *len)
{
    struct stat st;
    if (lstat(path, &st) != 0) return errno == ENOENT || errno == ENOTDIR ? RD_ABSENT : RD_ERROR;
    if (S_ISLNK(st.st_mode)) return RD_SYMLINK;
    if ((unsigned long long)st.st_size > limit) return RD_TOOBIG;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) return RD_ERROR;
    size_t cap = (size_t)st.st_size + 1, n = 0;
    if (cap > limit + 1) cap = limit + 1;
    char *buf = hv_alloc(a, cap + 1);
    for (;;) {
        ssize_t r = read(fd, buf + n, cap - n);
        if (r < 0) {
            if (errno == EINTR) continue;
            close(fd);
            return RD_ERROR;
        }
        if (r == 0) break;
        n += (size_t)r;
        if (n >= cap) { /* grew while reading: refuse beyond the limit */
            close(fd);
            return n > limit ? RD_TOOBIG : RD_ERROR;
        }
    }
    close(fd);
    buf[n] = 0;
    *out = buf;
    *len = n;
    return RD_OK;
}

static int file_exists(const char *path) /* os.lstat succeeds */
{
    struct stat st;
    return lstat(path, &st) == 0;
}

/* ---------------------------------------------------------------------------------------- layout */
static int envelope_bytes(hv_arena *a, const char *raw, size_t n, int schema, char **out, size_t *len)
{
    char hex[65], mid[40];
    hv_sha256_hex(raw, n, hex);
    size_t mn = (size_t)snprintf(mid, sizeof mid, ",\"schema\":%d,\"sha256\":\"", schema);
    size_t total = 8 + n + mn + 64 + 2;
    char *p = hv_alloc(a, total + 1);
    memcpy(p, "{\"data\":", 8);
    memcpy(p + 8, raw, n);
    memcpy(p + 8 + n, mid, mn);
    memcpy(p + 8 + n + mn, hex, 64);
    memcpy(p + 8 + n + mn + 64, "\"}", 2);
    *out = p;
    *len = total;
    return 0;
}

static int state_bytes(hv_arena *a, const jv *state, char **out, size_t *len, hv_err *e)
{
    size_t n;
    char *raw = encode(a, state, &n, e);
    if (!raw) return -1;
    return envelope_bytes(a, raw, n, 2, out, len);
}

int hv_history_archive_line(hv_arena *a, const jv *event, char **line, size_t *len, hv_err *e)
{
    size_t n;
    char *text = encode(a, event, &n, e);
    if (!text) return -1;
    char *p = hv_alloc(a, n + 67);
    hv_sha256_hex(text, n, p);
    p[64] = ' ';
    memcpy(p + 65, text, n);
    p[65 + n] = '\n';
    *line = p;
    *len = n + 66;
    return 0;
}

/* the first '"sequence":<digits>[,}]' of a body (Python SEQUENCE.search); digits length via *dn, -1 if none */
static const char *find_sequence(const char *s, size_t n, size_t *dlen)
{
    static const char key[] = "\"sequence\":";
    const size_t kn = sizeof key - 1;
    const char *p = s, *end = s + n;
    while ((size_t)(end - p) >= kn) {
        const char *hit = memmem(p, (size_t)(end - p), key, kn);
        if (!hit) return NULL;
        const char *d = hit + kn, *q = d;
        while (q < end && *q >= '0' && *q <= '9') q++;
        if (q > d && q < end && (*q == ',' || *q == '}')) {
            *dlen = (size_t)(q - d);
            return d;
        }
        p = hit + 1;
    }
    return NULL;
}

size_t hv_history_archive_entries(hv_arena *a, const char *raw, size_t n, hv_archive_entry **out)
{
    size_t count = 0, cap = 0;
    hv_archive_entry *list = NULL;
    const char *p = raw, *end = raw + n;
    while (p < end) {
        const char *nl = memchr(p, '\n', (size_t)(end - p));
        if (!nl) break; /* the torn piece after the last newline */
        size_t len = (size_t)(nl - p);
        const char *piece = p;
        p = nl + 1;
        if (len < HV_HISTORY_LINE_OVERHEAD || piece[64] != ' ') continue;
        char hex[65];
        hv_sha256_hex(piece + 65, len - 65, hex);
        if (memcmp(hex, piece, 64) != 0) continue;
        size_t dl = 0;
        const char *d = find_sequence(piece + 65, len - 65, &dl);
        if (!d || dl > 16) continue;
        double seq = 0;
        for (size_t i = 0; i < dl; i++) seq = seq * 10 + (d[i] - '0');
        if (count == cap) {
            size_t ncap = cap ? cap * 2 : 64;
            hv_archive_entry *grown = hv_alloc(a, ncap * sizeof *grown);
            if (count) memcpy(grown, list, count * sizeof *grown);
            list = grown;
            cap = ncap;
        }
        list[count].sequence = seq;
        list[count].line = piece;
        list[count].len = len + 1;
        count++;
    }
    *out = list;
    return count;
}

/* ------------------------------------------------------------------- double -> pointer map (last wins) */
typedef struct dmap { double *keys; void **vals; unsigned char *used; size_t cap; } dmap;
static void dmap_init(hv_arena *a, dmap *m, size_t n)
{
    size_t cap = 16;
    while (cap < n * 2 + 1) cap *= 2;
    m->cap = cap;
    m->keys = hv_alloc(a, cap * sizeof(double));
    m->vals = hv_alloc(a, cap * sizeof(void *));
    m->used = hv_alloc(a, cap);
}
static size_t dmap_slot(const dmap *m, double k)
{
    uint64_t bits;
    double z = k == 0 ? 0 : k; /* -0.0 == 0.0 */
    memcpy(&bits, &z, sizeof bits);
    bits ^= bits >> 29;
    bits *= 0x9E3779B97F4A7C15ull;
    size_t i = (size_t)(bits >> 17) & (m->cap - 1);
    while (m->used[i] && m->keys[i] != k) i = (i + 1) & (m->cap - 1);
    return i;
}
static void dmap_put(dmap *m, double k, void *v)
{
    size_t i = dmap_slot(m, k);
    m->used[i] = 1;
    m->keys[i] = k;
    m->vals[i] = v;
}
static void *dmap_get(const dmap *m, double k)
{
    size_t i = dmap_slot(m, k);
    return m->used[i] ? m->vals[i] : NULL;
}

/* -------------------------------------------------------------------------------------- checks */
static int check_metrics(const jv *v, hv_err *e)
{
    if (!jv_is_arr(v) || v->len > N_METRICS) return bad(e, "HISTORY-COUNTERS");
    for (uint32_t i = 0; i < v->len; i++) if (metric_index(v->u.a[i]) < 0) return bad(e, "HISTORY-COUNTERS");
    return 0;
}

static int bounded_int(const jv *v) { return pyint(v) && v->u.i >= 0 && (double)v->u.i < TWO53; }

static int check_common(const jv *data, size_t rows, hv_err *e)
{
    jv *months = jv_get(data, "months"), *seq = jv_get(data, "sequence");
    if (!jv_is_obj(months) || !bounded_int(seq)) return bad(e, "HISTORY-SCHEMA");
    static const char *const AF[] = {"id", "episode", "source", "target", "terminal", NULL};
    static const char *const RF[] = {"id", "source", "trial", "closed", NULL};
    const char *const *specs[2] = {AF, RF};
    const char *names[2] = {"active_attempt", "retry_episode"};
    for (int s = 0; s < 2; s++) {
        jv *m = jv_get(data, names[s]);
        if (!m || jv_is_empty_obj(m)) continue;
        if (!jv_is_obj(m)) return bad(e, "HISTORY-METADATA");
        size_t nf = 0;
        for (const char *const *f = specs[s]; *f; f++, nf++) if (!jv_get(m, *f)) return bad(e, "HISTORY-METADATA");
        if (m->len != nf) return bad(e, "HISTORY-METADATA");
        for (const char *const *f = specs[s]; *f; f++) {
            jv *x = jv_get(m, *f);
            if (!strcmp(*f, "id") || !strcmp(*f, "episode")) {
                if (!pyint(x) || x->u.i < 1 || x->u.i > seq->u.i) return bad(e, "HISTORY-METADATA");
            } else if (!strcmp(*f, "source") || !strcmp(*f, "target")) {
                if (!jv_is_null(x) && !is_profile(x)) return bad(e, "HISTORY-METADATA");
            } else if (!jv_is_bool(x)) return bad(e, "HISTORY-METADATA");
        }
    }
    jv *days = jv_get(data, "days");
    if (rows > 10000 || months->len > 1200 || (days && !jv_is_obj(days)) || (days && days->len > 400)) return bad(e, "HISTORY-BOUNDS");
    if (numlike(jv_get(data, "counter_version")) && jv_get(data, "counter_version")->kind != JV_TRUE &&
        dn(jv_get(data, "counter_version")) == 2) {
        const char *cn[2] = {"totals", "counted"};
        for (int i = 0; i < 2; i++) {
            jv *values = jv_get(data, cn[i]);
            if (!jv_is_obj(values)) return bad(e, "HISTORY-COUNTERS");
            for (uint32_t k = 0; k < values->len; k++) {
                jv key = {.kind = JV_STR, .len = values->u.o[k].klen, .u.s = values->u.o[k].k};
                if (metric_index(&key) < 0 || !bounded_int(values->u.o[k].v)) return bad(e, "HISTORY-COUNTERS");
            }
        }
    }
    return 0;
}

static int counter_version2(const jv *data)
{
    jv *cv = jv_get(data, "counter_version");
    return isnum(cv) && dn(cv) == 2;
}

static int check_state(const hv_history *h, const jv *state, hv_err *e)
{
    jv *tail = jv_get(state, "tail"), *index = jv_get(state, "index");
    if (!jv_is_arr(tail) || !jv_is_arr(index) || (int)tail->len > h->tail || tail->len > index->len || jv_get(state, "events"))
        return bad(e, "HISTORY-SCHEMA");
    if (check_common(state, index->len, e) < 0) return -1;
    if (!counter_version2(state)) return bad(e, "HISTORY-COUNTERS");
    if (!bounded_int(jv_get(state, "archive_lines")) || !bounded_int(jv_get(state, "archive_bytes"))) return bad(e, "HISTORY-SCHEMA");
    jv *gap = jv_get(state, "archive_gap");
    if (gap && !bounded_int(gap)) return bad(e, "HISTORY-SCHEMA");
    int64_t previous = 0, sequence = jv_get(state, "sequence")->u.i;
    for (uint32_t i = 0; i < index->len; i++) {
        jv *row = index->u.a[i];
        if (!jv_is_arr(row) || row->len != 4 || !pyint(row->u.a[0]) || !(previous < row->u.a[0]->u.i && row->u.a[0]->u.i <= sequence) ||
            !isnum(row->u.a[1]) || !isfinite(dn(row->u.a[1])) || !pyint(row->u.a[3]) ||
            !(HV_HISTORY_LINE_OVERHEAD < row->u.a[3]->u.i && (double)row->u.a[3]->u.i < TWO53))
            return bad(e, "HISTORY-SCHEMA");
        if (!jv_is_null(row->u.a[2]) && check_metrics(row->u.a[2], e) < 0) return -1;
        previous = row->u.a[0]->u.i;
    }
    size_t offset = index->len - tail->len;
    for (uint32_t i = 0; i < tail->len; i++) {
        jv *row = tail->u.a[i];
        if (!jv_is_obj(row) || !numlike(jv_get(row, "sequence")) ||
            dn(jv_get(row, "sequence")) != (double)index->u.a[offset + i]->u.a[0]->u.i)
            return bad(e, "HISTORY-SCHEMA");
        jv *cm = jv_get(row, "counted_metrics");
        if (cm && check_metrics(cm, e) < 0) return -1;
    }
    return 0;
}

static jv *empty_data(hv_arena *a)
{
    jv *d = jv_obj(a);
    jv_set(a, d, "sequence", jv_int(a, 0));
    jv_set(a, d, "events", jv_arr(a));
    jv_set(a, d, "months", jv_obj(a));
    jv_set(a, d, "last_key", jv_null());
    jv_set(a, d, "last_time", jv_null());
    jv_set_s(a, d, "timezone", "Europe/Berlin");
    return d;
}

enum { K_NEW = 0, K_V1, K_V2 };

/* _read: (kind, value, raw) from the main file, else the backup; HISTORY-CORRUPT when one exists but neither reads */
static int read_history(hv_history *h, hv_arena *a, int *kind, jv **value, char **raw, size_t *rawlen, hv_err *e)
{
    int found = 0;
    const char *paths[2] = {h->path, h->backup};
    for (int idx = 0; idx < 2; idx++) {
        char *text = NULL;
        size_t n = 0;
        int rd = read_file(a, paths[idx], HV_HISTORY_READ_BYTES, &text, &n);
        if (rd == RD_SYMLINK || rd == RD_ABSENT) continue;
        found = 1;
        if (rd != RD_OK) continue;
        hv_err ignore;
        hv_err_clear(&ignore);
        jv *env = hv_canon_decode(a, text, n, &ignore);
        if (!jv_is_obj(env)) continue;
        jv *data = jv_get(env, "data"), *schema = jv_get(env, "schema");
        if (!data) continue;
        int sv = 0;
        if (schema && schema->kind == JV_TRUE) sv = 1;
        else if (isnum(schema) && (dn(schema) == 1 || dn(schema) == 2)) sv = (int)dn(schema);
        if (!sv || !jv_is_obj(data)) continue;
        size_t dl;
        char *enc = hv_canon_encode_a(a, data, &dl, &ignore);
        if (!enc) continue;
        char hex[65];
        hv_sha256_hex(enc, dl, hex);
        if (!str_is(jv_get(env, "sha256"), hex)) continue;
        if (sv == 2) {
            if (check_state(h, data, &ignore) < 0) continue;
        } else {
            jv *events = jv_get(data, "events");
            if (!jv_is_arr(events)) continue;
            if (check_common(data, events->len, &ignore) < 0) continue;
            if (counter_version2(data)) {
                int ok = 1;
                for (uint32_t i = 0; ok && i < events->len; i++) {
                    jv *row = events->u.a[i];
                    int in = py_in("counted_metrics", row);
                    if (in < 0) ok = 0;
                    else if (in) ok = jv_is_obj(row) && check_metrics(jv_get(row, "counted_metrics"), &ignore) == 0;
                }
                if (!ok) continue;
            }
        }
        h->restored = idx == 1;
        *kind = sv == 2 ? K_V2 : K_V1;
        *value = data;
        if (raw) *raw = text;
        if (rawlen) *rawlen = n;
        return 0;
    }
    if (found) return bad(e, "HISTORY-CORRUPT");
    *kind = K_NEW;
    *value = empty_data(a);
    if (raw) *raw = NULL;
    if (rawlen) *rawlen = 0;
    return 0;
}

/* _read_archive: b'' when absent, a symlink, oversize or unreadable */
static void read_archive(const hv_history *h, hv_arena *a, char **raw, size_t *n)
{
    if (read_file(a, h->archive, HV_HISTORY_ARCHIVE_READ_BYTES, raw, n) != RD_OK) {
        *raw = "";
        *n = 0;
    }
}

/* tail rows by sequence: row['sequence'] must be a number (Python: a dict key) */
static int tail_map(hv_arena *a, const jv *tail, dmap *m, hv_err *e)
{
    dmap_init(a, m, tail->len);
    for (uint32_t i = 0; i < tail->len; i++) {
        jv *row = tail->u.a[i];
        jv *s = jv_is_obj(row) ? jv_get(row, "sequence") : NULL;
        if (!numlike(s)) return bad(e, "HISTORY-VALUE");
        dmap_put(m, dn(s), row);
    }
    return 0;
}

/* found lines of the archive for the index rows missing in the tail (last occurrence wins) */
static int archive_found(const hv_history *h, hv_arena *a, const jv *index, const dmap *tail, dmap *found, hv_err *e)
{
    size_t wanted = 0;
    for (uint32_t i = 0; i < index->len; i++) {
        jv *row = index->u.a[i];
        if (!jv_is_arr(row) || row->len < 1 || !numlike(row->u.a[0])) return bad(e, "HISTORY-VALUE");
        if (!dmap_get(tail, dn(row->u.a[0]))) wanted++;
    }
    dmap_init(a, found, wanted);
    if (!wanted) return 0;
    char *raw;
    size_t n;
    read_archive(h, a, &raw, &n);
    hv_archive_entry *list;
    size_t count = hv_history_archive_entries(a, raw, n, &list);
    dmap want;
    dmap_init(a, &want, wanted);
    for (uint32_t i = 0; i < index->len; i++) {
        double s = dn(index->u.a[i]->u.a[0]);
        if (!dmap_get(tail, s)) dmap_put(&want, s, (void *)1);
    }
    for (size_t i = 0; i < count; i++)
        if (dmap_get(&want, list[i].sequence)) dmap_put(found, list[i].sequence, &list[i]);
    return 0;
}

static jv *events_of(hv_history *h, hv_arena *a, const jv *state, hv_err *e)
{
    jv *tail = jv_get(state, "tail"), *index = jv_get(state, "index");
    dmap tm, found;
    if (tail_map(a, tail, &tm, e) < 0 || archive_found(h, a, index, &tm, &found, e) < 0) return NULL;
    jv *events = jv_arr(a);
    for (uint32_t i = 0; i < index->len; i++) {
        double s = dn(index->u.a[i]->u.a[0]);
        jv *row = dmap_get(&tm, s);
        if (row) { jv_push(a, events, row); continue; }
        hv_archive_entry *entry = dmap_get(&found, s);
        if (!entry) continue;
        hv_err ignore;
        hv_err_clear(&ignore);
        jv *event = hv_canon_decode(a, entry->line + 65, entry->len - 66, &ignore);
        if (jv_is_obj(event) && numlike(jv_get(event, "sequence")) && dn(jv_get(event, "sequence")) == s) jv_push(a, events, event);
    }
    return events;
}

typedef struct line_t { char *p; size_t n; } line_t;

/* state_of: schema-1 data (with events) -> state + archive lines (events shared, not copied) */
static int state_of(const hv_history *h, hv_arena *a, const jv *data, jv **state_out, line_t **lines_out, size_t *nlines, hv_err *e)
{
    jv *state = jv_obj(a);
    for (uint32_t i = 0; i < data->len; i++) {
        const jv_pair *p = &data->u.o[i];
        if (p->klen == 6 && memcmp(p->k, "events", 6) == 0) continue;
        jv_append_pair(a, state, p->k, p->klen, p->v);
    }
    jv *events = jv_get(data, "events");
    if (!jv_is_arr(events)) return bad(e, "HISTORY-VALUE");
    line_t *lines = hv_alloc(a, (events->len + 1) * sizeof *lines);
    jv *index = jv_arr(a);
    long long total = 0;
    for (uint32_t i = 0; i < events->len; i++) {
        jv *row = events->u.a[i];
        if (!jv_is_obj(row) || !jv_get(row, "sequence") || !jv_get(row, "time")) return bad(e, "HISTORY-VALUE");
        if (hv_history_archive_line(a, row, &lines[i].p, &lines[i].n, e) < 0) return -1;
        total += (long long)lines[i].n;
        jv *r = jv_arr(a);
        jv *cm = jv_get(row, "counted_metrics");
        jv_push(a, r, jv_get(row, "sequence"));
        jv_push(a, r, jv_get(row, "time"));
        jv_push(a, r, cm ? cm : jv_null());
        jv_push(a, r, jv_int(a, (int64_t)lines[i].n));
        jv_push(a, index, r);
    }
    jv *tail = jv_arr(a);
    size_t from = events->len > (uint32_t)h->tail ? events->len - (uint32_t)h->tail : 0;
    for (size_t i = from; i < events->len; i++) jv_push(a, tail, events->u.a[i]);
    jv_set(a, state, "tail", tail);
    jv_set(a, state, "index", index);
    jv_set(a, state, "archive_lines", jv_int(a, (int64_t)events->len));
    jv_set(a, state, "archive_bytes", jv_int(a, total));
    *state_out = state;
    if (lines_out) *lines_out = lines;
    if (nlines) *nlines = events->len;
    return 0;
}

static char *join_lines(hv_arena *a, const line_t *lines, size_t n, size_t *len)
{
    size_t total = 0;
    for (size_t i = 0; i < n; i++) total += lines[i].n;
    char *out = hv_alloc(a, total + 1);
    size_t at = 0;
    for (size_t i = 0; i < n; i++) {
        memcpy(out + at, lines[i].p, lines[i].n);
        at += lines[i].n;
    }
    *len = total;
    return out;
}

/* ----------------------------------------------------------------------------------- the writer */
/* all(not item.get(k) or item[k] == active.get(k) for k in ('source', 'target')) */
static int matches_active(const jv *item, const jv *active)
{
    const char *roles[2] = {"source", "target"};
    for (int k = 0; k < 2; k++) {
        jv *x = jv_get(item, roles[k]);
        if (jv_truthy(x) && !peq(x, jv_get(active, roles[k]))) return 0;
    }
    return 1;
}

/* correlate(data, item) -> active, episode (copies) */
static int correlate(hv_arena *a, const jv *data, jv *item, jv **active_out, jv **episode_out, hv_err *e)
{
    jv *aa = jv_get(data, "active_attempt"), *re = jv_get(data, "retry_episode");
    jv *active = new_obj_copy(a, jv_truthy(aa) ? aa : NULL);
    jv *episode = new_obj_copy(a, jv_truthy(re) ? re : NULL);
    if ((aa && jv_truthy(aa) && !jv_is_obj(aa)) || (re && jv_truthy(re) && !jv_is_obj(re))) return bad(e, "HISTORY-VALUE");
    if (jv_is_false(jv_get(item, "route_changed")) || jv_is_true(jv_get(item, "activation_reapply"))) {
        if (jv_is_true(jv_get(item, "transition_completed")) && str_is(jv_get(item, "transition_outcome"), "refused") &&
            active->len && matches_active(item, active)) {
            jv *id = jv_get(active, "id"), *ep = jv_get(active, "episode");
            if (!id || !ep) return bad(e, "HISTORY-VALUE");
            jv_set(a, item, "attempt_id", id);
            jv_set(a, item, "retry_episode_id", ep);
            jv_set_b(a, active, "terminal", 1);
        }
        *active_out = active;
        *episode_out = episode;
        return 0;
    }
    jv *codes = jv_get(item, "codes");
    int trial_passed = py_in("TRIAL-PASSED", codes) == 1;
    jv *st = jv_get(item, "state");
    int prepare = str_is(st, "ARMED") && !trial_passed;
    int restoring = str_is(st, "RESTORING") && jv_is_true(jv_get(item, "transition_metadata_present")) &&
                    jv_is_true(jv_get(item, "route_changed"));
    int starting = prepare || str_is(st, "APPLYING") || (restoring && (!active->len || jv_truthy(jv_get(active, "terminal"))));
    jv *rows = jv_get(data, "events") ? jv_get(data, "events") : jv_get(data, "tail");
    jv *prior = NULL;
    if (rows && rows->len) {
        jv *last = rows->u.a[rows->len - 1];
        prior = jv_is_obj(last) ? jv_get(last, "state") : NULL;
        if (!prior) return bad(e, "HISTORY-VALUE");
    }
    if (starting && (!active->len || jv_truthy(jv_get(active, "terminal")) || !(str_is(prior, "ARMED") || str_is(prior, "APPLYING")) ||
                     !peq(jv_get(active, "source"), jv_get(item, "source")) || !peq(jv_get(active, "target"), jv_get(item, "target")))) {
        jv *seq = jv_get(data, "sequence");
        jv *sequence = jv_int(a, seq->u.i + 1);
        jv *origin = jv_get(item, "from_profile_id");
        if (!origin) origin = jv_get(item, "source");
        if (!origin) origin = jv_null();
        jv *trial = jv_get(item, "trial");
        if (!episode->len || jv_truthy(jv_get(episode, "closed")) || !peq(jv_get(episode, "source"), origin) ||
            !peq(jv_get(episode, "trial"), trial)) {
            episode = jv_obj(a);
            jv_set(a, episode, "id", sequence);
            jv_set(a, episode, "source", origin);
            jv_set(a, episode, "trial", trial);
            jv_set_b(a, episode, "closed", 0);
        }
        jv *ep_id = jv_get(episode, "id");
        if (!ep_id) return bad(e, "HISTORY-VALUE");
        jv *src = jv_get(item, "source"), *tgt = jv_get(item, "target");
        active = jv_obj(a);
        jv_set(a, active, "id", sequence);
        jv_set(a, active, "episode", ep_id);
        jv_set(a, active, "source", src ? src : jv_null());
        jv_set(a, active, "target", tgt ? tgt : jv_null());
        jv_set_b(a, active, "terminal", 0);
    }
    if (active->len && matches_active(item, active)) {
        jv *id = jv_get(active, "id"), *ep = jv_get(active, "episode");
        if (!id || !ep) return bad(e, "HISTORY-VALUE");
        jv_set(a, item, "attempt_id", id);
        jv_set(a, item, "retry_episode_id", ep);
        static const char *const TERMINAL[] = {"COMMITTED", "ROLLED-BACK", "BLOCKED", "STOPPED", "EXPIRED", "STOPPED-ON-RESERVE", NULL};
        if (jv_is_true(jv_get(item, "transition_completed")) || str_in(st, TERMINAL) || trial_passed) jv_set_b(a, active, "terminal", 1);
        static const char *const CLOSING[] = {"committed", "restored", NULL};
        if (str_in(jv_get(item, "transition_outcome"), CLOSING) || str_is(st, "COMMITTED") || trial_passed) jv_set_b(a, episode, "closed", 1);
    }
    *active_out = active;
    *episode_out = episode;
    return 0;
}

/* data.setdefault(key, {}) that must be a dict */
static jv *setdefault_obj(hv_arena *a, jv *data, const char *key, hv_err *e)
{
    jv *v = jv_get(data, key);
    if (!v) {
        v = jv_obj(a);
        jv_set(a, data, key, v);
    }
    if (!jv_is_obj(v)) { bad(e, "HISTORY-VALUE"); return NULL; }
    return v;
}

/* item['trial'] truthiness; -1 when missing (KeyError) */
static int item_trial(const jv *item)
{
    jv *t = jv_get(item, "trial");
    return t ? jv_truthy(t) : -1;
}

typedef struct counter_ctx {
    hv_arena *a;
    jv *data, *seen, *recorded;
    jv *totals[3];
    hv_err *e;
} counter_ctx;

/* add(metric, unique): 1 counted, 0 skipped, -1 refused */
static int add_metric(counter_ctx *c, const char *metric, const jv *unique)
{
    if (unique) {
        jv *old = jv_get(c->seen, metric);
        double prev = 0;
        if (old) {
            if (!numlike(old)) return bad(c->e, "HISTORY-VALUE");
            prev = dn(old);
        }
        if (dn(unique) <= prev) return 0;
        jv_set(c->a, c->seen, metric, (jv *)unique);
    }
    for (int i = 0; i < 3; i++) {
        jv *cur = jv_get(c->totals[i], metric);
        if (cur && !numlike(cur)) return bad(c->e, "HISTORY-VALUE");
        jv_set(c->a, c->totals[i], metric, cur ? num_add(c->a, cur, 1) : jv_int(c->a, 1));
    }
    jv_push(c->a, c->recorded, jv_str(c->a, metric));
    return 1;
}

static int counters(hv_arena *a, jv *data, const jv *item, jv **recorded_out, hv_err *e)
{
    jv *st = jv_get(item, "state");
    jv *seqv = jv_get(item, "sequence");
    if (!st || !seqv) return bad(e, "HISTORY-VALUE");
    jv *identity = jv_get(item, "attempt_id");
    if (!identity) identity = seqv;
    counter_ctx c = {.a = a, .data = data, .recorded = jv_arr(a), .e = e};
    c.seen = setdefault_obj(a, data, "counted", e);
    if (!c.seen) return -1;
    jv *t = jv_get(item, "time");
    if (!isnum(t)) return bad(e, "HISTORY-VALUE");
    char month[64], day[64];
    if (localdate(dn(t), "%Y-%m", month, sizeof month, e) < 0 || localdate(dn(t), "%Y-%m-%d", day, sizeof day, e) < 0) return -1;
    jv *months = jv_get(data, "months");
    if (!jv_is_obj(months)) return bad(e, "HISTORY-VALUE");
    c.totals[0] = setdefault_obj(a, data, "totals", e);
    if (!c.totals[0]) return -1;
    c.totals[1] = setdefault_obj(a, months, month, e);
    if (!c.totals[1]) return -1;
    jv *days = setdefault_obj(a, data, "days", e);
    if (!days) return -1;
    c.totals[2] = setdefault_obj(a, days, day, e);
    if (!c.totals[2]) return -1;
    jv *codes = jv_get(item, "codes");
    if (!codes) return bad(e, "HISTORY-VALUE");
#define ADD(metric, uniq) do { if ((uniq) && !numlike(uniq)) return bad(e, "HISTORY-VALUE"); \
        if (add_metric(&c, (metric), (uniq)) < 0) return -1; } while (0)
    jv *outcome = jv_get(item, "transition_outcome");
    int actual = !jv_is_false(jv_get(item, "route_changed")) && !jv_is_true(jv_get(item, "activation_reapply")) && !str_is(outcome, "refused");
    int completed = jv_is_true(jv_get(item, "transition_completed"));
    if (str_is(st, "APPLYING") && actual) {
        ADD("attempts", identity);
        if (jv_truthy(jv_get(item, "manual"))) ADD("manual_attempts", identity);
        else {
            int tr = item_trial(item);
            if (tr < 0) return bad(e, "HISTORY-VALUE");
            if (!tr) ADD("automatic_attempts", identity);
        }
    }
    int committed = (completed && str_is(outcome, "committed")) || (str_is(st, "COMMITTED") && !jv_get(item, "transition_outcome"));
    if (committed && actual) {
        if (!numlike(identity)) return bad(e, "HISTORY-VALUE");
        jv *old = jv_get(c.seen, "committed");
        if (old && !numlike(old)) return bad(e, "HISTORY-VALUE");
        int fresh = dn(identity) > (old ? dn(old) : 0);
        ADD("committed", identity);
        if (fresh) {
            int tr = item_trial(item);
            if (tr < 0) return bad(e, "HISTORY-VALUE");
            if (!tr) {
                ADD(jv_truthy(jv_get(item, "manual")) ? "manual_committed" : "automatic_committed", identity);
                jv *kind = jv_get(item, "transition_kind");
                if (str_is(kind, "server")) ADD("server_switches", identity);
                else if (str_is(kind, "channel")) ADD("channel_switches", identity);
                else if (str_is(kind, "protocol")) ADD("protocol_switches", identity);
            }
        }
    }
    static const char *const CR[] = {"committed", "restored", NULL};
    if (actual && completed && str_in(outcome, CR) && str_is(jv_get(item, "from_role"), "target") &&
        str_is(jv_get(item, "destination_role"), "source")) {
        int tr = item_trial(item);
        if (tr < 0) return bad(e, "HISTORY-VALUE");
        if (!tr) ADD("returns", identity);
    }
    if (str_is(st, "ARMED")) {
        int in = py_in("TRIAL-PASSED", codes);
        if (in < 0) return bad(e, "HISTORY-VALUE");
        if (in) ADD("trials_passed", identity);
    }
    if ((str_is(st, "ROLLED-BACK") || (completed && str_is(outcome, "restored"))) && actual) {
        ADD("rollbacks", identity);
        if (jv_is_true(jv_get(item, "original_restored"))) {
            int in = py_in("PRIMARY-STABLY-RECOVERED", codes);
            if (in < 0) return bad(e, "HISTORY-VALUE");
            if (in || jv_truthy(jv_get(item, "manual"))) ADD("returns", identity);
        }
    }
    jv *prior = jv_get(data, "counted_state");
    if (str_is(st, "BLOCKED") && !str_is(prior, "BLOCKED")) ADD("blocked_episodes", (jv *)NULL);
    int rate = py_in("PAIR-RATE-LIMIT", codes);
    if (rate < 0) return bad(e, "HISTORY-VALUE");
    if (rate && !str_is(jv_get(data, "counted_reason"), "PAIR-RATE-LIMIT")) ADD("rate_limited_episodes", (jv *)NULL);
    jv_set(a, data, "counted_state", st);
    jv_set(a, data, "counted_reason", rate ? jv_str(a, "PAIR-RATE-LIMIT") : jv_null());
#undef ADD
    *recorded_out = c.recorded;
    return 0;
}

static double wall_clock(const hv_history *h)
{
    if (h->wall >= 0) return h->wall;
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

static int migrate(const hv_history *h, hv_arena *a, jv *data, hv_err *e)
{
    if (counter_version2(data)) return 0;
    jv *events = jv_get(data, "events");
    jv *seq = jv_get(data, "sequence");
    int complete = seq->u.i == 0;
    if (!complete && events->len && (int64_t)events->len == seq->u.i) {
        complete = 1;
        for (uint32_t i = 0; i < events->len && complete; i++) {
            jv *row = events->u.a[i];
            if (!jv_is_obj(row)) return bad(e, "HISTORY-VALUE");
            if (!peq(jv_get(row, "sequence"), &(jv){.kind = JV_INT, .u.i = (int64_t)i + 1})) complete = 0;
        }
    }
    jv *months = jv_get(data, "months");
    jv_set(a, data, "legacy_months", jv_copy(a, months));
    jv_set(a, data, "counter_version", jv_int(a, 2));
    jv_set(a, data, "counted", jv_obj(a));
    jv_set(a, data, "totals", jv_obj(a));
    jv_set(a, data, "returns_since", jv_float(a, wall_clock(h)));
    jv_set_s(a, data, "counter_accuracy", complete ? "complete retained event replay" : "legacy partial counters; deduplicated from upgrade");
    if (complete) {
        jv_set(a, data, "months", jv_obj(a));
        jv_set(a, data, "days", jv_obj(a));
        for (uint32_t i = 0; i < events->len; i++) {
            jv *item = events->u.a[i], *rec;
            if (!jv_is_obj(item)) return bad(e, "HISTORY-VALUE");
            if (counters(a, data, item, &rec, e) < 0) return -1;
            jv_set(a, item, "counted_metrics", rec);
        }
    } else {
        jv *totals = jv_get(data, "totals");
        for (uint32_t m = 0; m < months->len; m++) {
            jv *t = months->u.o[m].v;
            if (!jv_is_obj(t)) return bad(e, "HISTORY-VALUE");
            for (uint32_t k = 0; k < t->len; k++) {
                jv key = {.kind = JV_STR, .len = t->u.o[k].klen, .u.s = t->u.o[k].k};
                jv *value = t->u.o[k].v;
                if (metric_index(&key) >= 0 && pyint(value) && value->u.i >= 0) {
                    jv *cur = jv_getn(totals, t->u.o[k].k, t->u.o[k].klen);
                    jv_setn(a, totals, t->u.o[k].k, t->u.o[k].klen, jv_int(a, (cur ? cur->u.i : 0) + value->u.i));
                }
            }
        }
        jv *replay = jv_obj(a);
        jv_set(a, replay, "months", jv_obj(a));
        jv_set(a, replay, "days", jv_obj(a));
        for (uint32_t i = 0; i < events->len; i++) {
            jv *rec;
            if (!jv_is_obj(events->u.a[i])) return bad(e, "HISTORY-VALUE");
            if (counters(a, replay, events->u.a[i], &rec, e) < 0) return -1;
        }
        const char *keys[3] = {"counted", "counted_state", "counted_reason"};
        for (int i = 0; i < 3; i++) if (jv_get(replay, keys[i])) jv_set(a, data, keys[i], jv_get(replay, keys[i]));
    }
    return 0;
}

static int key_ptr_cmp(const void *x, const void *y)
{
    const jv_pair *a = *(const jv_pair *const *)x, *b = *(const jv_pair *const *)y;
    return hv_key_cmp(a->k, a->klen, b->k, b->klen);
}

/* prune(data, now): detail outside [now - detail_days, now] leaves; aggregates stay; months beyond 1200 and
 * days before the cutoff are deleted */
static int prune(const hv_history *h, hv_arena *a, jv *data, double now, hv_err *e)
{
    double low = now - (double)h->detail_days * 86400;
    const char *lists[3] = {"events", "index", "tail"};
    int has_events = jv_get(data, "events") != NULL, has_index = jv_get(data, "index") != NULL;
    for (int l = 0; l < 3; l++) {
        if ((l == 0 && !has_events) || (l > 0 && !has_index)) continue;
        jv *rows = jv_get(data, lists[l]);
        if (!jv_is_arr(rows)) return bad(e, "HISTORY-VALUE");
        jv *kept = jv_arr(a);
        for (uint32_t i = 0; i < rows->len; i++) {
            jv *row = rows->u.a[i], *t;
            if (l == 1) t = jv_is_arr(row) && row->len >= 2 ? row->u.a[1] : NULL;
            else t = jv_is_obj(row) ? jv_get(row, "time") : NULL;
            if (!numlike(t)) return bad(e, "HISTORY-VALUE");
            if (low <= dn(t) && dn(t) <= now) jv_push(a, kept, row);
        }
        jv_set(a, data, lists[l], kept);
    }
    jv *months = jv_get(data, "months");
    if (!jv_is_obj(months)) return bad(e, "HISTORY-VALUE");
    if (months->len > 1200) {
        size_t n = months->len, drop = n - 1200;
        const jv_pair **order = hv_alloc(a, n * sizeof *order);
        for (size_t i = 0; i < n; i++) order[i] = &months->u.o[i];
        qsort(order, n, sizeof *order, key_ptr_cmp);
        char **names = hv_alloc(a, drop * sizeof *names);
        size_t *lens = hv_alloc(a, drop * sizeof *lens);
        for (size_t i = 0; i < drop; i++) { names[i] = order[i]->k; lens[i] = order[i]->klen; }
        for (size_t i = 0; i < drop; i++) jv_setn(a, months, names[i], lens[i], NULL);
    }
    char cutoff[64];
    if (localdate(low > 0 ? low : 0, "%Y-%m-%d", cutoff, sizeof cutoff, e) < 0) return -1;
    jv *days = jv_get(data, "days");
    if (days) {
        if (!jv_is_obj(days)) return bad(e, "HISTORY-VALUE");
        size_t cl = strlen(cutoff);
        jv *kept = jv_obj(a);
        for (uint32_t i = 0; i < days->len; i++)
            if (hv_key_cmp(days->u.o[i].k, days->u.o[i].klen, cutoff, cl) >= 0)
                jv_append_pair(a, kept, days->u.o[i].k, days->u.o[i].klen, days->u.o[i].v);
        /* in place: the caller may hold the days object */
        days->len = 0;
        for (uint32_t i = 0; i < kept->len; i++) jv_append_pair(a, days, kept->u.o[i].k, kept->u.o[i].klen, kept->u.o[i].v);
    }
    return 0;
}

/* rebuild(state): archive text for the state's index (tail first, else the verified archive line) */
static int rebuild(const hv_history *h, hv_arena *a, jv *state, char **body, size_t *blen, hv_err *e)
{
    jv *tail = jv_get(state, "tail"), *index = jv_get(state, "index");
    dmap tm, found;
    if (tail_map(a, tail, &tm, e) < 0 || archive_found(h, a, index, &tm, &found, e) < 0) return -1;
    jv *kept = jv_arr(a);
    line_t *lines = hv_alloc(a, (index->len + 1) * sizeof *lines);
    size_t nl = 0;
    long long total = 0;
    for (uint32_t i = 0; i < index->len; i++) {
        jv *row = index->u.a[i];
        double s = dn(row->u.a[0]);
        jv *event = dmap_get(&tm, s);
        line_t line = {0, 0};
        if (event) {
            if (hv_history_archive_line(a, event, &line.p, &line.n, e) < 0) return -1;
        } else {
            hv_archive_entry *entry = dmap_get(&found, s);
            if (!entry) continue;
            line.p = (char *)entry->line;
            line.n = entry->len;
        }
        if (row->len < 4) return bad(e, "HISTORY-VALUE");
        row->u.a[3] = jv_int(a, (int64_t)line.n);
        jv_push(a, kept, row);
        lines[nl++] = line;
        total += (long long)line.n;
    }
    if (kept->len != index->len) {
        jv *gap = jv_get(state, "archive_gap");
        if (gap && !numlike(gap)) return bad(e, "HISTORY-VALUE");
        long long missing = (long long)index->len - (long long)kept->len;
        jv_set(a, state, "archive_gap", gap ? num_add(a, gap, missing) : jv_int(a, missing));
        jv_set(a, state, "index", kept);
    }
    jv_set(a, state, "archive_lines", jv_int(a, (int64_t)nl));
    jv_set(a, state, "archive_bytes", jv_int(a, total));
    *body = join_lines(a, lines, nl, blen);
    return 0;
}

typedef struct writer {
    jv *data;
    int from_main, repaired;
} writer;

static int writer_load(hv_history *h, hv_arena *a, writer *w, hv_err *e)
{
    int kind;
    jv *value;
    char *raw;
    size_t rawlen;
    w->repaired = 0;
    if (read_history(h, a, &kind, &value, &raw, &rawlen, e) < 0) return -1;
    if (kind != K_V2) {
        line_t *lines;
        size_t nlines;
        jv *state;
        if (migrate(h, a, value, e) < 0 || state_of(h, a, value, &state, &lines, &nlines, e) < 0) return -1;
        if (kind == K_V1) {
            /* _migrate_files: archive, v1 copy, backup, main */
            size_t bl, sl;
            char *body = join_lines(a, lines, nlines, &bl), *text;
            if (atomic_bytes(h, h->archive, body, bl, e) < 0 || atomic_bytes(h, h->v1, raw, rawlen, e) < 0) return -1;
            if (state_bytes(a, state, &text, &sl, e) < 0) return -1;
            if (atomic_bytes(h, h->backup, text, sl, e) < 0 || atomic_bytes(h, h->path, text, sl, e) < 0) return -1;
            h->restored = 0;
        }
        w->from_main = kind == K_V1;
        w->data = state;
        return 0;
    }
    w->from_main = !h->restored && file_exists(h->path);
    struct stat st;
    long long size = 0;
    if (lstat(h->archive, &st) == 0) size = (long long)st.st_size;
    else if (errno != ENOENT) return bad(e, "HISTORY-IO");
    if (size != jv_get(value, "archive_bytes")->u.i) {
        char *body;
        size_t bl;
        if (rebuild(h, a, value, &body, &bl, e) < 0 || atomic_bytes(h, h->archive, body, bl, e) < 0) return -1;
        w->repaired = 1;
    }
    w->data = value;
    return 0;
}

static int clean_latency(hv_arena *a, const jv *raw, const jv *value, double now, jv **out);
static int clean_website(hv_arena *a, const jv *raw, const jv *value, double now, jv **out);

/* the item of _record (everything before correlate) */
static int build_item(hv_arena *a, const jv *value, double now, jv **item_out, hv_err *e)
{
    jv *state = jv_get(value, "state");
    if (!state) state = jv_str(a, "UNKNOWN");
    if (!is_code(state)) return bad(e, "HISTORY-STATE");
    /* codes=value.get('blockers',[])[:16] (+ reason when truthy), the CODE-shaped strings, sorted, unique */
    jv *blockers = jv_get(value, "blockers");
    jv *cands = jv_arr(a);
    if (!blockers) {
    } else if (jv_is_arr(blockers)) {
        for (uint32_t i = 0; i < blockers->len && i < 16; i++) jv_push(a, cands, blockers->u.a[i]);
    } else if (jv_is_str(blockers)) { /* a string slices into characters (code points) */
        uint32_t i = 0, chars = 0;
        while (i < blockers->len && chars < 16) {
            uint32_t j = i + 1;
            while (j < blockers->len && ((unsigned char)blockers->u.s[j] & 0xC0) == 0x80) j++;
            jv_push(a, cands, jv_strn(a, blockers->u.s + i, j - i));
            i = j;
            chars++;
        }
    } else return bad(e, "HISTORY-VALUE");
    jv *reason = jv_get(value, "reason");
    if (jv_truthy(reason)) jv_push(a, cands, reason);
    jv *codes = jv_arr(a);
    for (uint32_t i = 0; i < cands->len; i++) {
        jv *c = cands->u.a[i];
        if (!is_code(c)) continue;
        uint32_t at = 0;
        int dup = 0;
        while (at < codes->len) {
            int cmp = hv_key_cmp(codes->u.a[at]->u.s, codes->u.a[at]->len, c->u.s, c->len);
            if (cmp == 0) { dup = 1; break; }
            if (cmp > 0) break;
            at++;
        }
        if (!dup) jv_insert(a, codes, at, c);
    }
    jv *item = jv_obj(a);
    jv_set(a, item, "state", state);
    jv_set(a, item, "codes", codes);
    jv_set_b(a, item, "trial", jv_is_true(jv_get(value, "trial")));
    static const char *const TS[] = {"manual", "automatic", "test", "programmatic", "unknown", NULL};
    if (str_in(jv_get(value, "transition_source"), TS)) jv_set(a, item, "transition_source", jv_get(value, "transition_source"));
    jv *ct = jv_get(value, "control_time");
    static const char *const CA[] = {"start", "stop", NULL};
    static const char *const CS[] = {"manual", "test", "programmatic", "unknown", NULL};
    if (str_in(jv_get(value, "control_action"), CA) && str_in(jv_get(value, "control_source"), CS) && isnum(ct) &&
        0 < dn(ct) && dn(ct) <= now && isfinite(dn(ct))) {
        jv_set(a, item, "control_action", jv_get(value, "control_action"));
        jv_set(a, item, "control_source", jv_get(value, "control_source"));
        jv_set(a, item, "control_time", ct);
    }
    if (jv_is_true(jv_get(value, "manual")) || py_in("OPERATOR-MANUAL", codes) == 1) jv_set_b(a, item, "manual", 1);
    if (jv_is_bool(jv_get(value, "original_restored"))) jv_set(a, item, "original_restored", jv_get(value, "original_restored"));
    jv *scope = jv_get(value, "proof_scope");
    static const char *const SC[] = {"external-lan", "router-hosted-ipv4", "router-probed-ipv4", NULL};
    if (scope && !str_in(scope, SC)) return bad(e, "HISTORY-SCOPE");
    if (scope) jv_set(a, item, "proof_scope", scope);
    const char *ids[2] = {"source", "target"};
    for (int i = 0; i < 2; i++) if (is_profile(jv_get(value, ids[i]))) jv_set(a, item, ids[i], jv_get(value, ids[i]));
    static const char *const ROLES[] = {"source", "target", NULL};
    const char *rk[3] = {"from_role", "destination_role", "before_policy_role"};
    for (int i = 0; i < 3; i++) if (str_in(jv_get(value, rk[i]), ROLES)) jv_set(a, item, rk[i], jv_get(value, rk[i]));
    const char *pr[2][2] = {{"from_role", "from_profile_id"}, {"destination_role", "destination_profile_id"}};
    for (int i = 0; i < 2; i++) {
        jv *role = jv_get(value, pr[i][0]), *identifier = jv_get(value, pr[i][1]);
        if (str_in(role, ROLES) && is_profile(identifier) && peq(identifier, jv_getn(value, role->u.s, role->len)))
            jv_set(a, item, pr[i][1], identifier);
    }
    const char *bk[4] = {"route_changed", "transition_completed", "activation_reapply", "transition_metadata_present"};
    for (int i = 0; i < 4; i++) if (jv_is_bool(jv_get(value, bk[i]))) jv_set(a, item, bk[i], jv_get(value, bk[i]));
    static const char *const OUT[] = {"committed", "restored", "refused", "policy-verified", NULL};
    if (str_in(jv_get(value, "transition_outcome"), OUT)) jv_set(a, item, "transition_outcome", jv_get(value, "transition_outcome"));
    const char *ok[4] = {"before_order", "after_order", "session_order", "restored_order"};
    for (int i = 0; i < 4; i++) {
        jv *order = jv_get(value, ok[i]);
        if (!jv_is_arr(order) || order->len < 2 || order->len > 400) continue;
        int good = 1;
        for (uint32_t k = 0; good && k < order->len; k++) {
            if (!order_word(order->u.a[k])) good = 0;
            for (uint32_t m = 0; good && m < k; m++) if (jv_str_eq(order->u.a[m], order->u.a[k])) good = 0;
        }
        if (good) jv_set(a, item, ok[i], jv_shallow(a, order));
    }
    jv *latency = NULL, *website = NULL;
    if (clean_latency(a, jv_get(value, "latency"), value, now, &latency) == 0 && latency) jv_set(a, item, "latency", latency);
    if (clean_website(a, jv_get(value, "website_response"), value, now, &website) == 0 && website)
        jv_set(a, item, "website_response", website);
    static const char *const KINDS[] = {"server", "channel", "protocol", NULL};
    if (str_in(jv_get(value, "transition_kind"), KINDS)) jv_set(a, item, "transition_kind", jv_get(value, "transition_kind"));
    jv *raw = jv_get(value, "probe_evidence");
    if (jv_is_obj(raw)) {
        jv *evidence = jv_obj(a);
        const char *bn[2] = {"source_streak_met", "reserve_streak_met"};
        for (int i = 0; i < 2; i++) if (jv_is_bool(jv_get(raw, bn[i]))) jv_set(a, evidence, bn[i], jv_get(raw, bn[i]));
        const char *in[2] = {"required_failures", "required_successes"};
        for (int i = 0; i < 2; i++) {
            jv *v = jv_get(raw, in[i]);
            if (pyint(v) && v->u.i >= 2 && v->u.i <= 10) jv_set(a, evidence, in[i], v);
        }
        static const char *const RULES[] = {"model", "streak", "heartbeat", "unstable", NULL};
        if (str_in(jv_get(raw, "failure_rule"), RULES)) jv_set(a, evidence, "failure_rule", jv_get(raw, "failure_rule"));
        if (evidence->len) jv_set(a, item, "probe_evidence", evidence);
    }
    jv *phases = jv_get(value, "phase_evidence");
    if (jv_is_arr(phases)) {
        jv *clean = jv_arr(a);
        uint32_t from = phases->len > 32 ? phases->len - 32 : 0;
        for (uint32_t i = from; i < phases->len; i++) {
            jv *row = phases->u.a[i];
            if (!jv_is_obj(row)) continue;
            jv *phase = jv_get(row, "phase"), *stamp = jv_get(row, "time");
            if (is_code(phase) && isnum(stamp) && isfinite(dn(stamp)) && 0 <= dn(stamp) && dn(stamp) <= now &&
                (!clean->len || dn(stamp) >= dn(jv_get(clean->u.a[clean->len - 1], "time")))) {
                jv *p = jv_obj(a);
                jv_set(a, p, "phase", phase);
                jv_set(a, p, "time", stamp);
                jv_push(a, clean, p);
            }
        }
        if (clean->len) jv_set(a, item, "phase_evidence", clean);
    }
    *item_out = item;
    return 0;
}

/* transition_destination(value) -> identifier (a profile string) or NULL */
static const jv *transition_destination(const jv *value)
{
    if (jv_is_false(jv_get(value, "route_changed")) || jv_is_true(jv_get(value, "activation_reapply"))) return NULL;
    if (jv_is_true(jv_get(value, "transition_metadata_present")) && !jv_get(value, "destination_role")) return NULL;
    static const char *const ROLES[] = {"source", "target", NULL};
    if (jv_get(value, "destination_role") || jv_get(value, "destination_profile_id")) {
        jv *role = jv_get(value, "destination_role"), *identifier = jv_get(value, "destination_profile_id");
        if (str_in(role, ROLES) && is_profile(identifier) && peq(identifier, jv_getn(value, role->u.s, role->len))) return identifier;
        return NULL;
    }
    jv *st = jv_get(value, "state");
    const char *role = NULL;
    static const char *const SRC[] = {"RESTORING", "ROLLED-BACK", NULL};
    static const char *const TGT[] = {"APPLYING", "WAIT-CLIENT", "COMMITTED", "STOPPED-ON-RESERVE", NULL};
    if (str_in(st, SRC) || (str_is(st, "STOPPED") && str_is(jv_get(value, "reason"), "OPERATOR-RETURN"))) role = "source";
    else if (str_in(st, TGT)) role = "target";
    if (!role) return NULL;
    jv *identifier = jv_get(value, role);
    return is_profile(identifier) ? identifier : NULL;
}

static int clean_latency(hv_arena *a, const jv *raw, const jv *value, double now, jv **out)
{
    *out = NULL;
    const jv *identifier = transition_destination(value);
    if (!identifier || !jv_is_obj(raw) || !peq(jv_get(raw, "profile"), identifier) || !str_is(jv_get(raw, "metric"), "https-rtt-ms")) return 0;
    jv *stamp = jv_get(raw, "time"), *delay = jv_get(raw, "rtt_ms"), *interface = jv_get(raw, "interface"), *generation = jv_get(raw, "generation");
    if (!isnum(stamp) || !(now - 90 <= dn(stamp) && dn(stamp) <= now + 5) || !isnum(delay) || !(0 <= dn(delay) && dn(delay) <= 600000) ||
        !iface_ok(interface, 0, 4) || starts(identifier, "wireguard:") != starts(interface, "wgclient") || !hex32(generation))
        return 0;
    jv *o = jv_obj(a);
    jv_set(a, o, "profile", (jv *)identifier);
    jv_set_s(a, o, "metric", "https-rtt-ms");
    jv_set(a, o, "time", stamp);
    jv_set(a, o, "rtt_ms", delay);
    jv_set(a, o, "interface", interface);
    jv_set(a, o, "generation", generation);
    *out = o;
    return 0;
}

/* website_response.round_ms / mean_ms (tenths, half up) */
static double mean_ms(const double *values, int n)
{
    long long total = 0;
    for (int i = 0; i < n; i++) {
        double r = floor(values[i] * 10 + .5) / 10;
        total += (long long)floor(r * 10 + .5);
    }
    if (!n) return NAN;
    long long q = (2 * total + n) / (2 * (long long)n);
    return (double)q / 10;
}

static int clean_website(hv_arena *a, const jv *raw, const jv *value, double now, jv **out)
{
    *out = NULL;
    const double MAX_MS = 6000, VALID_FOR = 45;
    const jv *identifier = transition_destination(value);
    if (!identifier || !jv_is_obj(raw) || !peq(jv_get(raw, "profile"), identifier) ||
        !str_is(jv_get(raw, "metric"), "websites-https-mean-ms-v1") || !str_is(jv_get(raw, "target_set"), "google-cloudflare-wikipedia-v1"))
        return 0;
    jv *stamp = jv_get(raw, "time"), *interface = jv_get(raw, "interface"), *generation = jv_get(raw, "generation"), *values = jv_get(raw, "site_ms");
    if (!isnum(stamp) || !isfinite(dn(stamp)) || !(0 <= now - dn(stamp) && now - dn(stamp) <= VALID_FOR) || !iface_ok(interface, 1, 4) ||
        starts(identifier, "wireguard:") != starts(interface, "wgclient"))
        return 0;
    {
        int wg = starts(interface, "wgclient");
        jv *tunnel = jv_get(raw, "vendor_tunnel_id");
        size_t pl = wg ? 10 : 8;
        if (!jv_is_str(tunnel) || tunnel->len != pl + interface->len || memcmp(tunnel->u.s, wg ? "wireguard:" : "openvpn:", pl) != 0 ||
            memcmp(tunnel->u.s + pl, interface->u.s, interface->len) != 0)
            return 0;
    }
    jv *attempted = jv_get(raw, "attempted");
    if (!hex32(generation) || !pyint(attempted) || attempted->u.i != 3 || !jv_is_arr(values) || values->len != 3) return 0;
    double present[3];
    int count = 0;
    for (int i = 0; i < 3; i++) {
        jv *d = values->u.a[i];
        if (jv_is_null(d)) continue;
        if (!isnum(d) || !isfinite(dn(d)) || !(0 <= dn(d) && dn(d) <= MAX_MS)) return 0;
        present[count++] = dn(d);
    }
    const char *state = count == 3 ? "ok" : count ? "partial" : "failed";
    jv *avg = jv_get(raw, "avg_ms"), *successes = jv_get(raw, "successes");
    if (!pyint(successes) || successes->u.i != count || !str_is(jv_get(raw, "state"), state)) return 0;
    if (count == 3) {
        if (!isnum(avg) || !(0 <= dn(avg) && dn(avg) <= MAX_MS) || dn(avg) != mean_ms(present, 3)) return 0;
    } else if (!jv_isnone(avg)) return 0;
    jv *o = jv_obj(a);
    static const char *const KEYS[] = {"profile", "metric", "target_set", "time", "avg_ms", "successes", "attempted", "state",
        "interface", "generation", "vendor_tunnel_id", NULL};
    for (const char *const *k = KEYS; *k; k++) {
        jv *v = jv_get(raw, *k);
        jv_set(a, o, *k, v ? v : jv_null());
    }
    jv_set(a, o, "site_ms", jv_shallow(a, values));
    *out = o;
    return 0;
}

static int write_both(const hv_history *h, const char *backup_text, size_t bl, const char *main_text, size_t ml, hv_err *e)
{
    if (atomic_bytes(h, h->backup, backup_text, bl, e) < 0) return -1;
    return atomic_bytes(h, h->path, main_text, ml, e);
}

static int count_days(const jv *data)
{
    jv *d = jv_get(data, "days");
    return jv_is_obj(d) ? (int)d->len : 0;
}

static int record_locked(hv_history *h, hv_arena *a, const jv *value, const jv *now_in, int *recorded, hv_err *e)
{
    jv *now_jv = now_in ? (jv *)now_in : jv_float(a, wall_clock(h));
    if (!isnum(now_jv) || !isfinite(dn(now_jv)) || dn(now_jv) < 0) return bad(e, "HISTORY-CLOCK");
    writer w = {0};
    if (writer_load(h, a, &w, e) < 0) return -1;
    jv *data = w.data;
    jv *last_time = jv_get(data, "last_time");
    int stepped = 0;
    if (!jv_isnone(last_time)) {
        if (!numlike(last_time)) return bad(e, "HISTORY-VALUE");
        if (dn(now_jv) < dn(last_time)) {
            stepped = 1;
            now_jv = last_time;
        }
    }
    double now = dn(now_jv);
    if (!jv_is_obj(value)) return bad(e, "HISTORY-VALUE");
    jv *item = NULL, *active = NULL, *episode = NULL;
    if (build_item(a, value, now, &item, e) < 0) return -1;
    if (correlate(a, data, item, &active, &episode, e) < 0) return -1;
    /* key: the item without latency and website_response */
    jv *keyed = jv_obj(a);
    for (uint32_t i = 0; i < item->len; i++) {
        const jv_pair *p = &item->u.o[i];
        if ((p->klen == 7 && !memcmp(p->k, "latency", 7)) || (p->klen == 16 && !memcmp(p->k, "website_response", 16))) continue;
        jv_append_pair(a, keyed, p->k, p->klen, p->v);
    }
    size_t kl;
    char *ktext = encode(a, keyed, &kl, e);
    if (!ktext) return -1;
    char key[65];
    hv_sha256_hex(ktext, kl, key);
    jv *index = jv_get(data, "index");
    if (str_is(jv_get(data, "last_key"), key)) {
        size_t oi = index->len;
        int od = count_days(data);
        if (prune(h, a, data, now, e) < 0) return -1;
        if (w.repaired || jv_get(data, "index")->len != oi || count_days(data) != od) {
            char *text;
            size_t tl;
            if (state_bytes(a, data, &text, &tl, e) < 0 || write_both(h, text, tl, text, tl, e) < 0) return -1;
        }
        if (jv_isnone(jv_get(data, "daily_since"))) {
            char *old, *text;
            size_t ol, tl;
            if (state_bytes(a, data, &old, &ol, e) < 0) return -1;
            jv_set(a, data, "daily_since", now_jv);
            jv_set(a, data, "days", jv_obj(a));
            if (state_bytes(a, data, &text, &tl, e) < 0 || write_both(h, old, ol, text, tl, e) < 0) return -1;
        }
        *recorded = 0;
        return 0;
    }
    char *legacy_old = NULL;
    size_t legacy_len = 0;
    if (!w.from_main && state_bytes(a, data, &legacy_old, &legacy_len, e) < 0) return -1;
    jv *seq = jv_get(data, "sequence");
    if ((double)seq->u.i >= TWO53 - 1) return bad(e, "HISTORY-SEQUENCE-LIMIT");
    jv_set(a, data, "active_attempt", active);
    jv_set(a, data, "retry_episode", episode);
    jv *sequence = jv_int(a, seq->u.i + 1);
    jv_set(a, item, "time", now_jv);
    jv_set(a, item, "sequence", sequence);
    if (stepped) jv_set_b(a, item, "clock_stepped_back", 1);
    jv_set(a, data, "sequence", sequence);
    jv_set_s(a, data, "last_key", key);
    jv_set(a, data, "last_time", now_jv);
    long long excess = (long long)index->len + 1 - h->limit, dropped = 0;
    double horizon = now - (double)h->detail_days * 86400;
    for (long long i = 0; i < excess && i < (long long)index->len; i++) {
        jv *row = index->u.a[i];
        if (!jv_is_arr(row) || row->len < 2 || !numlike(row->u.a[1])) return bad(e, "HISTORY-VALUE");
        if (dn(row->u.a[1]) >= horizon) dropped++;
    }
    if (excess > 0) {
        jv *rest = jv_arr(a);
        for (uint32_t i = (uint32_t)excess; i < index->len; i++) jv_push(a, rest, index->u.a[i]);
        index = rest;
        jv_set(a, data, "index", index);
    }
    jv *dbd = jv_get(data, "detail_budget_dropped");
    if (dbd && !numlike(dbd)) return bad(e, "HISTORY-VALUE");
    jv_set(a, data, "detail_budget_dropped", dbd ? num_add(a, dbd, dropped) : jv_int(a, dropped));
    char month[64], day[64];
    if (localdate(now, "%Y-%m", month, sizeof month, e) < 0 || localdate(now, "%Y-%m-%d", day, sizeof day, e) < 0) return -1;
    if (jv_isnone(jv_get(data, "daily_since"))) jv_set(a, data, "daily_since", now_jv);
    jv *daily = setdefault_obj(a, data, "days", e);
    if (!daily) return -1;
    jv *rec;
    if (counters(a, data, item, &rec, e) < 0) return -1;
    jv_set(a, item, "counted_metrics", rec);
    char *line;
    size_t ll;
    if (hv_history_archive_line(a, item, &line, &ll, e) < 0) return -1;
    jv *irow = jv_arr(a);
    jv_push(a, irow, sequence);
    jv_push(a, irow, now_jv);
    jv_push(a, irow, rec);
    jv_push(a, irow, jv_int(a, (int64_t)ll));
    jv_push(a, index, irow);
    jv *tail = jv_shallow(a, jv_get(data, "tail"));
    jv_push(a, tail, item);
    jv_set(a, data, "tail", tail);
    jv *months = jv_get(data, "months");
    jv *groups[3] = {jv_get(data, "totals"), setdefault_obj(a, months, month, e), setdefault_obj(a, daily, day, e)};
    for (int g = 0; g < 3; g++) {
        if (!jv_is_obj(groups[g])) return bad(e, "HISTORY-VALUE");
        for (int m = 0; METRICS[m]; m++) if (!jv_get(groups[g], METRICS[m])) jv_set(a, groups[g], METRICS[m], jv_int(a, 0));
    }
    if (prune(h, a, data, now, e) < 0) return -1;
    /* the detail budget: the archive's retained lines; the oldest events leave the index, counters stay */
    index = jv_get(data, "index");
    long long size = 0, drop = 0;
    for (uint32_t i = 0; i < index->len; i++) {
        jv *row = index->u.a[i];
        if (!jv_is_arr(row) || row->len < 4 || !numlike(row->u.a[3])) return bad(e, "HISTORY-VALUE");
        size += (long long)dn(row->u.a[3]);
    }
    while ((long long)index->len - drop > 1 && size > h->retention_bytes) {
        size -= (long long)dn(index->u.a[drop]->u.a[3]);
        drop++;
    }
    if (drop) {
        jv *rest = jv_arr(a);
        for (uint32_t i = (uint32_t)drop; i < index->len; i++) jv_push(a, rest, index->u.a[i]);
        index = rest;
        jv_set(a, data, "index", index);
        jv *d2 = jv_get(data, "detail_budget_dropped");
        jv_set(a, data, "detail_budget_dropped", num_add(a, d2, drop));
    }
    {
        dmap keep;
        dmap_init(a, &keep, (size_t)h->tail);
        uint32_t from = index->len > (uint32_t)h->tail ? index->len - (uint32_t)h->tail : 0;
        for (uint32_t i = from; i < index->len; i++) {
            if (!numlike(index->u.a[i]->u.a[0])) return bad(e, "HISTORY-VALUE");
            dmap_put(&keep, dn(index->u.a[i]->u.a[0]), (void *)1);
        }
        jv *old = jv_get(data, "tail"), *trimmed = jv_arr(a);
        for (uint32_t i = 0; i < old->len; i++) {
            jv *s = jv_get(old->u.a[i], "sequence");
            if (!numlike(s)) return bad(e, "HISTORY-VALUE");
            if (dmap_get(&keep, dn(s))) jv_push(a, trimmed, old->u.a[i]);
        }
        jv *cut = jv_arr(a);
        uint32_t f2 = trimmed->len > (uint32_t)h->tail ? trimmed->len - (uint32_t)h->tail : 0;
        for (uint32_t i = f2; i < trimmed->len; i++) jv_push(a, cut, trimmed->u.a[i]);
        jv_set(a, data, "tail", cut);
    }
    long long lines_n = jv_get(data, "archive_lines")->u.i + 1, bytes_n = jv_get(data, "archive_bytes")->u.i + (long long)ll;
    jv_set(a, data, "archive_lines", jv_int(a, lines_n));
    jv_set(a, data, "archive_bytes", jv_int(a, bytes_n));
    char *body = NULL;
    size_t bl = 0;
    if ((lines_n - (long long)index->len) * 4 > lines_n || bytes_n > h->compact_bytes) {
        if (rebuild(h, a, data, &body, &bl, e) < 0) return -1;
    }
    size_t rl;
    char *raw = encode(a, data, &rl, e);
    if (!raw) return -1;
    if (rl > HV_HISTORY_STATE_BYTES) return bad(e, "HISTORY-SIZE");
    /* _write_new: main := new state, backup := the previous main (renamed) */
    if (w.from_main && file_exists(h->path)) {
        if (replace_file(h, h->path, h->backup, e) < 0) return -1;
    } else if (!legacy_old) return bad(e, "HISTORY-IO");
    else if (atomic_bytes(h, h->backup, legacy_old, legacy_len, e) < 0) return -1;
    char *env;
    size_t el;
    envelope_bytes(a, raw, rl, 2, &env, &el);
    if (atomic_bytes(h, h->path, env, el, e) < 0) return -1;
    if (!body) {
        if (append_bytes(h, h->archive, line, ll, e) < 0) return -1;
    } else if (atomic_bytes(h, h->archive, body, bl, e) < 0) return -1;
    *recorded = 1;
    return 0;
}

/* ------------------------------------------------------------------------------------------ API */
int hv_history_init(hv_history *h, const char *directory, int limit, int detail_days, hv_err *e)
{
    memset(h, 0, sizeof *h);
    if (detail_days < 1 || detail_days > 30) return bad(e, "HISTORY-RETENTION");
    if (limit < 1 || limit > 10000) return bad(e, "HISTORY-LIMIT");
    size_t n = strlen(directory);
    while (n > 1 && directory[n - 1] == '/') n--;
    if (n == 0 || n >= sizeof h->dir - 1) return bad(e, "HISTORY-PATH");
    memcpy(h->dir, directory, n);
    h->dir[n] = 0;
    snprintf(h->path, sizeof h->path, "%s/native-history.json", h->dir);
    snprintf(h->backup, sizeof h->backup, "%s/native-history.backup.json", h->dir);
    snprintf(h->archive, sizeof h->archive, "%s/native-history.events.jsonl", h->dir);
    snprintf(h->v1, sizeof h->v1, "%s/native-history.v1.json", h->dir);
    snprintf(h->lock, sizeof h->lock, "%s/native-history.lock", h->dir);
    h->limit = limit;
    h->detail_days = detail_days;
    h->tail = HV_HISTORY_TAIL;
    h->retention_bytes = HV_HISTORY_RETENTION_BYTES;
    h->compact_bytes = HV_HISTORY_COMPACT_BYTES;
    h->wall = -1;
    tzset(); /* localtime_r alone need not read TZ */
    return 0;
}

long hv_history_lock_wait_ms = 0;

int hv_history_lock(hv_history *h, hv_err *e)
{
    if (ensure_dir(h, e) < 0) return -1;
    if (is_symlink(h->lock)) return bad(e, "HISTORY-PATH");
    int fd = open(h->lock, O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return bad(e, "HISTORY-IO");
    if (hv_history_lock_wait_ms <= 0) {
        while (flock(fd, LOCK_EX) < 0) {
            if (errno != EINTR) {
                close(fd);
                return bad(e, "HISTORY-IO");
            }
        }
        return fd;
    }
    /* bounded wait (the router's optional C journal): never block the Lua daemon that called us for long;
     * HISTORY-LOCK-BUSY makes the caller fall back to its own (Lua) writer */
    for (long waited = 0;; waited += 20) {
        if (flock(fd, LOCK_EX | LOCK_NB) == 0) return fd;
        if (errno != EWOULDBLOCK && errno != EINTR) {
            close(fd);
            return bad(e, "HISTORY-IO");
        }
        if (waited >= hv_history_lock_wait_ms) {
            close(fd);
            return bad(e, "HISTORY-LOCK-BUSY");
        }
        struct timespec ts = {0, 20 * 1000 * 1000};
        nanosleep(&ts, NULL);
    }
}

void hv_history_unlock(int fd)
{
    if (fd >= 0) close(fd);
}

int hv_history_record(hv_history *h, hv_arena *a, const jv *value, const jv *now, int *recorded, hv_err *e)
{
    int fd = hv_history_lock(h, e);
    if (fd < 0) return -1;
    int rc = record_locked(h, a, value, now, recorded, e);
    hv_history_unlock(fd);
    return rc;
}

jv *hv_history_load(hv_history *h, hv_arena *a, hv_err *e)
{
    int kind;
    jv *value;
    if (read_history(h, a, &kind, &value, NULL, NULL, e) < 0) return NULL;
    if (kind != K_V2) return value;
    jv *data = jv_obj(a);
    static const char *const STATE_ONLY[] = {"tail", "index", "archive_lines", "archive_bytes", NULL};
    for (uint32_t i = 0; i < value->len; i++) {
        jv k = {.kind = JV_STR, .len = value->u.o[i].klen, .u.s = value->u.o[i].k};
        if (!str_in(&k, STATE_ONLY)) jv_append_pair(a, data, value->u.o[i].k, value->u.o[i].klen, value->u.o[i].v);
    }
    jv *events = events_of(h, a, value, e);
    if (!events) return NULL;
    jv_set(a, data, "events", events);
    return data;
}

jv *hv_history_state(hv_history *h, hv_arena *a, hv_err *e)
{
    int kind;
    jv *value, *state;
    if (read_history(h, a, &kind, &value, NULL, NULL, e) < 0) return NULL;
    if (kind == K_V2) return value;
    if (migrate(h, a, value, e) < 0 || state_of(h, a, value, &state, NULL, NULL, e) < 0) return NULL;
    return state;
}

/* History.public(now=now): the page's projection from the state only (monitor_status.history_public in Lua) */
jv *hv_history_public(hv_history *h, hv_arena *a, const jv *now, hv_err *e)
{
    jv *state = hv_history_state(h, a, e);
    if (!state) return NULL;
    double at;
    jv *last = jv_get(state, "last_time");
    if (now) {
        if (!numlike(now)) { bad(e, "HISTORY-VALUE"); return NULL; }
        at = dn(now);
    } else if (!jv_isnone(last)) {
        if (!numlike(last)) { bad(e, "HISTORY-VALUE"); return NULL; }
        at = dn(last);
    } else at = wall_clock(h);
    if (prune(h, a, state, at, e) < 0) return NULL;
    jv *index = jv_get(state, "index"), *tail = jv_get(state, "tail"), *tz = jv_get(state, "timezone"), *seq = jv_get(state, "sequence");
    if (!jv_is_arr(index) || !jv_is_arr(tail) || !tz || !seq) { bad(e, "HISTORY-VALUE"); return NULL; }
    int complete_rows = 1;
    for (uint32_t i = 0; i < index->len; i++) {
        jv *row = index->u.a[i];
        if (!jv_is_arr(row) || row->len < 3 || !numlike(row->u.a[0])) { bad(e, "HISTORY-VALUE"); return NULL; }
        if (jv_is_null(row->u.a[2])) complete_rows = 0;
    }
    jv *weekly = jv_null();
    if (complete_rows && !jv_truthy(jv_get(state, "detail_budget_dropped")) && !jv_truthy(jv_get(state, "archive_gap"))) {
        weekly = jv_obj(a);
        for (int m = 0; METRICS[m]; m++) {
            long long count = 0;
            for (uint32_t i = 0; i < index->len; i++) {
                int in = py_in(METRICS[m], index->u.a[i]->u.a[2]);
                if (in < 0) { bad(e, "HISTORY-VALUE"); return NULL; }
                count += in;
            }
            jv_set(a, weekly, METRICS[m], jv_int(a, count));
        }
    }
    struct stat st;
    jv *out = jv_obj(a);
    jv_set_b(a, out, "available", stat(h->path, &st) == 0 || stat(h->backup, &st) == 0);
    jv_set_b(a, out, "restored_from_backup", h->restored);
    jv_set(a, out, "timezone", tz);
    jv_set(a, out, "sequence", seq);
    jv *events = jv_arr(a);
    for (uint32_t i = tail->len > 100 ? tail->len - 100 : 0; i < tail->len; i++) jv_push(a, events, tail->u.a[i]);
    jv_set(a, out, "events", events);
    jv *totals = jv_get(state, "totals"), *days = jv_get(state, "days"), *dbd = jv_get(state, "detail_budget_dropped");
    jv_set(a, out, "totals", totals ? totals : jv_obj(a));
    jv_set(a, out, "counter_accuracy", jv_get(state, "counter_accuracy") ? jv_get(state, "counter_accuracy") : jv_null());
    jv_set(a, out, "returns_since", jv_get(state, "returns_since") ? jv_get(state, "returns_since") : jv_null());
    jv_set(a, out, "weekly", weekly);
    int contiguous = 1;
    if (index->len)
        contiguous = dn(index->u.a[index->len - 1]->u.a[0]) - dn(index->u.a[0]->u.a[0]) + 1 == (double)index->len;
    jv_set_b(a, out, "weekly_detail_complete", contiguous);
    jv_set(a, out, "detail_days", jv_int(a, h->detail_days));
    jv_set(a, out, "retained_events", jv_int(a, (int64_t)index->len));
    jv_set(a, out, "detail_budget_dropped", dbd ? dbd : jv_int(a, 0));
    jv_set(a, out, "months", jv_get(state, "months"));
    jv_set(a, out, "days", days ? days : jv_obj(a));
    jv_set(a, out, "daily_since", jv_get(state, "daily_since") ? jv_get(state, "daily_since") : jv_null());
    if (!numlike(seq)) { bad(e, "HISTORY-VALUE"); return NULL; }
    jv_set_b(a, out, "event_history_truncated", dn(seq) > (index->len < 100 ? (double)index->len : 100));
    jv_set_s(a, out, "scope", "controller transitions; not LAN availability or router power-loss proof");
    return out;
}

int hv_history_store(hv_history *h, hv_arena *a, jv *data, hv_err *e)
{
    jv *state;
    line_t *lines;
    size_t n, tl, bl;
    char *text, *body;
    if (!jv_is_obj(data)) return bad(e, "HISTORY-VALUE");
    if (state_of(h, a, data, &state, &lines, &n, e) < 0 || state_bytes(a, state, &text, &tl, e) < 0) return -1;
    if (atomic_bytes(h, h->path, text, tl, e) < 0 || atomic_bytes(h, h->backup, text, tl, e) < 0) return -1;
    body = join_lines(a, lines, n, &bl);
    return atomic_bytes(h, h->archive, body, bl, e);
}
