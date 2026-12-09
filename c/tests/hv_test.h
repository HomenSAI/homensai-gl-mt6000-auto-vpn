/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv_test.h: the minimal test harness of hv-core (no external framework). */
#ifndef HV_TEST_H
#define HV_TEST_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern int hv_test_failures;
extern int hv_test_checks;
extern const char *hv_test_name;

#define CHECK(cond) do { hv_test_checks++; if (!(cond)) { hv_test_failures++; \
    fprintf(stderr, "%s:%d: %s: CHECK failed: %s\n", __FILE__, __LINE__, hv_test_name, #cond); } } while (0)
#define CHECK_STR(a, b) do { const char *_a = (a), *_b = (b); hv_test_checks++; \
    if (!_a || !_b || strcmp(_a, _b) != 0) { hv_test_failures++; \
    fprintf(stderr, "%s:%d: %s: CHECK_STR failed:\n  got:  %s\n  want: %s\n", __FILE__, __LINE__, hv_test_name, \
            _a ? _a : "(null)", _b ? _b : "(null)"); } } while (0)
#define CHECK_INT(a, b) do { long long _a = (long long)(a), _b = (long long)(b); hv_test_checks++; \
    if (_a != _b) { hv_test_failures++; \
    fprintf(stderr, "%s:%d: %s: CHECK_INT failed: got %lld want %lld (%s)\n", __FILE__, __LINE__, hv_test_name, _a, _b, #a); } } while (0)

#define TEST(fn) do { hv_test_name = #fn; fn(); } while (0)
#define TEST_MAIN_END() do { printf("%d checks, %d failures\n", hv_test_checks, hv_test_failures); \
    return hv_test_failures ? 1 : 0; } while (0)

#define HV_TEST_GLOBALS int hv_test_failures; int hv_test_checks; const char *hv_test_name = "";

#endif
