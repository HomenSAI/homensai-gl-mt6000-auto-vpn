/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * json.c: arena, string builder, JSON values and the Python value semantics of py.lua. */
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "hv_json.h"
#include "hv_canon.h"
#include "hv_err.h"

/* ============================================================================================== arena */
struct hv_chunk {
    hv_chunk *next;
    size_t used, size;
    unsigned char data[];
};

#define CHUNK_MIN (64u * 1024u)

void hv_arena_init(hv_arena *a, const char *name, size_t limit)
{
    a->head = NULL;
    a->total = 0;
    a->limit = limit ? limit : (size_t)4 * 1024 * 1024;
    a->name = name ? name : "arena";
}

void *hv_alloc(hv_arena *a, size_t n)
{
    hv_chunk *c = a->head;
    n = (n + 7u) & ~(size_t)7u;
    if (n == 0) n = 8;
    if (!c || c->size - c->used < n) {
        size_t size = n > CHUNK_MIN ? n : CHUNK_MIN;
        if (a->total + size + sizeof(hv_chunk) > a->limit) hv_fatal("ARENA-LIMIT");
        c = malloc(sizeof(hv_chunk) + size);
        if (!c) hv_fatal("OUT-OF-MEMORY");
        c->size = size;
        c->used = 0;
        a->total += size + sizeof(hv_chunk);
        if (a->head && n > CHUNK_MIN) { /* keep filling the current chunk; the big one goes behind it */
            c->next = a->head->next;
            a->head->next = c;
        } else {
            c->next = a->head;
            a->head = c;
        }
    }
    void *p = c->data + c->used;
    c->used += n;
    memset(p, 0, n);
    return p;
}

char *hv_strndup(hv_arena *a, const char *s, size_t n)
{
    char *p = hv_alloc(a, n + 1);
    if (n) memcpy(p, s, n);
    p[n] = 0;
    return p;
}

char *hv_strdup(hv_arena *a, const char *s) { return hv_strndup(a, s, strlen(s)); }

char *hv_sprintf(hv_arena *a, const char *fmt, ...)
{
    va_list ap;
    char small[256];
    va_start(ap, fmt);
    int n = vsnprintf(small, sizeof small, fmt, ap);
    va_end(ap);
    if (n < 0) return hv_strdup(a, "");
    if ((size_t)n < sizeof small) return hv_strndup(a, small, (size_t)n);
    char *p = hv_alloc(a, (size_t)n + 1);
    va_start(ap, fmt);
    vsnprintf(p, (size_t)n + 1, fmt, ap);
    va_end(ap);
    return p;
}

void hv_arena_reset(hv_arena *a)
{
    hv_chunk *c = a->head;
    /* keep one standard chunk to avoid malloc churn between passes */
    hv_chunk *keep = NULL;
    while (c) {
        hv_chunk *next = c->next;
        if (!keep && c->size == CHUNK_MIN) keep = c;
        else free(c);
        c = next;
    }
    a->head = keep;
    a->total = 0;
    if (keep) {
        keep->next = NULL;
        keep->used = 0;
        a->total = keep->size + sizeof(hv_chunk);
    }
}

void hv_arena_free(hv_arena *a)
{
    hv_chunk *c = a->head;
    while (c) {
        hv_chunk *next = c->next;
        free(c);
        c = next;
    }
    a->head = NULL;
    a->total = 0;
}

size_t hv_arena_used(const hv_arena *a) { return a->total; }

/* ===================================================================================== string builder */
void hv_sb_init(hv_sb *sb, size_t limit)
{
    sb->buf = NULL;
    sb->len = sb->cap = 0;
    sb->limit = limit ? limit : (size_t)32 * 1024 * 1024;
    sb->overflow = 0;
}

void hv_sb_reset(hv_sb *sb)
{
    sb->len = 0;
    sb->overflow = 0;
    if (sb->buf) sb->buf[0] = 0;
}

void hv_sb_free(hv_sb *sb)
{
    free(sb->buf);
    sb->buf = NULL;
    sb->len = sb->cap = 0;
}

