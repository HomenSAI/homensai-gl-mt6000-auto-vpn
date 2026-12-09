/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * test_history.c: edges of the C history journal that the Python parity test (router/tests/test_c_history.py)
 * does not reach cheaply: every truncation prefix of the state, backup and archive, random byte damage,
 * archive line parsing, envelope bytes, crash at every durable step. Run under ASan/UBSan by `make asan`:
 * C must never crash, leak past the arena, or write a state Python could not read back. */
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "hv_test.h"
#include "hv_canon.h"
#include "hv_history.h"

HV_TEST_GLOBALS

static char root[256];

static void rm_tree(const char *dir)
{
    DIR *d = opendir(dir);
    if (!d) return;
    struct dirent *ent;
    char path[1024];
    while ((ent = readdir(d))) {
        if (!strcmp(ent->d_name, ".") || !strcmp(ent->d_name, "..")) continue;
        snprintf(path, sizeof path, "%s/%s", dir, ent->d_name);
        struct stat st;
        if (lstat(path, &st) == 0 && S_ISDIR(st.st_mode)) rm_tree(path);
        else unlink(path);
    }
    closedir(d);
    rmdir(dir);
}

static char *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long len = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = malloc((size_t)len + 1);
    *n = fread(buf, 1, (size_t)len, f);
    fclose(f);
    return buf;
}

static void spit(const char *path, const char *data, size_t n)
{
    FILE *f = fopen(path, "wb");
    if (n) fwrite(data, 1, n, f);
    fclose(f);
}

static jv *value_of(hv_arena *a, int i)
{
    static const char *const states[] = {"ARMED", "APPLYING", "WAIT-CLIENT", "COMMITTED", "BLOCKED", "OBSERVING"};
    char text[512];
    snprintf(text, sizeof text,
             "{\"state\":\"%s\",\"source\":\"wireguard:peer_7\",\"target\":\"openvpn:1_2\",\"proof_scope\":\"router-probed-ipv4\","
             "\"reason\":\"R%d\",\"route_changed\":true,\"transition_completed\":%s,\"transition_outcome\":\"committed\","
             "\"before_order\":[\"a\",\"b\"],\"phase_evidence\":[{\"phase\":\"P\",\"time\":1761800000.5}]}",
             states[i % 6], i % 3, i % 6 == 3 ? "true" : "false");
    hv_err e;
    hv_err_clear(&e);
    return hv_canon_decode(a, text, strlen(text), &e);
}

static int seed(const char *dir, int count, int tail)
{
    hv_history h;
    hv_err e;
    hv_arena a;
    hv_err_clear(&e);
    hv_arena_init(&a, "seed", 64u << 20);
    if (hv_history_init(&h, dir, 10000, 7, &e) < 0) return -1;
    h.tail = tail;
    h.wall = 1761900000.25;
    for (int i = 0; i < count; i++) {
        int rec;
        jv *now = jv_float(&a, 1761800000.5 + i * 37.25);
        if (hv_history_record(&h, &a, value_of(&a, i), now, &rec, &e) < 0) { hv_arena_free(&a); return -1; }
        hv_arena_reset(&a);
    }
    hv_arena_free(&a);
    return 0;
}

/* load + state + one record on a (damaged) directory: never a crash; the result is a refusal or a readable state */
static void exercise(const char *dir, int tail)
{
    hv_history h;
    hv_err e;
    hv_arena a;
    hv_err_clear(&e);
    hv_arena_init(&a, "ex", 128u << 20);
    CHECK(hv_history_init(&h, dir, 10000, 7, &e) == 0);
    h.tail = tail;
    h.wall = 1761900000.25;
    jv *loaded = hv_history_load(&h, &a, &e);
    CHECK(loaded || strncmp(e.code, "HISTORY-", 8) == 0);
    hv_err_clear(&e);
    jv *state = hv_history_state(&h, &a, &e);
    CHECK(state || strncmp(e.code, "HISTORY-", 8) == 0);
    hv_err_clear(&e);
    int rec = -1;
    int rc = hv_history_record(&h, &a, value_of(&a, 99), jv_float(&a, 1761803000.5), &rec, &e);
    if (rc == 0) {
        /* what was written reads back as a schema-2 state */
        hv_err_clear(&e);
        hv_arena_reset(&a);
        CHECK(hv_history_state(&h, &a, &e) != NULL);
    } else {
        CHECK(strncmp(e.code, "HISTORY-", 8) == 0);
    }
    hv_arena_free(&a);
}

