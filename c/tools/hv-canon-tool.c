/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv-canon-tool: line protocol for the differential tests against Python (tools/diff_canon.py).
 *   stdin lines "J <json>"   -> "OK <canonical json>" | "ERR"
 *   stdin lines "F <hex64>"  -> repr of the double with that bit pattern ("nonfinite" for inf/nan)
 *   stdin lines "S <json>"   -> sha256 of the canonical text of the value (native_switch.digest)
 *   stdin lines "E <json>"   -> journal envelope {"schema":1,"data":..,"sha256":..} of the value
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "hv_canon.h"

int main(void)
{
    hv_arena a;
    hv_err e;
    size_t cap = 1 << 20;
    char *line = malloc(cap);
    hv_arena_init(&a, "tool", 256u * 1024 * 1024);
    hv_sb out;
    hv_sb_init(&out, 0);
    while (fgets(line, (int)cap, stdin)) {
        size_t n = strlen(line);
        while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
        hv_sb_reset(&out);
        if (n < 2) { puts("ERR"); continue; }
        char kind = line[0];
        const char *body = line + 2;
        size_t bn = n - 2;
        if (kind == 'F') {
            uint64_t bits = strtoull(body, NULL, 16);
            double x;
            char buf[32];
            memcpy(&x, &bits, sizeof x);
            if (hv_repr_float(x, buf) < 0) puts("nonfinite");
            else puts(buf);
        } else {
            jv *v = hv_canon_decode(&a, body, bn, &e);
            if (!v) { puts("ERR"); continue; }
            if (kind == 'J') {
                if (hv_canon_encode(&out, v, &e) < 0) puts("ERR");
                else printf("OK %s\n", hv_sb_cstr(&out));
            } else if (kind == 'S') {
                char hex[65];
                if (hv_digest(v, hex, &e) < 0) puts("ERR");
                else puts(hex);
            } else if (kind == 'E') {
                char hex[65];
                if (hv_canon_encode(&out, v, &e) < 0) { puts("ERR"); continue; }
                hv_sha256_hex(out.buf, out.len, hex);
                printf("{\"schema\":1,\"data\":%s,\"sha256\":\"%s\"}\n", hv_sb_cstr(&out), hex);
            } else puts("ERR");
        }
        fflush(stdout);
        hv_arena_reset(&a);
    }
    hv_sb_free(&out);
    hv_arena_free(&a);
    free(line);
    return 0;
}