static int sb_grow(hv_sb *sb, size_t extra)
{
    if (sb->len + extra + 1 > sb->limit) {
        sb->overflow = 1;
        return -1;
    }
    if (sb->len + extra + 1 <= sb->cap) return 0;
    size_t cap = sb->cap ? sb->cap : 256;
    while (cap < sb->len + extra + 1) cap *= 2;
    if (cap > sb->limit) cap = sb->limit;
    char *p = realloc(sb->buf, cap);
    if (!p) hv_fatal("OUT-OF-MEMORY");
    sb->buf = p;
    sb->cap = cap;
    return 0;
}

int hv_sb_put(hv_sb *sb, const void *data, size_t n)
{
    if (sb_grow(sb, n) < 0) return -1;
    if (n) memcpy(sb->buf + sb->len, data, n);
    sb->len += n;
    sb->buf[sb->len] = 0;
    return 0;
}

int hv_sb_putc(hv_sb *sb, char c) { return hv_sb_put(sb, &c, 1); }
int hv_sb_puts(hv_sb *sb, const char *s) { return hv_sb_put(sb, s, strlen(s)); }

int hv_sb_printf(hv_sb *sb, const char *fmt, ...)
{
    va_list ap;
    char small[256];
    va_start(ap, fmt);
    int n = vsnprintf(small, sizeof small, fmt, ap);
    va_end(ap);
    if (n < 0) return -1;
    if ((size_t)n < sizeof small) return hv_sb_put(sb, small, (size_t)n);
    if (sb_grow(sb, (size_t)n) < 0) return -1;
    va_start(ap, fmt);
    vsnprintf(sb->buf + sb->len, (size_t)n + 1, fmt, ap);
    va_end(ap);
    sb->len += (size_t)n;
    return 0;
}

const char *hv_sb_cstr(hv_sb *sb)
{
    if (!sb->buf) {
        if (sb_grow(sb, 0) < 0) return "";
        sb->buf[0] = 0;
    }
    return sb->buf;
}

/* ============================================================================================= values */
static jv JV_NULL_V = {JV_NULL, 0, 0, {0}};
static jv JV_TRUE_V = {JV_TRUE, 0, 0, {0}};
static jv JV_FALSE_V = {JV_FALSE, 0, 0, {0}};

jv *jv_null(void) { return &JV_NULL_V; }
jv *jv_bool(int b) { return b ? &JV_TRUE_V : &JV_FALSE_V; }

static jv *node(hv_arena *a, int kind)
{
    jv *v = hv_alloc(a, sizeof *v);
    v->kind = (uint8_t)kind;
    return v;
}

jv *jv_int(hv_arena *a, int64_t i)
{
    jv *v = node(a, JV_INT);
    v->u.i = i;
    return v;
}

jv *jv_float(hv_arena *a, double f)
{
    jv *v = node(a, JV_FLOAT);
    v->u.f = f;
    return v;
}

jv *jv_strn(hv_arena *a, const char *s, size_t n)
{
    jv *v = node(a, JV_STR);
    v->u.s = hv_strndup(a, s, n);
    v->len = (uint32_t)n;
    return v;
}

jv *jv_str(hv_arena *a, const char *s) { return jv_strn(a, s ? s : "", s ? strlen(s) : 0); }
jv *jv_arr(hv_arena *a) { return node(a, JV_ARR); }
jv *jv_obj(hv_arena *a) { return node(a, JV_OBJ); }

static void reserve(hv_arena *a, jv *v, size_t want, size_t elem)
{
    if (want <= v->cap) return;
    uint32_t cap = v->cap ? v->cap * 2 : 4;
    while (cap < want) cap *= 2;
    void *p = hv_alloc(a, (size_t)cap * elem);
    if (v->len) memcpy(p, v->kind == JV_ARR ? (void *)v->u.a : (void *)v->u.o, (size_t)v->len * elem);
    if (v->kind == JV_ARR) v->u.a = p;
    else v->u.o = p;
    v->cap = cap;
}

void jv_push(hv_arena *a, jv *arr, jv *v)
{
    if (!jv_is_arr(arr)) hv_fatal("jv_push: not an array");
    reserve(a, arr, (size_t)arr->len + 1, sizeof(jv *));
    arr->u.a[arr->len++] = v ? v : jv_null();
}

