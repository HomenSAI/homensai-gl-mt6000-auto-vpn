/* HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
 * hv_canon.h: canonical JSON and SHA-256, byte-identical to Python (port of canon.lua).
 *   encode  = json.dumps(v, sort_keys=True, separators=(',',':'), ensure_ascii=True, allow_nan=False)
 *   decode  = agent.read_json rules: strict UTF-8, no BOM, no duplicate keys, no NaN/Infinity,
 *             nesting depth <= 64, ints beyond 2^53 refused; lone \uD800 escapes kept as WTF-8
 *   digest  = native_switch.digest(v) = sha256(encode(v)) as lowercase hex
 */
#ifndef HV_CANON_H
#define HV_CANON_H

#include <stddef.h>
#include <stdint.h>
#include "hv_json.h"
#include "hv_err.h"

/* repr(float): the shortest round-trip digits in Python's layout; returns length, -1 when not finite */
int hv_repr_float(double x, char out[32]);

/* encode appends to sb; -1 with e->code "CANON-ENCODE" (detail says why) */
int hv_canon_encode(hv_sb *sb, const jv *v, hv_err *e);
/* encode into an arena string (NUL-terminated); NULL on failure */
char *hv_canon_encode_a(hv_arena *a, const jv *v, size_t *len, hv_err *e);

/* decode; NULL on failure, e->code "CANON-DECODE", e->detail "canon: <what> at byte <n>" */
jv *hv_canon_decode(hv_arena *a, const char *text, size_t n, hv_err *e);
/* decode a top-level object keeping only `keys` (NULL-terminated); others skipped structurally */
jv *hv_canon_decode_keys(hv_arena *a, const char *text, size_t n, const char *const *keys, hv_err *e);

int hv_valid_utf8(const char *s, size_t n);
/* append the JSON string literal (ensure_ascii) of s; -1 when s is not UTF-8/WTF-8 */
int hv_canon_quote(hv_sb *sb, const char *s, size_t n);
/* code point order of Python sort_keys = byte order of UTF-8/WTF-8 */
int hv_key_cmp(const char *a, size_t an, const char *b, size_t bn);

/* SHA-256 */
typedef struct hv_sha256_ctx { uint32_t h[8]; uint64_t bits; uint8_t buf[64]; size_t n; } hv_sha256_ctx;
void hv_sha256_init(hv_sha256_ctx *c);
void hv_sha256_update(hv_sha256_ctx *c, const void *data, size_t n);
void hv_sha256_final(hv_sha256_ctx *c, uint8_t out[32]);
void hv_sha256_hex(const void *data, size_t n, char out[65]);
/* native_switch.digest */
int hv_digest(const jv *v, char out[65], hv_err *e);

/* canon.safe_directory: absolute, [A-Za-z0-9_./-], no '..' */
int hv_safe_directory(const char *path);
/* path of a file inside a safe directory with a [A-Za-z0-9_.-]+ name */
int hv_safe_file_path(const char *path);

#endif
