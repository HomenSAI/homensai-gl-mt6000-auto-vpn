/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * canon.c: canonical JSON byte-identical to Python (port of canon.lua; see hv_canon.h). */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "hv_canon.h"

/* ========================================================================================= repr(float) */
/* correctly rounded p significant digits of x > 0: digits (no point) and decimal exponent */
static void scientific(double x, int p, char *digits, int *exp)
{
    char buf[64];
    snprintf(buf, sizeof buf, "%.*e", p - 1, x);
    int n = 0;
    const char *s = buf;
    for (; *s && *s != 'e'; s++)
        if (*s >= '0' && *s <= '9') digits[n++] = *s;
    digits[n] = 0;
    *exp = (*s == 'e') ? atoi(s + 1) : 0;
}

static double value_of(const char *digits, int exp)
{
    char buf[64];
    snprintf(buf, sizeof buf, "%c.%se%d", digits[0], digits + 1, exp);
    return strtod(buf, NULL);
}

/* the adjacent decimal with the same number of digits (canon.lua step) */
static void step(char *digits, int *exp, int direction)
{
    int p = (int)strlen(digits);
    if (direction > 0) {
        int i = p - 1;
        while (i >= 0 && digits[i] == '9') digits[i--] = '0';
        if (i < 0) {
            digits[0] = '1';
            for (int k = 1; k < p; k++) digits[k] = '0';
            (*exp)++;
            return;
        }
        digits[i]++;
    } else {
        int zeros = 1;
        if (digits[0] != '1') zeros = 0;
        for (int k = 1; k < p && zeros; k++)
            if (digits[k] != '0') zeros = 0;
        if (zeros) {
            for (int k = 0; k < p; k++) digits[k] = '9';
            (*exp)--;
            return;
        }
        int i = p - 1;
        while (digits[i] == '0') digits[i--] = '9';
        digits[i]--;
    }
}

static int shortest(double x, char *digits, int *exp)
{
    char other[32];
    int oexp;
    /* Fast path (measured: the p = 1..17 search was most of the history writer's CPU): the 15-digit decimal grid is
     * coarser than any double's round-trip interval (spacing >= 1e-15 relative, interval <= 2.3e-16), so at most
     * one decimal of <= 15 digits round-trips and it is the correctly rounded 15-digit one (trailing zeros are cut by
     * the caller). If that one does not round-trip, no shorter one does either: continue at 16 digits. */
    int first = 1;
    if (x >= 2.2250738585072014e-308) { /* normal numbers only: a subnormal's interval is relatively wider */
        scientific(x, 15, digits, exp);
        if (value_of(digits, *exp) == x) return 0;
        first = 16;
    }
    for (int p = first; p <= 17; p++) {
        scientific(x, p, digits, exp);
        double near = value_of(digits, *exp);
        if (near == x) return 0;
        /* next to a power of two the round-trip interval is asymmetric */
        strcpy(other, digits);
        oexp = *exp;
        step(other, &oexp, near < x ? 1 : -1);
        if (value_of(other, oexp) == x) {
            strcpy(digits, other);
            *exp = oexp;
            return 0;
        }
    }
    return -1;
}

static int repr_float(double x, char out[32]);

/* A direct-mapped memo of recent results (pure function of the bits): the history writer encodes the same index
 * times several times per event, and each fresh repr costs a few snprintf/strtod calls. */
#define REPR_MEMO 4096
static struct { uint64_t bits; int len; char text[32]; } repr_memo[REPR_MEMO];

int hv_repr_float(double x, char out[32])
{
    uint64_t bits;
    memcpy(&bits, &x, sizeof bits);
    size_t slot = (size_t)((bits * 0x9E3779B97F4A7C15ull) >> 52) & (REPR_MEMO - 1);
    if (repr_memo[slot].len > 0 && repr_memo[slot].bits == bits) {
        memcpy(out, repr_memo[slot].text, (size_t)repr_memo[slot].len + 1);
        return repr_memo[slot].len;
    }
    int n = repr_float(x, out);
    if (n > 0 && n < 32) {
        repr_memo[slot].bits = bits;
        repr_memo[slot].len = n;
        memcpy(repr_memo[slot].text, out, (size_t)n + 1);
    }
    return n;
}