void jv_insert(hv_arena *a, jv *arr, size_t index, jv *v)
{
    if (!jv_is_arr(arr)) hv_fatal("jv_insert: not an array");
    if (index > arr->len) index = arr->len;
    reserve(a, arr, (size_t)arr->len + 1, sizeof(jv *));
    memmove(arr->u.a + index + 1, arr->u.a + index, (arr->len - index) * sizeof(jv *));
    arr->u.a[index] = v ? v : jv_null();
    arr->len++;
}

void jv_remove_at(jv *arr, size_t index)
{
    if (!jv_is_arr(arr) || index >= arr->len) return;
    memmove(arr->u.a + index, arr->u.a + index + 1, (arr->len - index - 1) * sizeof(jv *));
    arr->len--;
}

jv *jv_at(const jv *arr, size_t i)
{
    if (!jv_is_arr(arr) || i >= arr->len) return NULL;
    return arr->u.a[i];
}

size_t jv_len(const jv *v)
{
    if (!v) return 0;
    if (v->kind == JV_ARR || v->kind == JV_OBJ || v->kind == JV_STR) return v->len;
    return 0;
}

jv *jv_getn(const jv *obj, const char *key, size_t klen)
{
    if (!jv_is_obj(obj)) return NULL;
    for (uint32_t i = 0; i < obj->len; i++) {
        jv_pair *p = &obj->u.o[i];
        if (p->klen == klen && memcmp(p->k, key, klen) == 0) return p->v;
    }
    return NULL;
}

jv *jv_get(const jv *obj, const char *key) { return jv_getn(obj, key, strlen(key)); }
int jv_has(const jv *obj, const char *key) { return jv_get(obj, key) != NULL; }

void jv_setn(hv_arena *a, jv *obj, const char *key, size_t klen, jv *v)
{
    if (!jv_is_obj(obj)) hv_fatal("jv_set: not an object");
    for (uint32_t i = 0; i < obj->len; i++) {
        jv_pair *p = &obj->u.o[i];
        if (p->klen == klen && memcmp(p->k, key, klen) == 0) {
            if (v) p->v = v;
            else {
                memmove(p, p + 1, (obj->len - i - 1) * sizeof *p);
                obj->len--;
            }
            return;
        }
    }
    if (!v) return;
    reserve(a, obj, (size_t)obj->len + 1, sizeof(jv_pair));
    jv_pair *p = &obj->u.o[obj->len++];
    p->k = hv_strndup(a, key, klen);
    p->klen = (uint32_t)klen;
    p->v = v;
}

void jv_set(hv_arena *a, jv *obj, const char *key, jv *v) { jv_setn(a, obj, key, strlen(key), v); }

void jv_append_pair(hv_arena *a, jv *obj, const char *key, size_t klen, jv *v)
{
    if (!jv_is_obj(obj) || !v) hv_fatal("jv_append_pair: not an object");
    reserve(a, obj, (size_t)obj->len + 1, sizeof(jv_pair));
    jv_pair *p = &obj->u.o[obj->len++];
    p->k = hv_strndup(a, key, klen);
    p->klen = (uint32_t)klen;
    p->v = v;
}

void jv_del(jv *obj, const char *key)
{
    if (!jv_is_obj(obj)) return;
    size_t klen = strlen(key);
    for (uint32_t i = 0; i < obj->len; i++) {
        jv_pair *p = &obj->u.o[i];
        if (p->klen == klen && memcmp(p->k, key, klen) == 0) {
            memmove(p, p + 1, (obj->len - i - 1) * sizeof *p);
            obj->len--;
            return;
        }
    }
}

int jv_num(const jv *v, double *out)
{
    if (!v) return 0;
    if (v->kind == JV_INT) { *out = (double)v->u.i; return 1; }
    if (v->kind == JV_FLOAT) { *out = v->u.f; return 1; }
    return 0;
}

double jv_numd(const jv *v, double dflt)
{
    double x;
    return jv_num(v, &x) ? x : dflt;
}

int jv_finite(const jv *v)
{
    double x;
    return jv_num(v, &x) && isfinite(x);
}

const char *jv_cstr(const jv *v) { return jv_is_str(v) ? v->u.s : NULL; }

int jv_str_is(const jv *v, const char *lit)
{
    if (!jv_is_str(v)) return 0;
    size_t n = strlen(lit);
    return v->len == n && memcmp(v->u.s, lit, n) == 0;
}