static void copy_file(const char *from, const char *to)
{
    size_t n = 0;
    char *data = slurp(from, &n);
    if (data) { spit(to, data, n); free(data); }
    else unlink(to);
}

static void test_every_truncation(void)
{
    char seed_dir[300], work[300], path[400], src[400];
    snprintf(seed_dir, sizeof seed_dir, "%s/trunc-seed", root);
    CHECK(seed(seed_dir, 12, 5) == 0);
    const char *names[3] = {"native-history.json", "native-history.backup.json", "native-history.events.jsonl"};
    for (int f = 0; f < 3; f++) {
        snprintf(src, sizeof src, "%s/%s", seed_dir, names[f]);
        size_t n = 0;
        char *full = slurp(src, &n);
        CHECK(full != NULL);
        if (!full) continue;
        size_t step = n > 4000 ? n / 1500 : 1;
        for (size_t cut = 0; cut < n; cut += step) {
            snprintf(work, sizeof work, "%s/trunc-%d", root, f);
            rm_tree(work);
            mkdir(work, 0700);
            for (int g = 0; g < 3; g++) {
                char from[400], to[400];
                snprintf(from, sizeof from, "%s/%s", seed_dir, names[g]);
                snprintf(to, sizeof to, "%s/%s", work, names[g]);
                copy_file(from, to);
            }
            snprintf(path, sizeof path, "%s/%s", work, names[f]);
            spit(path, full, cut);
            if (f < 2) { /* both state files cut at the same point: the refusal path too */
                snprintf(path, sizeof path, "%s/%s", work, names[1 - f]);
                spit(path, full, cut);
            }
            exercise(work, 5);
        }
        free(full);
    }
}

static void test_random_damage(void)
{
    char seed_dir[300], work[300], path[400];
    snprintf(seed_dir, sizeof seed_dir, "%s/rand-seed", root);
    CHECK(seed(seed_dir, 20, 5) == 0);
    const char *names[3] = {"native-history.json", "native-history.backup.json", "native-history.events.jsonl"};
    unsigned state = 20261108u;
    for (int round = 0; round < 400; round++) {
        snprintf(work, sizeof work, "%s/rand", root);
        rm_tree(work);
        mkdir(work, 0700);
        for (int g = 0; g < 3; g++) {
            char from[400], to[400];
            snprintf(from, sizeof from, "%s/%s", seed_dir, names[g]);
            snprintf(to, sizeof to, "%s/%s", work, names[g]);
            copy_file(from, to);
        }
        int hits = 1 + (int)(state % 4);
        for (int k = 0; k < hits; k++) {
            state = state * 1103515245u + 12345u;
            int f = (int)((state >> 16) % 3);
            snprintf(path, sizeof path, "%s/%s", work, names[f]);
            size_t n = 0;
            char *data = slurp(path, &n);
            if (!data || !n) { free(data); continue; }
            state = state * 1103515245u + 12345u;
            size_t at = (state >> 8) % n;
            state = state * 1103515245u + 12345u;
            data[at] = (char)(state >> 24);
            spit(path, data, n);
            free(data);
        }
        exercise(work, 5);
    }
}

