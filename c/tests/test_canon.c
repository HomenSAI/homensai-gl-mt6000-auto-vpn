/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * test_canon.c: canonical JSON, repr(float), SHA-256, decoder refusals (mirrors router/tests/lua/test_canon.lua). */
#include <math.h>
#include "hv_test.h"
#include "hv_canon.h"

HV_TEST_GLOBALS

static hv_arena A;

static const char *roundtrip(const char *text)
{
    hv_err e;
    hv_err_clear(&e);
    jv *v = hv_canon_decode(&A, text, strlen(text), &e);
    if (!v) return hv_sprintf(&A, "ERR %s", e.detail);
    char *out = hv_canon_encode_a(&A, v, NULL, &e);
    return out ? out : hv_sprintf(&A, "ENCERR %s", e.detail);
}

static const char *repr(double x)
{
    char buf[32];
    if (hv_repr_float(x, buf) < 0) return "nonfinite";
    return hv_strdup(&A, buf);
}

static void test_repr(void)
{
    CHECK_STR(repr(0.0), "0.0");
    CHECK_STR(repr(-0.0), "-0.0");
    CHECK_STR(repr(1.0), "1.0");
    CHECK_STR(repr(0.1), "0.1");
    CHECK_STR(repr(1.5), "1.5");
    CHECK_STR(repr(-2.25), "-2.25");
    CHECK_STR(repr(1e16), "1e+16");
    CHECK_STR(repr(9999999999999998.0), "9999999999999998.0");
    CHECK_STR(repr(1e-4), "0.0001");
    CHECK_STR(repr(1e-5), "1e-05");
    CHECK_STR(repr(123456789.125), "123456789.125");
    CHECK_STR(repr(1761900000.123456), "1761900000.123456");
    CHECK_STR(repr(5e-324), "5e-324");
    CHECK_STR(repr(1.7976931348623157e308), "1.7976931348623157e+308");
    CHECK_STR(repr(2.2250738585072014e-308), "2.2250738585072014e-308");
    CHECK_STR(repr(0.3), "0.3");
    CHECK_STR(repr(2.0 / 3.0), "0.6666666666666666");
    CHECK_STR(repr(1e22), "1e+22");
    CHECK_STR(repr(1e23), "1e+23");
    CHECK_STR(repr(9007199254740993.0), "9007199254740992.0");
    CHECK_STR(repr(123e-20), "1.23e-18");
    CHECK_STR(repr(NAN), "nonfinite");
    CHECK_STR(repr(INFINITY), "nonfinite");
}

static void test_encode(void)
{
    CHECK_STR(roundtrip("{\"b\":1,\"a\":[true,false,null],\"c\":1.0}"), "{\"a\":[true,false,null],\"b\":1,\"c\":1.0}");
    CHECK_STR(roundtrip(" { \"x\" : \"a/b\" } "), "{\"x\":\"a/b\"}");
    CHECK_STR(roundtrip("\"\\u00e9\\n\\t\\\"\\\\\\u0001\\u007f\""), "\"\\u00e9\\n\\t\\\"\\\\\\u0001\\u007f\"");
    CHECK_STR(roundtrip("\"\xf0\x9f\x98\x80\""), "\"\\ud83d\\ude00\"");
    CHECK_STR(roundtrip("\"\\ud83d\\ude00\""), "\"\\ud83d\\ude00\"");
    CHECK_STR(roundtrip("\"\\ud800\""), "\"\\ud800\"");          /* lone surrogate kept (WTF-8) */
    CHECK_STR(roundtrip("\"\\ud800\\u0041\""), "\"\\ud800A\"");
    CHECK_STR(roundtrip("-0"), "0");
    CHECK_STR(roundtrip("-0.0"), "-0.0");
    CHECK_STR(roundtrip("1E2"), "100.0");
    CHECK_STR(roundtrip("9007199254740992"), "9007199254740992");
    CHECK_STR(roundtrip("-9007199254740992"), "-9007199254740992");
    CHECK_STR(roundtrip("[]"), "[]");
    CHECK_STR(roundtrip("{}"), "{}");
    /* key order is code point order */
    CHECK_STR(roundtrip("{\"\xc3\xa9\":1,\"z\":2,\"Z\":3,\"\":4}"), "{\"\":4,\"Z\":3,\"z\":2,\"\\u00e9\":1}");
    CHECK_STR(roundtrip("{\"a\\u0000b\":1,\"a\":2}"), "{\"a\":2,\"a\\u0000b\":1}");
}