int jv_str_eq(const jv *a, const jv *b)
{
    return jv_is_str(a) && jv_is_str(b) && a->len == b->len && memcmp(a->u.s, b->u.s, a->len) == 0;
}

int jv_hex(const jv *v, size_t n)
{
    if (!jv_is_str(v) || v->len != n) return 0;
    for (size_t i = 0; i < n; i++) {
        char c = v->u.s[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;
    }
    return 1;
}

jv *jv_getd(const jv *obj, const char *key, jv *dflt)
{
    jv *v = jv_get(obj, key);
    return jv_isnone(v) ? dflt : v;
}

jv *jv_copy(hv_arena *a, const jv *v)
{
    if (!v) return NULL;
    switch (v->kind) {
    case JV_NULL: return jv_null();
    case JV_TRUE: return jv_bool(1);
    case JV_FALSE: return jv_bool(0);
    case JV_INT: return jv_int(a, v->u.i);
    case JV_FLOAT: return jv_float(a, v->u.f);
    case JV_STR: return jv_strn(a, v->u.s, v->len);
    case JV_ARR: {
        jv *out = jv_arr(a);
        reserve(a, out, v->len, sizeof(jv *));
        for (uint32_t i = 0; i < v->len; i++) out->u.a[i] = jv_copy(a, v->u.a[i]);
        out->len = v->len;
        return out;
    }
    case JV_OBJ: {
        jv *out = jv_obj(a);
        reserve(a, out, v->len, sizeof(jv_pair));
        for (uint32_t i = 0; i < v->len; i++) {
            out->u.o[i].k = hv_strndup(a, v->u.o[i].k, v->u.o[i].klen);
            out->u.o[i].klen = v->u.o[i].klen;
            out->u.o[i].v = jv_copy(a, v->u.o[i].v);
        }
        out->len = v->len;
        return out;
    }
    }
    return NULL;
}

jv *jv_shallow(hv_arena *a, const jv *v)
{
    if (jv_is_arr(v)) {
        jv *out = jv_arr(a);
        for (uint32_t i = 0; i < v->len; i++) jv_push(a, out, v->u.a[i]);
        return out;
    }
    if (jv_is_obj(v)) {
        jv *out = jv_obj(a);
        for (uint32_t i = 0; i < v->len; i++) jv_setn(a, out, v->u.o[i].k, v->u.o[i].klen, v->u.o[i].v);
        return out;
    }
    return (jv *)v;
}

void jv_update(hv_arena *a, jv *dst, const jv *src)
{
    if (!jv_is_obj(src)) return;
    for (uint32_t i = 0; i < src->len; i++) jv_setn(a, dst, src->u.o[i].k, src->u.o[i].klen, src->u.o[i].v);
}

jv *jv_merge(hv_arena *a, const jv *x, const jv *y)
{
    jv *out = jv_obj(a);
    jv_update(a, out, x);
    jv_update(a, out, y);
    return out;
}

/* ===================================================================================== Python values */
int jv_py_eq(const jv *a, const jv *b)
{
    double x = 0, y = 0;
    if (jv_isnone(a) || jv_isnone(b)) return jv_isnone(a) && jv_isnone(b);
    if (jv_is_bool(a) || jv_is_bool(b)) return a->kind == b->kind;
    int na = jv_num(a, &x), nb = jv_num(b, &y);
    if (na || nb) return na && nb && x == y;
    if (a->kind != b->kind) return 0;
    if (a->kind == JV_STR) return jv_str_eq(a, b);
    if (a->kind == JV_ARR) {
        if (a->len != b->len) return 0;
        for (uint32_t i = 0; i < a->len; i++)
            if (!jv_py_eq(a->u.a[i], b->u.a[i])) return 0;
        return 1;
    }
    if (a->kind == JV_OBJ) {
        if (a->len != b->len) return 0;
        for (uint32_t i = 0; i < a->len; i++) {
            jv *other = jv_getn(b, a->u.o[i].k, a->u.o[i].klen);
            if (!other || !jv_py_eq(a->u.o[i].v, other)) return 0;
        }
        return 1;
    }
    return 0;
}

int jv_truthy(const jv *v)
{
    if (!v) return 0;
    switch (v->kind) {
    case JV_NULL: case JV_FALSE: return 0;
    case JV_TRUE: return 1;
    case JV_INT: return v->u.i != 0;
    case JV_FLOAT: return v->u.f != 0;
    default: return v->len != 0;
    }
}

int jv_same_list(const jv *a, const jv *b)
{
    if (!jv_is_arr(a) || !jv_is_arr(b) || a->len != b->len) return 0;
    for (uint32_t i = 0; i < a->len; i++)
        if (!jv_py_eq(a->u.a[i], b->u.a[i])) return 0;
    return 1;
}

long jv_index_of(const jv *list, const jv *x)
{
    if (!jv_is_arr(list)) return -1;
    for (uint32_t i = 0; i < list->len; i++)
        if (jv_py_eq(list->u.a[i], x)) return (long)i;
    return -1;
}

long jv_index_of_str(const jv *list, const char *s)
{
    if (!jv_is_arr(list) || !s) return -1;
    for (uint32_t i = 0; i < list->len; i++)
        if (jv_str_is(list->u.a[i], s)) return (long)i;
    return -1;
}

int jv_contains_str(const jv *list, const char *s) { return jv_index_of_str(list, s) >= 0; }

int jv_same_set(const jv *a, const jv *b)
{
    if (!jv_is_arr(a) || !jv_is_arr(b)) return 0;
    for (uint32_t i = 0; i < a->len; i++)
        if (jv_index_of(b, a->u.a[i]) < 0) return 0;
    for (uint32_t i = 0; i < b->len; i++)
        if (jv_index_of(a, b->u.a[i]) < 0) return 0;
    return 1;
}

int jv_distinct(const jv *list)
{
    if (!jv_is_arr(list)) return 0;
    for (uint32_t i = 0; i < list->len; i++)
        for (uint32_t j = i + 1; j < list->len; j++)
            if (jv_py_eq(list->u.a[i], list->u.a[j])) return 0;
    return 1;
}

const char *jv_pystr(hv_arena *a, const jv *v)
{
    char buf[32];
    if (jv_isnone(v)) return "None";
    if (v->kind == JV_TRUE) return "True";
    if (v->kind == JV_FALSE) return "False";
    if (v->kind == JV_INT) return hv_sprintf(a, "%lld", (long long)v->u.i);
    if (v->kind == JV_FLOAT) {
        if (hv_repr_float(v->u.f, buf) < 0) return isnan(v->u.f) ? "nan" : (v->u.f > 0 ? "inf" : "-inf");
        return hv_strdup(a, buf);
    }
    if (v->kind == JV_STR) return v->u.s;
    return "<container>";
}

int jv_pyint(const jv *v, int64_t *out)
{
    if (!v) return 0;
    if (v->kind == JV_INT) { *out = v->u.i; return 1; }
    if (v->kind == JV_FLOAT) {
        if (!isfinite(v->u.f) || fabs(v->u.f) > 9.2e18) return 0;
        *out = (int64_t)v->u.f; /* truncation toward zero, like int(x) */
        return 1;
    }
    if (v->kind != JV_STR) return 0;
    const char *s = v->u.s, *e = s + v->len;
    while (s < e && (*s == ' ' || *s == '\t' || *s == '\n' || *s == '\r' || *s == '\f' || *s == '\v')) s++;
    while (e > s && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\n' || e[-1] == '\r' || e[-1] == '\f' || e[-1] == '\v')) e--;
    int neg = 0;
    if (s < e && (*s == '+' || *s == '-')) { neg = *s == '-'; s++; }
    if (s >= e || !(*s >= '0' && *s <= '9')) return 0;
    int64_t x = 0;
    int digits = 0;
    char prev = 0;
    for (; s < e; s++) {
        if (*s == '_') {
            if (prev == '_' || s + 1 == e) return 0;
        } else if (*s >= '0' && *s <= '9') {
            if (++digits > 15) return 0;
            x = x * 10 + (*s - '0');
        } else return 0;
        prev = *s;
    }
    *out = neg ? -x : x;
    return 1;
}

jv *jv_strs(hv_arena *a, const char *const *items)
{
    jv *out = jv_arr(a);
    for (; items && *items; items++) jv_push(a, out, jv_str(a, *items));
    return out;
}
