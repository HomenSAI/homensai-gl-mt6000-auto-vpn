/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv-history: the C history journal driven by the same case files as the Lua driver
 * (router/tests/lua/history_differential_extra.lua, `journal` cases) for the Python/Lua/C parity tests:
 *
 *   hv-history <cases.json> <results.json>
 *   cases   {"journal": [{persist, wall?, days?, limit?, tail?, retention_bytes?, compact_bytes?, trace?, ops: [
 *              {"op":"record","value":{..},"now":N?,"crash_at":K?} | {"op":"load"} | {"op":"state"} |
 *              {"op":"store","data":{..}} | {"op":"public","now":N,"days":D?} ]}, ...]}
 *   results {"journal": [{"steps": [row, ...], "cpu": s} | {"error": "..."}]}
 *   row     record: {"result": true|false|"error:CODE", "main"/"backup"/"archive": sha256|null (trace)}
 *           load/state/public: {"load"|"state"|"public": canonical JSON text | "error:CODE"};  store: {"result": true|"error:CODE"}
 * crash_at K: the K-th durable step of that record fails like a power cut (hv_history_crash_at).
 * The process never aborts on a bad history file: every refusal is a row.
 *
 * Router mode (the optional C journal, OFF by default: `option c_history '1'`, lua/c_journal.lua):
 *
 *   hv-history record <dir> <limit> <detail_days> <now> <wall>      the value (canonical JSON, <= 1 MiB) on stdin
 *
 * records one event exactly like History.record(value, now) of lua/history.lua / native_history.py (now: the event
 * time, kept as a float like Lua's canon.float(now); wall: the caller's wall clock, used by migrate() for
 * returns_since like env.run.wall() in Lua). It waits for the
 * history lock at most 3 s. One line on stdout: HISTORY-C-RECORDED or HISTORY-C-SAME (exit 0), or
 * HISTORY-C-REFUSED <CODE> (exit 3: nothing new is promised, the caller writes the event itself; the journal is
 * crash-consistent and a repeated identical publication is not recorded twice). Usage errors exit 2, an arena limit 70.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <sys/stat.h>
#include "hv_canon.h"
#include "hv_history.h"

static char *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    size_t cap = 1 << 16, len = 0;
    char *buf = malloc(cap);
    for (;;) {
        if (len == cap) {
            if (cap > (size_t)512 << 20) { free(buf); fclose(f); return NULL; }
            cap *= 2;
            buf = realloc(buf, cap);
            if (!buf) { fclose(f); return NULL; }
        }
        size_t r = fread(buf + len, 1, cap - len, f);
        if (r == 0) break;
        len += r;
    }
    fclose(f);
    *n = len;
    return buf;
}

static jv *digest_of(hv_arena *a, const char *path)
{
    struct stat st;
    if (lstat(path, &st) != 0 || !S_ISREG(st.st_mode)) return jv_null(); /* like the tests' sha(): files only */
    size_t n;
    char *text = slurp(path, &n);
    if (!text) return jv_null();
    char hex[65];
    hv_sha256_hex(text, n, hex);
    free(text);
    return jv_str(a, hex);
}

static int get_int(const jv *c, const char *k, long long dflt, long long *out)
{
    jv *v = jv_get(c, k);
    if (jv_isnone(v)) { *out = dflt; return 0; }
    if (!jv_is_int(v)) return -1;
    *out = v->u.i;
    return 0;
}