static int repr_float(double x, char out[32])
{
    char digits[32];
    int exp;
    char *o = out;
    if (!isfinite(x)) return -1;
    if (x == 0) {
        strcpy(out, signbit(x) ? "-0.0" : "0.0");
        return (int)strlen(out);
    }
    if (x < 0) { *o++ = '-'; x = -x; }
    if (shortest(x, digits, &exp) < 0) return -1;
    int nd = (int)strlen(digits);
    while (nd > 1 && digits[nd - 1] == '0') digits[--nd] = 0;
    int point = exp + 1; /* Python format_float_short: exponent form when decpt <= -4 or decpt > 16 */
    if (point > -4 && point <= 16) {
        if (point <= 0) {
            *o++ = '0';
            *o++ = '.';
            for (int k = 0; k < -point; k++) *o++ = '0';
            memcpy(o, digits, (size_t)nd);
            o += nd;
        } else if (point >= nd) {
            memcpy(o, digits, (size_t)nd);
            o += nd;
            for (int k = 0; k < point - nd; k++) *o++ = '0';
            *o++ = '.';
            *o++ = '0';
        } else {
            memcpy(o, digits, (size_t)point);
            o += point;
            *o++ = '.';
            memcpy(o, digits + point, (size_t)(nd - point));
            o += nd - point;
        }
        *o = 0;
    } else {
        *o++ = digits[0];
        if (nd > 1) {
            *o++ = '.';
            memcpy(o, digits + 1, (size_t)(nd - 1));
            o += nd - 1;
        }
        int e = point - 1;
        sprintf(o, "e%c%02d", e < 0 ? '-' : '+', e < 0 ? -e : e);
        o += strlen(o);
    }
    return (int)(o - out);
}

/* ======================================================================================= UTF-8 / WTF-8 */
/* code point at s[i] and the length, or -1; surrogates=1 accepts ED A0..BF (WTF-8 from escapes) */
static int codepoint(const unsigned char *s, size_t n, size_t i, int surrogates, unsigned *cp)
{
    unsigned b = s[i];
    int len;
    unsigned c, lo = 0x80, hi = 0xBF;
    if (b < 0x80) { *cp = b; return 1; }
    if (b >= 0xC2 && b <= 0xDF) { len = 1; c = b - 0xC0; }
    else if (b >= 0xE0 && b <= 0xEF) { len = 2; c = b - 0xE0; }
    else if (b >= 0xF0 && b <= 0xF4) { len = 3; c = b - 0xF0; }
    else return -1;
    if (b == 0xE0) lo = 0xA0;
    else if (b == 0xED && !surrogates) hi = 0x9F;
    else if (b == 0xF0) lo = 0x90;
    else if (b == 0xF4) hi = 0x8F;
    for (int k = 1; k <= len; k++) {
        if (i + (size_t)k >= n) return -1;
        unsigned d = s[i + (size_t)k];
        if (d < (k == 1 ? lo : 0x80) || d > (k == 1 ? hi : 0xBF)) return -1;
        c = c * 64 + (d - 0x80);
    }
    *cp = c;
    return len + 1;
}

int hv_valid_utf8(const char *text, size_t n)
{
    const unsigned char *s = (const unsigned char *)text;
    size_t i = 0;
    unsigned cp;
    while (i < n) {
        if (s[i] < 0x80) { i++; continue; }
        int k = codepoint(s, n, i, 0, &cp);
        if (k < 0) return 0;
        i += (size_t)k;
    }
    return 1;
}

