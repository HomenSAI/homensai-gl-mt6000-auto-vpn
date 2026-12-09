/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * err.c: coded refusals (hv_err.h) and the fatal path of hv-core. */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "hv_err.h"

void hv_err_clear(hv_err *e)
{
    e->kind = HV_OK;
    e->code[0] = 0;
    e->detail[0] = 0;
}

int hv_err_set(hv_err *e, int kind, const char *code)
{
    e->kind = kind;
    snprintf(e->code, sizeof e->code, "%s", code ? code : "NATIVE-SYSTEM-001");
    e->detail[0] = 0;
    return -1;
}

int hv_err_setf(hv_err *e, int kind, const char *code, const char *fmt, ...)
{
    va_list ap;
    hv_err_set(e, kind, code);
    va_start(ap, fmt);
    vsnprintf(e->detail, sizeof e->detail, fmt, ap);
    va_end(ap);
    return -1;
}

int hv_err_copy(hv_err *dst, const hv_err *src)
{
    if (dst != src) memcpy(dst, src, sizeof *dst);
    return -1;
}

int hv_err_is(const hv_err *e, const char *code)
{
    return e->kind != HV_OK && strcmp(e->code, code) == 0;
}

int hv_code_ok(const char *code)
{
    size_t n;
    if (!code) return 0;
    n = strlen(code);
    if (n < 1 || n > 96 || !(code[0] >= 'A' && code[0] <= 'Z')) return 0;
    for (size_t i = 1; i < n; i++) {
        char c = code[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) return 0;
    }
    return 1;
}

const char *hv_code_of(const hv_err *e)
{
    size_t n;
    if (e->kind != HV_REFUSED && e->kind != HV_VALUE_ERROR) return "NATIVE-SYSTEM-001";
    if (hv_code_ok(e->code)) return e->code;
    /* transaction.code_of second branch: ^[A-Z0-9_-]+$ up to 96 */
    n = strlen(e->code);
    if (n >= 1 && n <= 96) {
        size_t i;
        for (i = 0; i < n; i++) {
            char c = e->code[i];
            if (!((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) break;
        }
        if (i == n) return e->code;
    }
    return "NATIVE-SYSTEM-001";
}

static hv_fatal_hook fatal_hook;
void hv_set_fatal_hook(hv_fatal_hook hook) { fatal_hook = hook; }

void hv_fatal(const char *what)
{
    if (fatal_hook) fatal_hook(what);
    fprintf(stderr, "hv-core: fatal: %s\n", what ? what : "?");
    fflush(stderr);
    _exit(70);
}
