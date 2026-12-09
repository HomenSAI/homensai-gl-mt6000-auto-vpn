/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv_json.h: JSON values of hv-core (the canon.lua value model) and Python value semantics (py.lua).
 *
 *   null, false, true, int (|n| <= 2^53, Python int), float (Python float, always written as repr),
 *   str (bytes + length, UTF-8 / WTF-8, may contain NUL), arr, obj (insertion order; the encoder sorts).
 * All nodes live in an arena (hv_arena): a pass builds, mutates and drops them with one reset.
 * Lua idioms map 1:1:  t[k] -> jv_get, getd(t,k,d) -> jv_getd, isnone -> jv_isnone, num -> jv_num,
 *   canon.object({...}) -> jv_obj + jv_set, #list -> jv_len, list[i] -> jv_at (0-based here).
 */
#ifndef HV_JSON_H
#define HV_JSON_H

#include <stddef.h>
#include <stdint.h>

/* ---------------------------------------------------------------------------------------------- arena */
typedef struct hv_chunk hv_chunk;
typedef struct hv_arena {
    hv_chunk *head;
    size_t total;    /* bytes reserved from malloc */
    size_t limit;    /* hard cap; exceeding it is hv_fatal("ARENA-LIMIT") */
    const char *name;
} hv_arena;