static jv *run_case(hv_arena *out, const jv *c)
{
    jv *res = jv_obj(out);
    const char *dir = jv_cstr(jv_get(c, "persist"));
    long long days, limit, tail, rb, cb;
    if (!dir || get_int(c, "days", 7, &days) || get_int(c, "limit", 10000, &limit) || get_int(c, "tail", HV_HISTORY_TAIL, &tail) ||
        get_int(c, "retention_bytes", HV_HISTORY_RETENTION_BYTES, &rb) || get_int(c, "compact_bytes", HV_HISTORY_COMPACT_BYTES, &cb)) {
        jv_set_s(out, res, "error", "bad case");
        return res;
    }
    hv_history h;
    hv_err e;
    hv_err_clear(&e);
    if (hv_history_init(&h, dir, (int)limit, (int)days, &e) < 0) {
        jv_set(out, res, "error", jv_str(out, e.code));
        return res;
    }
    h.tail = (int)tail;
    h.retention_bytes = rb;
    h.compact_bytes = cb;
    jv *wall = jv_get(c, "wall");
    if (jv_is_int(wall) || jv_is_float(wall)) h.wall = jv_is_int(wall) ? (double)wall->u.i : wall->u.f;
    int trace = jv_is_true(jv_get(c, "trace"));
    jv *ops = jv_get(c, "ops"), *steps = jv_arr(out);
    hv_arena work;
    hv_arena_init(&work, "op", (size_t)384 << 20);
    clock_t started = clock();
    for (uint32_t i = 0; i < jv_len(ops); i++) {
        jv *op = jv_at(ops, i), *row = jv_obj(out);
        const char *kind = jv_cstr(jv_get(op, "op"));
        hv_err_clear(&e);
        if (kind && !strcmp(kind, "record")) {
            jv *crash = jv_get(op, "crash_at");
            hv_history_crash_at = jv_is_int(crash) ? (long)crash->u.i : 0;
            int recorded = 0;
            jv *value = jv_copy(&work, jv_get(op, "value") ? jv_get(op, "value") : jv_null());
            jv *now = jv_isnone(jv_get(op, "now")) ? NULL : jv_get(op, "now");
            if (hv_history_record(&h, &work, value, now, &recorded, &e) == 0) jv_set_b(out, row, "result", recorded);
            else jv_set(out, row, "result", jv_str(out, hv_sprintf(out, "error:%s", e.code)));
            hv_history_crash_at = 0;
            if (trace) {
                jv_set(out, row, "main", digest_of(out, h.path));
                jv_set(out, row, "backup", digest_of(out, h.backup));
                jv_set(out, row, "archive", digest_of(out, h.archive));
            }
        } else if (kind && (!strcmp(kind, "load") || !strcmp(kind, "state"))) {
            jv *v = !strcmp(kind, "load") ? hv_history_load(&h, &work, &e) : hv_history_state(&h, &work, &e);
            size_t n;
            hv_err enc;
            hv_err_clear(&enc);
            char *text = v ? hv_canon_encode_a(&work, v, &n, &enc) : NULL;
            if (text) jv_set(out, row, kind, jv_strn(out, text, n));
            else jv_set(out, row, kind, jv_str(out, hv_sprintf(out, "error:%s", v ? "HISTORY-VALUE" : e.code)));
        } else if (kind && !strcmp(kind, "public")) {
            hv_history ph = h; /* History(folder, detail_days=op.days or the case's) */
            jv *pd = jv_get(op, "days");
            if (jv_is_int(pd)) ph.detail_days = (int)pd->u.i;
            jv *pnow = jv_isnone(jv_get(op, "now")) ? NULL : jv_get(op, "now");
            jv *v = ph.detail_days >= 1 && ph.detail_days <= 30 ? hv_history_public(&ph, &work, pnow, &e) : NULL;
            if (!v && !e.code[0]) hv_err_set(&e, HV_REFUSED, "HISTORY-RETENTION");
            size_t n;
            hv_err enc;
            hv_err_clear(&enc);
            char *text = v ? hv_canon_encode_a(&work, v, &n, &enc) : NULL;
            if (text) jv_set(out, row, "public", jv_strn(out, text, n));
            else jv_set(out, row, "public", jv_str(out, hv_sprintf(out, "error:%s", v ? "HISTORY-VALUE" : e.code)));
        } else if (kind && !strcmp(kind, "store")) {
            jv *data = jv_copy(&work, jv_get(op, "data") ? jv_get(op, "data") : jv_null());
            if (hv_history_store(&h, &work, data, &e) == 0) jv_set_b(out, row, "result", 1);
            else jv_set(out, row, "result", jv_str(out, hv_sprintf(out, "error:%s", e.code)));
        } else {
            jv_set_s(out, row, "error", "unknown op");
        }
        jv_push(out, steps, row);
        hv_arena_reset(&work);
    }
    hv_arena_free(&work);
    jv_set(out, res, "steps", steps);
    jv_set(out, res, "cpu", jv_float(out, (double)(clock() - started) / CLOCKS_PER_SEC));
    return res;
}

static int parse_long(const char *t, long long lo, long long hi, long long *out)
{
    char *end;
    if (!t || !*t) return -1;
    long long v = strtoll(t, &end, 10);
    if (*end || v < lo || v > hi) return -1;
    *out = v;
    return 0;
}