static size_t utf8_char(unsigned cp, char *out)
{
    if (cp < 0x80) { out[0] = (char)cp; return 1; }
    if (cp < 0x800) { out[0] = (char)(0xC0 + cp / 64); out[1] = (char)(0x80 + cp % 64); return 2; }
    if (cp < 0x10000) {
        out[0] = (char)(0xE0 + cp / 4096);
        out[1] = (char)(0x80 + (cp / 64) % 64);
        out[2] = (char)(0x80 + cp % 64);
        return 3;
    }
    out[0] = (char)(0xF0 + cp / 262144);
    out[1] = (char)(0x80 + (cp / 4096) % 64);
    out[2] = (char)(0x80 + (cp / 64) % 64);
    out[3] = (char)(0x80 + cp % 64);
    return 4;
}

/* ============================================================================================== encode */
int hv_canon_quote(hv_sb *sb, const char *text, size_t n)
{
    const unsigned char *s = (const unsigned char *)text;
    static const char hexd[] = "0123456789abcdef";
    size_t i = 0, run = 0;
    if (hv_sb_putc(sb, '"') < 0) return -1;
    while (i < n) {
        unsigned b = s[i];
        if (b >= 0x20 && b <= 0x7E && b != '"' && b != '\\') { i++; continue; }
        if (i > run && hv_sb_put(sb, s + run, i - run) < 0) return -1;
        unsigned cp;
        int k = codepoint(s, n, i, 1, &cp);
        if (k < 0) return -1;
        char esc[16];
        size_t el;
        switch (cp) {
        case 8: memcpy(esc, "\\b", 2); el = 2; break;
        case 9: memcpy(esc, "\\t", 2); el = 2; break;
        case 10: memcpy(esc, "\\n", 2); el = 2; break;
        case 12: memcpy(esc, "\\f", 2); el = 2; break;
        case 13: memcpy(esc, "\\r", 2); el = 2; break;
        case 34: memcpy(esc, "\\\"", 2); el = 2; break;
        case 92: memcpy(esc, "\\\\", 2); el = 2; break;
        default:
            if (cp < 0x10000) {
                esc[0] = '\\'; esc[1] = 'u';
                esc[2] = hexd[(cp >> 12) & 15]; esc[3] = hexd[(cp >> 8) & 15];
                esc[4] = hexd[(cp >> 4) & 15]; esc[5] = hexd[cp & 15];
                el = 6;
            } else {
                unsigned v = cp - 0x10000, hs = 0xD800 + v / 1024, ls = 0xDC00 + v % 1024;
                esc[0] = '\\'; esc[1] = 'u';
                esc[2] = hexd[(hs >> 12) & 15]; esc[3] = hexd[(hs >> 8) & 15];
                esc[4] = hexd[(hs >> 4) & 15]; esc[5] = hexd[hs & 15];
                esc[6] = '\\'; esc[7] = 'u';
                esc[8] = hexd[(ls >> 12) & 15]; esc[9] = hexd[(ls >> 8) & 15];
                esc[10] = hexd[(ls >> 4) & 15]; esc[11] = hexd[ls & 15];
                el = 12;
            }
        }
        if (hv_sb_put(sb, esc, el) < 0) return -1;
        i += (size_t)k;
        run = i;
    }
    if (i > run && hv_sb_put(sb, s + run, i - run) < 0) return -1;
    return hv_sb_putc(sb, '"');
}

int hv_key_cmp(const char *a, size_t an, const char *b, size_t bn)
{
    size_t n = an < bn ? an : bn;
    int c = memcmp(a, b, n);
    if (c) return c;
    return an < bn ? -1 : (an > bn ? 1 : 0);
}

static int fail_enc(hv_err *e, const char *what)
{
    return hv_err_setf(e, HV_BUG, "CANON-ENCODE", "canon: %s", what);
}

static int pair_cmp(const void *x, const void *y)
{
    const jv_pair *a = *(const jv_pair *const *)x, *b = *(const jv_pair *const *)y;
    return hv_key_cmp(a->k, a->klen, b->k, b->klen);
}

