/* Strict RFC 8259 JSON parser into a small tree. Rejects what it cannot read with certainty: invalid UTF-8, a byte
 * order mark, lone UTF-16 surrogates, nesting past JSON_MAX_DEPTH, and trailing bytes. */
#ifndef HOOKC_JSON_H
#define HOOKC_JSON_H

#include <stddef.h>

#define JSON_MAX_DEPTH 64

typedef enum { J_NULL, J_FALSE, J_TRUE, J_NUM, J_STR, J_ARR, J_OBJ } jtype;

typedef struct jnode {
    jtype type;
    char *str;           /* J_STR: decoded UTF-8, NUL-terminated (may hold a NUL); J_NUM: the literal text */
    size_t len;          /* bytes in str, without the terminator */
    char *key;           /* member key when the parent is an object, decoded, NUL-terminated */
    size_t keylen;
    struct jnode *child; /* J_ARR, J_OBJ: first element or member */
    struct jnode *next;  /* next sibling */
} jnode;

/* 0 and *out set on success; -1 on any error (*out NULL). */
int json_parse(const char *buf, size_t len, jnode **out);
void json_free(jnode *root); /* the root json_parse returned; frees the whole tree */

/* Member `key` of object `obj`: 1 found (*out set), 0 missing or obj not an object, -1 the key appears more than once. */
int json_member(const jnode *obj, const char *key, const jnode **out);

/* 1 when object `obj` holds some key more than once, 0 when not (or obj is not an object), -1 when the check could
 * not run. */
int json_has_dup_keys(const jnode *obj);

/* 1 when s[0..n) is valid UTF-8 (no overlongs, no encoded surrogates, nothing past U+10FFFF). */
int utf8_valid(const char *s, size_t n);

/* A growable byte buffer; oom stays set after any failed allocation, and later writes are dropped. */
typedef struct {
    char *p;
    size_t n, cap;
    int oom;
} jbuf;

void jb_put(jbuf *b, const void *s, size_t n);
void jb_putc(jbuf *b, char c);
void jb_free(jbuf *b);

/* Compact JSON: members in their original order, numbers as written, strings escaped one way (\" \\ \b \f \n \r
 * \t, \u00XX for other control bytes, all else raw). Members named skip (when not NULL) are left out at any depth. */
void json_emit(jbuf *b, const jnode *n, const char *skip);
void json_emit_string(jbuf *b, const char *s, size_t n);

#endif