static int record_mode(int argc, char **argv)
{
    long long limit, days;
    char *end;
    if (argc != 7 || parse_long(argv[3], 1, 10000, &limit) || parse_long(argv[4], 1, 30, &days)) {
        fprintf(stderr, "usage: hv-history record <dir> <limit> <detail_days> <now> <wall>\n");
        return 2;
    }
    double now = strtod(argv[5], &end);
    int bad_now = !*argv[5] || *end;
    double wall = strtod(argv[6], &end);
    if (bad_now || !*argv[6] || *end) {
        fprintf(stderr, "usage: hv-history record <dir> <limit> <detail_days> <now> <wall>\n");
        return 2;
    }
    size_t cap = (size_t)1 << 20, n = 0;
    char *text = malloc(cap + 1);
    if (!text) { printf("HISTORY-C-REFUSED HISTORY-IO\n"); return 3; }
    for (;;) {
        size_t r = fread(text + n, 1, cap + 1 - n, stdin);
        if (r == 0) break;
        n += r;
        if (n > cap) { free(text); printf("HISTORY-C-REFUSED HISTORY-VALUE\n"); return 3; }
    }
    hv_arena a;
    hv_arena_init(&a, "record", (size_t)128 << 20);
    hv_err e;
    hv_err_clear(&e);
    jv *value = hv_canon_decode(&a, text, n, &e);
    free(text);
    if (!value) { printf("HISTORY-C-REFUSED HISTORY-VALUE\n"); hv_arena_free(&a); return 3; }
    hv_history h;
    hv_err_clear(&e);
    if (hv_history_init(&h, argv[2], (int)limit, (int)days, &e) < 0) {
        printf("HISTORY-C-REFUSED %s\n", e.code[0] ? e.code : "HISTORY-IO");
        hv_arena_free(&a);
        return 3;
    }
    h.wall = wall;
    hv_history_lock_wait_ms = 3000;
    /* tests only (router/tests/test_c_history.py): a power cut before the k-th durable step -> HISTORY-CRASH refusal */
    const char *crash = getenv("HV_HISTORY_CRASH_AT");
    if (crash && *crash) hv_history_crash_at = strtol(crash, NULL, 10);
    int recorded = 0;
    int rc = hv_history_record(&h, &a, value, jv_float(&a, now), &recorded, &e);
    hv_arena_free(&a);
    if (rc != 0) { printf("HISTORY-C-REFUSED %s\n", e.code[0] ? e.code : "HISTORY-IO"); return 3; }
    printf(recorded ? "HISTORY-C-RECORDED\n" : "HISTORY-C-SAME\n");
    return fflush(stdout) == 0 ? 0 : 3;
}

int main(int argc, char **argv)
{
    if (argc >= 2 && !strcmp(argv[1], "record")) return record_mode(argc, argv);
    if (argc != 3) {
        fprintf(stderr, "usage: hv-history <cases.json> <results.json>\n");
        return 2;
    }
    size_t n;
    char *text = slurp(argv[1], &n);
    if (!text) { fprintf(stderr, "hv-history: cannot read %s\n", argv[1]); return 2; }
    hv_arena in, out;
    hv_arena_init(&in, "cases", (size_t)1024 << 20);
    hv_arena_init(&out, "results", (size_t)256 << 20);
    hv_err e;
    hv_err_clear(&e);
    jv *cases = hv_canon_decode(&in, text, n, &e);
    free(text);
    if (!cases) { fprintf(stderr, "hv-history: %s\n", e.detail); return 2; }
    jv *list = jv_get(cases, "journal"), *results = jv_arr(&out);
    for (uint32_t i = 0; i < jv_len(list); i++) jv_push(&out, results, run_case(&out, jv_at(list, i)));
    jv *top = jv_obj(&out);
    jv_set(&out, top, "journal", results);
    hv_sb sb;
    hv_sb_init(&sb, (size_t)256 << 20);
    if (hv_canon_encode(&sb, top, &e) < 0) { fprintf(stderr, "hv-history: encode %s\n", e.detail); return 2; }
    FILE *f = fopen(argv[2], "wb");
    if (!f || fwrite(sb.buf, 1, sb.len, f) != sb.len || fclose(f) != 0) { fprintf(stderr, "hv-history: cannot write\n"); return 2; }
    hv_sb_free(&sb);
    hv_arena_free(&in);
    hv_arena_free(&out);
    return 0;
}