/* insertion sort of pair pointers by key for small objects, qsort beyond 32 (no quadratic time on big ones) */
static void sort_pairs(const jv_pair **p, size_t n)
{
    if (n > 32) {
        qsort(p, n, sizeof *p, pair_cmp);
        return;
    }
    for (size_t i = 1; i < n; i++) {
        const jv_pair *x = p[i];
        size_t j = i;
        while (j > 0 && hv_key_cmp(p[j - 1]->k, p[j - 1]->klen, x->k, x->klen) > 0) {
            p[j] = p[j - 1];
            j--;
        }
        p[j] = x;
    }
}

/* duplicate keys of a big object (> 32 pairs): sorted pointers, equal neighbours; 1 when a key repeats */
static int has_duplicate(const jv *obj)
{
    const jv_pair **order = malloc(sizeof(*order) * obj->len);
    if (!order) hv_fatal("OUT-OF-MEMORY");
    for (uint32_t i = 0; i < obj->len; i++) order[i] = &obj->u.o[i];
    qsort(order, obj->len, sizeof *order, pair_cmp);
    int dup = 0;
    for (uint32_t i = 1; i < obj->len && !dup; i++)
        dup = pair_cmp(&order[i - 1], &order[i]) == 0;
    free(order);
    return dup;
}

static int encode_value(hv_sb *sb, const jv *v, int depth, hv_err *e)
{
    char num[40];
    if (depth > 200) return fail_enc(e, "nesting too deep");
    if (!v) return fail_enc(e, "missing value");
    switch (v->kind) {
    case JV_NULL: return hv_sb_put(sb, "null", 4) < 0 ? fail_enc(e, "output limit") : 0;
    case JV_TRUE: return hv_sb_put(sb, "true", 4) < 0 ? fail_enc(e, "output limit") : 0;
    case JV_FALSE: return hv_sb_put(sb, "false", 5) < 0 ? fail_enc(e, "output limit") : 0;
    case JV_INT:
        if (v->u.i > JV_TWO53 || v->u.i < -JV_TWO53) return fail_enc(e, "integer beyond 2^53");
        snprintf(num, sizeof num, "%lld", (long long)v->u.i);
        return hv_sb_puts(sb, num) < 0 ? fail_enc(e, "output limit") : 0;
    case JV_FLOAT: {
        int n = hv_repr_float(v->u.f, num);
        if (n < 0) return fail_enc(e, "float is not finite");
        return hv_sb_put(sb, num, (size_t)n) < 0 ? fail_enc(e, "output limit") : 0;
    }
    case JV_STR:
        return hv_canon_quote(sb, v->u.s, v->len) < 0 ? fail_enc(e, "string is not UTF-8") : 0;
    case JV_ARR:
        if (hv_sb_putc(sb, '[') < 0) return fail_enc(e, "output limit");
        for (uint32_t i = 0; i < v->len; i++) {
            if (i && hv_sb_putc(sb, ',') < 0) return fail_enc(e, "output limit");
            if (encode_value(sb, v->u.a[i], depth + 1, e) < 0) return -1;
        }
        return hv_sb_putc(sb, ']') < 0 ? fail_enc(e, "output limit") : 0;
    case JV_OBJ: {
        const jv_pair *small[32];
        const jv_pair **order = small;
        if (v->len > 32) {
            order = malloc(sizeof(*order) * v->len);
            if (!order) hv_fatal("OUT-OF-MEMORY");
        }
        for (uint32_t i = 0; i < v->len; i++) order[i] = &v->u.o[i];
        sort_pairs(order, v->len);
        int rc = 0;
        if (hv_sb_putc(sb, '{') < 0) rc = fail_enc(e, "output limit");
        for (uint32_t i = 0; rc == 0 && i < v->len; i++) {
            if (i && hv_sb_putc(sb, ',') < 0) { rc = fail_enc(e, "output limit"); break; }
            if (hv_canon_quote(sb, order[i]->k, order[i]->klen) < 0) { rc = fail_enc(e, "key is not UTF-8"); break; }
            if (hv_sb_putc(sb, ':') < 0) { rc = fail_enc(e, "output limit"); break; }
            rc = encode_value(sb, order[i]->v, depth + 1, e);
        }
        if (rc == 0 && hv_sb_putc(sb, '}') < 0) rc = fail_enc(e, "output limit");
        if (order != small) free(order);
        return rc;
    }
    }
    return fail_enc(e, "unknown kind");
}