static void test_archive_entries(void)
{
    hv_arena a;
    hv_err e;
    hv_err_clear(&e);
    hv_arena_init(&a, "ae", 16u << 20);
    char text[] = "{\"sequence\":7,\"x\":1}";
    jv *ev = hv_canon_decode(&a, text, strlen(text), &e);
    char *line;
    size_t len;
    CHECK(hv_history_archive_line(&a, ev, &line, &len, &e) == 0);
    CHECK_INT(len, 64 + 1 + strlen("{\"sequence\":7,\"x\":1}") + 1);
    hv_sb sb;
    hv_sb_init(&sb, 0);
    hv_sb_put(&sb, line, len);
    hv_sb_put(&sb, "garbage\n", 8);
    hv_sb_put(&sb, line, len);
    hv_sb_put(&sb, line, len - 1); /* torn */
    hv_archive_entry *list;
    size_t count = hv_history_archive_entries(&a, sb.buf, sb.len, &list);
    CHECK_INT(count, 2);
    CHECK(count == 2 && list[0].sequence == 7 && list[1].len == len);
    /* a sequence with 17 digits, an upper-case digest, no sequence: skipped */
    const char *bodies[3] = {"{\"sequence\":12345678901234567}", "{\"a\":1}", "{\"sequence\":5}"};
    for (int i = 0; i < 3; i++) {
        char hex[65];
        hv_sha256_hex(bodies[i], strlen(bodies[i]), hex);
        if (i == 2) for (int k = 0; k < 64; k++) if (hex[k] >= 'a') hex[k] = (char)(hex[k] - 32);
        hv_sb_reset(&sb);
        hv_sb_printf(&sb, "%s %s\n", hex, bodies[i]);
        CHECK_INT(hv_history_archive_entries(&a, sb.buf, sb.len, &list), 0);
    }
    CHECK_INT(hv_history_archive_entries(&a, "", 0, &list), 0);
    CHECK_INT(hv_history_archive_entries(&a, "\n\n\n", 3, &list), 0);
    hv_sb_free(&sb);
    hv_arena_free(&a);
}

static void test_crash_at_every_step(void)
{
    char seed_dir[300], work[300];
    snprintf(seed_dir, sizeof seed_dir, "%s/crash-seed", root);
    CHECK(seed(seed_dir, 15, 5) == 0);
    const char *names[3] = {"native-history.json", "native-history.backup.json", "native-history.events.jsonl"};
    int crashed = 0;
    for (long k = 1; k < 10; k++) {
        snprintf(work, sizeof work, "%s/crash", root);
        rm_tree(work);
        mkdir(work, 0700);
        for (int g = 0; g < 3; g++) {
            char from[400], to[400];
            snprintf(from, sizeof from, "%s/%s", seed_dir, names[g]);
            snprintf(to, sizeof to, "%s/%s", work, names[g]);
            copy_file(from, to);
        }
        hv_history h;
        hv_err e;
        hv_arena a;
        hv_err_clear(&e);
        hv_arena_init(&a, "crash", 64u << 20);
        hv_history_init(&h, work, 10000, 7, &e);
        h.tail = 5;
        int rec;
        hv_history_crash_at = k;
        int rc = hv_history_record(&h, &a, value_of(&a, 51), jv_float(&a, 1761802000.5), &rec, &e);
        hv_history_crash_at = 0;
        hv_arena_free(&a);
        if (rc == 0) break;
        CHECK_STR(e.code, "HISTORY-CRASH");
        crashed++;
        exercise(work, 5); /* the next writer recovers */
    }
    CHECK(crashed >= 3);
}

int main(void)
{
    snprintf(root, sizeof root, "/tmp/hv-test-history-%d", (int)getpid());
    mkdir(root, 0700);
    setenv("TZ", "CET-1CEST,M3.5.0,M10.5.0/3", 1);
    tzset();
    TEST(test_archive_entries);
    TEST(test_every_truncation);
    TEST(test_random_damage);
    TEST(test_crash_at_every_step);
    rm_tree(root);
    TEST_MAIN_END();
}