void hv_arena_init(hv_arena *a, const char *name, size_t limit);
void *hv_alloc(hv_arena *a, size_t n);           /* zeroed, 8-aligned */
char *hv_strndup(hv_arena *a, const char *s, size_t n);
char *hv_strdup(hv_arena *a, const char *s);
char *hv_sprintf(hv_arena *a, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
void hv_arena_reset(hv_arena *a);
void hv_arena_free(hv_arena *a);
size_t hv_arena_used(const hv_arena *a);

/* ------------------------------------------------------------------------------------- string builder */
typedef struct hv_sb {
    char *buf;
    size_t len, cap, limit;
    int overflow;    /* set when limit was hit; the content is then incomplete */
} hv_sb;

void hv_sb_init(hv_sb *sb, size_t limit);    /* limit 0 = 32 MB */
void hv_sb_reset(hv_sb *sb);
void hv_sb_free(hv_sb *sb);
int hv_sb_put(hv_sb *sb, const void *data, size_t n);
int hv_sb_putc(hv_sb *sb, char c);
int hv_sb_puts(hv_sb *sb, const char *s);
int hv_sb_printf(hv_sb *sb, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
const char *hv_sb_cstr(hv_sb *sb);           /* NUL-terminated view */

/* ----------------------------------------------------------------------------------------------- values */
typedef enum { JV_NULL = 0, JV_FALSE, JV_TRUE, JV_INT, JV_FLOAT, JV_STR, JV_ARR, JV_OBJ } jv_kind;

typedef struct jv jv;
typedef struct jv_pair { char *k; uint32_t klen; jv *v; } jv_pair;
struct jv {
    uint8_t kind;
    uint32_t len, cap;               /* str: bytes; arr: items; obj: pairs */
    union { int64_t i; double f; char *s; jv **a; jv_pair *o; } u;
};

#define JV_TWO53 9007199254740992LL

jv *jv_null(void);                   /* shared immutable singletons */
jv *jv_bool(int b);
jv *jv_int(hv_arena *a, int64_t i);
jv *jv_float(hv_arena *a, double f); /* canon.float */
jv *jv_str(hv_arena *a, const char *s);
jv *jv_strn(hv_arena *a, const char *s, size_t n);
jv *jv_arr(hv_arena *a);
jv *jv_obj(hv_arena *a);

void jv_push(hv_arena *a, jv *arr, jv *v);
void jv_insert(hv_arena *a, jv *arr, size_t index, jv *v);
void jv_remove_at(jv *arr, size_t index);
jv *jv_at(const jv *arr, size_t i);                  /* NULL when out of range / not an array */
size_t jv_len(const jv *v);                          /* items of arr, pairs of obj, bytes of str */

jv *jv_get(const jv *obj, const char *key);          /* NULL when missing (Lua nil); JSON null is jv_null() */
jv *jv_getn(const jv *obj, const char *key, size_t klen);
int jv_has(const jv *obj, const char *key);          /* `key in obj` (JSON null counts) */
void jv_set(hv_arena *a, jv *obj, const char *key, jv *v);   /* v==NULL deletes (Lua t[k]=nil) */
void jv_setn(hv_arena *a, jv *obj, const char *key, size_t klen, jv *v);
void jv_del(jv *obj, const char *key);
/* append without the duplicate search (the decoder checks duplicates itself) */
void jv_append_pair(hv_arena *a, jv *obj, const char *key, size_t klen, jv *v);
#define jv_set_s(a, o, k, s)  jv_set((a), (o), (k), jv_str((a), (s)))
#define jv_set_f(a, o, k, x)  jv_set((a), (o), (k), jv_float((a), (x)))
#define jv_set_i(a, o, k, x)  jv_set((a), (o), (k), jv_int((a), (x)))
#define jv_set_b(a, o, k, x)  jv_set((a), (o), (k), jv_bool(x))

/* kinds */
static inline int jv_isnone(const jv *v) { return v == NULL || v->kind == JV_NULL; }
static inline int jv_is_null(const jv *v) { return v != NULL && v->kind == JV_NULL; }
static inline int jv_is_str(const jv *v) { return v != NULL && v->kind == JV_STR; }
static inline int jv_is_arr(const jv *v) { return v != NULL && v->kind == JV_ARR; }
static inline int jv_is_obj(const jv *v) { return v != NULL && v->kind == JV_OBJ; }
static inline int jv_is_int(const jv *v) { return v != NULL && v->kind == JV_INT; }
static inline int jv_is_float(const jv *v) { return v != NULL && v->kind == JV_FLOAT; }
static inline int jv_is_bool(const jv *v) { return v != NULL && (v->kind == JV_TRUE || v->kind == JV_FALSE); }
static inline int jv_is_true(const jv *v) { return v != NULL && v->kind == JV_TRUE; }   /* v == true */
static inline int jv_is_false(const jv *v) { return v != NULL && v->kind == JV_FALSE; } /* v == false */
static inline int jv_is_empty_obj(const jv *v) { return jv_is_obj(v) && v->len == 0; }  /* next(t)==nil */

/* numbers: canon.number (int or float, never bool); finite as py.finite */
int jv_num(const jv *v, double *out);
double jv_numd(const jv *v, double dflt);            /* num(v) or dflt */
int jv_finite(const jv *v);
/* strings */
const char *jv_cstr(const jv *v);                    /* NULL when not a string */
int jv_str_is(const jv *v, const char *lit);         /* v == 'lit' */
int jv_str_eq(const jv *a, const jv *b);             /* both strings, same bytes */
int jv_hex(const jv *v, size_t n);                   /* ctl.hex(v,n): [a-f0-9]{n} */
/* containers */
jv *jv_getd(const jv *obj, const char *key, jv *dflt);   /* transaction.getd */
jv *jv_copy(hv_arena *a, const jv *v);               /* deep copy (py.copy) */
jv *jv_shallow(hv_arena *a, const jv *v);            /* dict(a) / list(a) */
jv *jv_merge(hv_arena *a, const jv *x, const jv *y); /* dict(x, **y); either may be NULL */
void jv_update(hv_arena *a, jv *dst, const jv *src); /* dst.update(src) */

/* Python semantics (py.lua) */
int jv_py_eq(const jv *a, const jv *b);              /* a == b (None == missing) */
int jv_truthy(const jv *v);                          /* bool(v) */
int jv_same_list(const jv *a, const jv *b);          /* transaction.same_list */
long jv_index_of(const jv *list, const jv *x);       /* 0-based, -1 when absent */
long jv_index_of_str(const jv *list, const char *s);
int jv_contains_str(const jv *list, const char *s);
int jv_same_set(const jv *a, const jv *b);           /* set(a) == set(b) for string lists */
int jv_distinct(const jv *list);                     /* strings without repeats */
const char *jv_pystr(hv_arena *a, const jv *v);      /* py.str */
int jv_pyint(const jv *v, int64_t *out);             /* py.int (int, float truncation, decimal string) */

/* a NULL-terminated list of C strings as a JSON array */
jv *jv_strs(hv_arena *a, const char *const *items);

#endif