int hv_canon_encode(hv_sb *sb, const jv *v, hv_err *e) { return encode_value(sb, v, 0, e); }

char *hv_canon_encode_a(hv_arena *a, const jv *v, size_t *len, hv_err *e)
{
    hv_sb sb;
    hv_sb_init(&sb, 0);
    if (hv_canon_encode(&sb, v, e) < 0) {
        hv_sb_free(&sb);
        return NULL;
    }
    char *out = hv_strndup(a, hv_sb_cstr(&sb), sb.len);
    if (len) *len = sb.len;
    hv_sb_free(&sb);
    return out;
}

int hv_digest(const jv *v, char out[65], hv_err *e)
{
    hv_sb sb;
    hv_sb_init(&sb, 0);
    if (hv_canon_encode(&sb, v, e) < 0) {
        hv_sb_free(&sb);
        return -1;
    }
    hv_sha256_hex(sb.buf ? sb.buf : "", sb.len, out);
    hv_sb_free(&sb);
    return 0;
}

/* ============================================================================================== decode */
typedef struct dec {
    hv_arena *a;
    const char *s;
    size_t n;
    hv_err *e;
    int failed;
} dec;

static int fail_at(dec *d, size_t i, const char *what)
{
    if (!d->failed) {
        hv_err_setf(d->e, HV_VALUE_ERROR, "CANON-DECODE", "canon: %s at byte %zu", what, i + 1);
        d->failed = 1;
    }
    return -1;
}

static size_t skip_ws(dec *d, size_t i)
{
    while (i < d->n && (d->s[i] == ' ' || d->s[i] == '\t' || d->s[i] == '\n' || d->s[i] == '\r')) i++;
    return i;
}

