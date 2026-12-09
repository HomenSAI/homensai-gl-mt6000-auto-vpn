/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv_err.h: coded refusals of hv-core (the Lua `error(setmetatable({code=...},Refused))` without exceptions).
 *
 * Every function that can refuse returns int: 0 = success, -1 = refused/failed with the code in hv_err.
 *   HV_REFUSED     - a refusal with a code of the error table (Lua Refused, Python Refused)
 *   HV_VALUE_ERROR - Lua {value_error=true} / Python ValueError (manual.consume: UNCONFIRMED, not REFUSED)
 *   HV_BUG         - a plain Lua error / Python exception: the process ends and procd restarts it (DESIGN 2.4)
 * "pcall" is: call, look at rc, hv_err_clear().
 */
#ifndef HV_ERR_H
#define HV_ERR_H

#include <stddef.h>

enum { HV_OK = 0, HV_REFUSED = 1, HV_VALUE_ERROR = 2, HV_BUG = 3 };

typedef struct hv_err {
    int kind;
    char code[100];   /* [A-Z][A-Z0-9_-]{0,95} for refusals; free text for bugs (truncated) */
    char detail[160]; /* never shown to the page; diagnostics only */
} hv_err;

void hv_err_clear(hv_err *e);
int hv_err_set(hv_err *e, int kind, const char *code); /* always returns -1 */
int hv_err_setf(hv_err *e, int kind, const char *code, const char *fmt, ...)
    __attribute__((format(printf, 4, 5)));
int hv_err_copy(hv_err *dst, const hv_err *src);       /* returns -1 (re-raise) */
int hv_err_is(const hv_err *e, const char *code);
/* ctl.code_ok: ^[A-Z][A-Z0-9_-]*$ and at most 96 bytes */
int hv_code_ok(const char *code);
/* transaction.code_of: the code of a refusal, NATIVE-SYSTEM-001 otherwise */
const char *hv_code_of(const hv_err *e);

#define TRY(x) do { if ((x) < 0) return -1; } while (0)

/* fatal invariant violation / memory cap: logs and _exit()s; procd restarts the daemon (DESIGN 2.4).
 * Tests may install a hook (e.g. longjmp) instead. */
typedef void (*hv_fatal_hook)(const char *what);
void hv_set_fatal_hook(hv_fatal_hook hook);
__attribute__((noreturn)) void hv_fatal(const char *what);

#endif