static void test_refusals(void)
{
    const char *bad[] = {"", " ", "nul", "[1,]", "{\"a\":1,}", "{\"a\":1,\"a\":2}", "\xef\xbb\xbf{}", "NaN", "Infinity",
                         "-Infinity", "1e400", "9007199254740993", "12345678901234567", "01", "1.", ".5", "\"\x01\"",
                         "\"\\x\"", "\"\\u12\"", "\"abc", "[1 2]", "{\"a\" 1}", "{1:2}", "\xff", "\"\xed\xa0\x80\"",
                         "tru", "[", "{\"a\":1}x", "\"\xc3\"", NULL};
    for (int i = 0; bad[i]; i++) {
        const char *got = roundtrip(bad[i]);
        if (strncmp(got, "ERR ", 4) != 0) {
            fprintf(stderr, "accepted: %s -> %s\n", bad[i], got);
            CHECK(0);
        } else CHECK(1);
    }
    /* depth: 65 nested arrays are fine (containers at depth 0..64), a value at depth 65 is not */
    char deep[200];
    memset(deep, '[', 65);
    memset(deep + 65, ']', 65);
    deep[130] = 0;
    CHECK(strncmp(roundtrip(deep), "ERR", 3) != 0);
    memset(deep, '[', 65);
    deep[65] = '1';
    memset(deep + 66, ']', 65);
    deep[131] = 0;
    CHECK(strncmp(roundtrip(deep), "ERR", 3) == 0);
}

static void test_decode_keys(void)
{
    hv_err e;
    const char *keys[] = {"profiles", "time", NULL};
    const char *text = "{\"accounting\":{\"x\":[1,{\"y\":\"}\"}]},\"time\":1.5,\"profiles\":[{\"id\":\"a\"}],\"z\":\"\\\"\"}";
    jv *v = hv_canon_decode_keys(&A, text, strlen(text), keys, &e);
    CHECK(v != NULL);
    char *out = v ? hv_canon_encode_a(&A, v, NULL, &e) : NULL;
    CHECK_STR(out, "{\"profiles\":[{\"id\":\"a\"}],\"time\":1.5}");
    const char *dup = "{\"a\":1,\"a\":2}";
    CHECK(hv_canon_decode_keys(&A, dup, strlen(dup), keys, &e) == NULL);
}

static void test_sha256(void)
{
    char hex[65];
    hv_sha256_hex("abc", 3, hex);
    CHECK_STR(hex, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    hv_sha256_hex("", 0, hex);
    CHECK_STR(hex, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    const char *two = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
    hv_sha256_hex(two, strlen(two), hex);
    CHECK_STR(hex, "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
    char *mil = malloc(1000000);
    memset(mil, 'a', 1000000);
    hv_sha256_hex(mil, 1000000, hex);
    CHECK_STR(hex, "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    free(mil);
    hv_err e;
    jv *v = jv_obj(&A);
    jv_set_s(&A, v, "revision", "x");
    CHECK(hv_digest(v, hex, &e) == 0);
    /* python: hashlib.sha256(b'{"revision":"x"}').hexdigest() */
    char want[65];
    hv_sha256_hex("{\"revision\":\"x\"}", 16, want);
    CHECK_STR(hex, want);
}

static void test_values(void)
{
    jv *o = jv_obj(&A);
    jv_set_i(&A, o, "a", 1);
    jv_set_f(&A, o, "b", 1.0);
    CHECK(jv_py_eq(jv_get(o, "a"), jv_get(o, "b")));
    jv_set(&A, o, "a", NULL);
    CHECK(jv_get(o, "a") == NULL);
    CHECK(jv_isnone(jv_get(o, "zz")));
    jv_set(&A, o, "n", jv_null());
    CHECK(jv_has(o, "n") && jv_isnone(jv_get(o, "n")));
    jv *l = jv_strs(&A, (const char *[]){"x", "y", NULL});
    jv *m = jv_strs(&A, (const char *[]){"y", "x", NULL});
    CHECK(jv_same_set(l, m) && !jv_same_list(l, m));
    int64_t n;
    CHECK(jv_pyint(jv_str(&A, " 1_000 "), &n) && n == 1000);
    CHECK(!jv_pyint(jv_str(&A, "1__0"), &n));
    CHECK_STR(jv_pystr(&A, jv_float(&A, 3.0)), "3.0");
    CHECK(hv_safe_directory("/var/run/homensai-vpn") && !hv_safe_directory("/var/../x") && !hv_safe_directory("rel"));
    CHECK(hv_safe_file_path("/etc/homensai-vpn/native-transaction.json"));
}

int main(void)
{
    hv_arena_init(&A, "test", 64 * 1024 * 1024);
    TEST(test_repr);
    TEST(test_encode);
    TEST(test_refusals);
    TEST(test_decode_keys);
    TEST(test_sha256);
    TEST(test_values);
    hv_arena_free(&A);
    TEST_MAIN_END();
}