static int hex4(dec *d, size_t i, unsigned *out)
{
    unsigned v = 0;
    if (i + 4 > d->n) return 0;
    for (size_t k = 0; k < 4; k++) {
        char c = d->s[i + k];
        v <<= 4;
        if (c >= '0' && c <= '9') v |= (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') v |= (unsigned)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= (unsigned)(c - 'A' + 10);
        else return 0;
    }
    *out = v;
    return 1;
}

/* s[i]=='"'; result appended to sb; returns index after the closing quote, or (size_t)-1 */
static size_t parse_string(dec *d, size_t i, hv_sb *sb)
{
    i++;
    for (;;) {
        size_t j = i;
        while (j < d->n) {
            unsigned char c = (unsigned char)d->s[j];
            if (c < 0x20 || c == '"' || c == '\\') break;
            j++;
        }
        if (j >= d->n) { fail_at(d, i, "unterminated string"); return (size_t)-1; }
        if (j > i) hv_sb_put(sb, d->s + i, j - i);
        char c = d->s[j];
        if (c == '"') return j + 1;
        if (c != '\\') { fail_at(d, j, "invalid control character"); return (size_t)-1; }
        if (j + 1 >= d->n) { fail_at(d, j, "invalid escape"); return (size_t)-1; }
        char x = d->s[j + 1];
        if (x != 'u') {
            char out;
            switch (x) {
            case '"': out = '"'; break;
            case '\\': out = '\\'; break;
            case '/': out = '/'; break;
            case 'b': out = '\b'; break;
            case 'f': out = '\f'; break;
            case 'n': out = '\n'; break;
            case 'r': out = '\r'; break;
            case 't': out = '\t'; break;
            default: fail_at(d, j, "invalid escape"); return (size_t)-1;
            }
            hv_sb_putc(sb, out);
            i = j + 2;
        } else {
            unsigned cp, low;
            char buf[4];
            if (!hex4(d, j + 2, &cp)) { fail_at(d, j, "invalid \\uXXXX escape"); return (size_t)-1; }
            i = j + 6;
            if (cp >= 0xD800 && cp <= 0xDBFF && i + 1 < d->n && d->s[i] == '\\' && d->s[i + 1] == 'u') {
                if (!hex4(d, i + 2, &low)) { fail_at(d, i, "invalid \\uXXXX escape"); return (size_t)-1; }
                if (low >= 0xDC00 && low <= 0xDFFF) {
                    cp = 0x10000 + (cp - 0xD800) * 1024 + (low - 0xDC00);
                    i += 6;
                }
            }
            hv_sb_put(sb, buf, utf8_char(cp, buf));
        }
    }
}

static jv *parse_value(dec *d, size_t *pi, int depth);

static jv *parse_number(dec *d, size_t *pi)
{
    size_t i = *pi, j = i;
    int is_float = 0;
    if (j < d->n && d->s[j] == '-') j++;
    if (j < d->n && d->s[j] == '0') j++;
    else if (j < d->n && d->s[j] >= '1' && d->s[j] <= '9') {
        while (j < d->n && d->s[j] >= '0' && d->s[j] <= '9') j++;
    } else {
        fail_at(d, i, "invalid value");
        return NULL;
    }
    if (j + 1 < d->n && d->s[j] == '.' && d->s[j + 1] >= '0' && d->s[j + 1] <= '9') {
        is_float = 1;
        j++;
        while (j < d->n && d->s[j] >= '0' && d->s[j] <= '9') j++;
    }
    if (j < d->n && (d->s[j] == 'e' || d->s[j] == 'E')) {
        size_t k = j + 1;
        if (k < d->n && (d->s[k] == '+' || d->s[k] == '-')) k++;
        if (k < d->n && d->s[k] >= '0' && d->s[k] <= '9') {
            is_float = 1;
            j = k;
            while (j < d->n && d->s[j] >= '0' && d->s[j] <= '9') j++;
        }
    }
    size_t len = j - i;
    char small[64], *raw = small;
    if (len >= sizeof small) raw = hv_alloc(d->a, len + 1);
    memcpy(raw, d->s + i, len);
    raw[len] = 0;
    *pi = j;
    if (is_float) {
        double x = strtod(raw, NULL);
        if (!isfinite(x)) { fail_at(d, i, "nonfinite number"); return NULL; }
        return jv_float(d->a, x);
    }
    const char *mag = raw[0] == '-' ? raw + 1 : raw;
    size_t ml = strlen(mag);
    if (ml > 16 || (ml == 16 && strcmp(mag, "9007199254740992") > 0)) {
        fail_at(d, i, "integer beyond 2^53");
        return NULL;
    }
    long long x = strtoll(raw, NULL, 10);
    return jv_int(d->a, (int64_t)x); /* -0 is 0 */
}

static jv *parse_value(dec *d, size_t *pi, int depth)
{
    size_t i;
    if (depth > 64) { fail_at(d, *pi, "nesting limit"); return NULL; }
    i = skip_ws(d, *pi);
    if (i >= d->n) { fail_at(d, i, "invalid value"); return NULL; }
    char c = d->s[i];
    if (c == '{') {
        jv *obj = jv_obj(d->a);
        hv_sb key;
        hv_sb_init(&key, 0);
        i = skip_ws(d, i + 1);
        if (i < d->n && d->s[i] == '}') { *pi = i + 1; hv_sb_free(&key); return obj; }
        for (;;) {
            if (i >= d->n || d->s[i] != '"') { fail_at(d, i, "expected property name"); break; }
            hv_sb_reset(&key);
            size_t k = parse_string(d, i, &key);
            if (k == (size_t)-1) break;
            i = skip_ws(d, k);
            if (i >= d->n || d->s[i] != ':') { fail_at(d, i, "expected colon"); break; }
            /* small objects: linear search per key; big ones: one sorted check at the end (no quadratic time) */
            if (obj->len < 32 && jv_getn(obj, hv_sb_cstr(&key), key.len)) { fail_at(d, i, "duplicate field"); break; }
            size_t at = i + 1;
            jv *value = parse_value(d, &at, depth + 1);
            if (!value) break;
            jv_append_pair(d->a, obj, hv_sb_cstr(&key), key.len, value);
            i = skip_ws(d, at);
            if (i < d->n && d->s[i] == '}') {
                if (obj->len > 32 && has_duplicate(obj)) { fail_at(d, i, "duplicate field"); break; }
                *pi = i + 1; hv_sb_free(&key); return obj;
            }
            if (i >= d->n || d->s[i] != ',') { fail_at(d, i, "expected , or }"); break; }
            i = skip_ws(d, i + 1);
        }
        hv_sb_free(&key);
        return NULL;
    }
    if (c == '[') {
        jv *arr = jv_arr(d->a);
        i = skip_ws(d, i + 1);
        if (i < d->n && d->s[i] == ']') { *pi = i + 1; return arr; }
        for (;;) {
            size_t at = i;
            jv *value = parse_value(d, &at, depth + 1);
            if (!value) return NULL;
            jv_push(d->a, arr, value);
            i = skip_ws(d, at);
            if (i < d->n && d->s[i] == ']') { *pi = i + 1; return arr; }
            if (i >= d->n || d->s[i] != ',') { fail_at(d, i, "expected , or ]"); return NULL; }
            i = i + 1;
        }
    }
    if (c == '"') {
        hv_sb sb;
        hv_sb_init(&sb, 0);
        size_t k = parse_string(d, i, &sb);
        if (k == (size_t)-1) { hv_sb_free(&sb); return NULL; }
        jv *v = jv_strn(d->a, hv_sb_cstr(&sb), sb.len);
        hv_sb_free(&sb);
        *pi = k;
        return v;
    }
    if (d->n - i >= 4 && memcmp(d->s + i, "null", 4) == 0) { *pi = i + 4; return jv_null(); }
    if (d->n - i >= 4 && memcmp(d->s + i, "true", 4) == 0) { *pi = i + 4; return jv_bool(1); }
    if (d->n - i >= 5 && memcmp(d->s + i, "false", 5) == 0) { *pi = i + 5; return jv_bool(0); }
    *pi = i;
    return parse_number(d, pi);
}

static int check_text(dec *d)
{
    if (d->n >= 3 && (unsigned char)d->s[0] == 0xEF && (unsigned char)d->s[1] == 0xBB && (unsigned char)d->s[2] == 0xBF)
        return fail_at(d, 0, "unexpected UTF-8 BOM");
    if (!hv_valid_utf8(d->s, d->n)) return fail_at(d, 0, "invalid UTF-8");
    return 0;
}

jv *hv_canon_decode(hv_arena *a, const char *text, size_t n, hv_err *e)
{
    dec d = {a, text, n, e, 0};
    size_t i = 0;
    if (check_text(&d) < 0) return NULL;
    jv *v = parse_value(&d, &i, 0);
    if (!v) return NULL;
    i = skip_ws(&d, i);
    if (i < n) { fail_at(&d, i, "extra data"); return NULL; }
    return v;
}

/* structural skip of one value (canon.lua skip_value); returns the index after it or (size_t)-1 */
static size_t skip_value(dec *d, size_t i)
{
    i = skip_ws(d, i);
    if (i < d->n && d->s[i] == '"') {
        size_t j = i + 1;
        for (;;) {
            while (j < d->n && d->s[j] != '"' && d->s[j] != '\\') j++;
            if (j >= d->n) { fail_at(d, i, "unterminated string"); return (size_t)-1; }
            if (d->s[j] == '"') return j + 1;
            j += 2;
        }
    }
    if (i < d->n && (d->s[i] == '{' || d->s[i] == '[')) {
        int depth = 0;
        size_t j = i;
        for (;;) {
            while (j < d->n && d->s[j] != '[' && d->s[j] != ']' && d->s[j] != '{' && d->s[j] != '}' && d->s[j] != '"') j++;
            if (j >= d->n) { fail_at(d, i, "unterminated container"); return (size_t)-1; }
            char c = d->s[j];
            if (c == '"') {
                j = skip_value(d, j);
                if (j == (size_t)-1) return j;
            } else {
                if (c == '{' || c == '[') depth++;
                else depth--;
                if (depth > 64) { fail_at(d, j, "nesting limit"); return (size_t)-1; }
                j++;
                if (depth == 0) return j;
            }
        }
    }
    size_t at = i;
    if (!parse_value(d, &at, 0)) return (size_t)-1;
    return at;
}

jv *hv_canon_decode_keys(hv_arena *a, const char *text, size_t n, const char *const *keys, hv_err *e)
{
    dec d = {a, text, n, e, 0};
    jv *obj, *seen;
    hv_sb key;
    size_t i;
    if (check_text(&d) < 0) return NULL;
    i = skip_ws(&d, 0);
    if (i >= n || text[i] != '{') { fail_at(&d, i, "expected object"); return NULL; }
    obj = jv_obj(a);
    seen = jv_obj(a);
    hv_sb_init(&key, 0);
    i = skip_ws(&d, i + 1);
    if (i < n && text[i] == '}') i++;
    else {
        for (;;) {
            if (i >= n || text[i] != '"') { fail_at(&d, i, "expected property name"); goto bad; }
            hv_sb_reset(&key);
            size_t k = parse_string(&d, i, &key);
            if (k == (size_t)-1) goto bad;
            i = skip_ws(&d, k);
            if (i >= n || text[i] != ':') { fail_at(&d, i, "expected colon"); goto bad; }
            if (jv_getn(seen, hv_sb_cstr(&key), key.len)) { fail_at(&d, i, "duplicate field"); goto bad; }
            jv_setn(a, seen, hv_sb_cstr(&key), key.len, jv_bool(1));
            int wanted = 0;
            for (const char *const *kk = keys; kk && *kk; kk++)
                if (strlen(*kk) == key.len && memcmp(*kk, hv_sb_cstr(&key), key.len) == 0) wanted = 1;
            if (wanted) {
                size_t at = i + 1;
                jv *value = parse_value(&d, &at, 1);
                if (!value) goto bad;
                jv_setn(a, obj, hv_sb_cstr(&key), key.len, value);
                i = at;
            } else {
                i = skip_value(&d, i + 1);
                if (i == (size_t)-1) goto bad;
            }
            i = skip_ws(&d, i);
            if (i < n && text[i] == '}') { i++; break; }
            if (i >= n || text[i] != ',') { fail_at(&d, i, "expected , or }"); goto bad; }
            i = skip_ws(&d, i + 1);
        }
    }
    hv_sb_free(&key);
    i = skip_ws(&d, i);
    if (i < n) { fail_at(&d, i, "extra data"); return NULL; }
    return obj;
bad:
    hv_sb_free(&key);
    return NULL;
}

/* ================================================================================================ paths */
int hv_safe_directory(const char *path)
{
    if (!path || path[0] != '/' || !path[1]) return 0;
    if (strstr(path, "..")) return 0;
    for (const char *p = path; *p; p++) {
        char c = *p;
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '.' ||
              c == '/' || c == '-'))
            return 0;
    }
    return 1;
}

int hv_safe_file_path(const char *path)
{
    const char *slash = path ? strrchr(path, '/') : NULL;
    char dir[512];
    if (!slash || slash == path || (size_t)(slash - path) >= sizeof dir || !slash[1]) return 0;
    memcpy(dir, path, (size_t)(slash - path));
    dir[slash - path] = 0;
    if (!hv_safe_directory(dir)) return 0;
    for (const char *p = slash + 1; *p; p++) {
        char c = *p;
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '.' || c == '-'))
            return 0;
    }
    return 1;
}
