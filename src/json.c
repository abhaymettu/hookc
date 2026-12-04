#include "json.h"

#include <stddef.h>
#include <stdlib.h>
#include <string.h>

/* A tree lives in one arena: the root is the first allocation of the first chunk, and json_free frees the chunks. */
typedef struct chunk {
    struct chunk *next;
    size_t used, cap;
    union {
        long double ld;
        void *vp;
        long long ll;
    } data[];
} chunk;

typedef struct {
    const unsigned char *p, *end;
    int depth;
    chunk *head; /* first chunk (holds the root) */
    chunk *cur;  /* chunk being filled */
} parser;

#define ALIGN sizeof(((chunk *)0)->data[0])

static void *arena_alloc(parser *ps, size_t n, int zero) {
    n = (n + ALIGN - 1) / ALIGN * ALIGN;
    chunk *c = ps->cur;
    if (!c || c->cap - c->used < n) {
        size_t cap = c ? c->cap * 2 : 16384;
        if (cap > (1u << 20)) cap = 1u << 20;
        if (cap < n) cap = n;
        chunk *nc = malloc(offsetof(chunk, data) + cap);
        if (!nc) return NULL;
        nc->next = NULL, nc->used = 0, nc->cap = cap;
        if (c) c->next = nc;
        else ps->head = nc;
        ps->cur = c = nc;
    }
    void *p = (char *)c->data + c->used;
    c->used += n;
    if (zero) memset(p, 0, n);
    return p;
}

static void skip_ws(parser *ps) {
    while (ps->p < ps->end && (*ps->p == ' ' || *ps->p == '\t' || *ps->p == '\n' || *ps->p == '\r')) ps->p++;
}

/* Whole-buffer UTF-8 check: no overlongs, no encoded surrogates, nothing past U+10FFFF. */
static int valid_utf8(const unsigned char *s, size_t n) {
    size_t i = 0;
    while (i < n) {
        unsigned char c = s[i];
        if (c < 0x80) {
            unsigned long long w;
            while (i + 8 <= n && (memcpy(&w, s + i, 8), !(w & 0x8080808080808080ULL))) i += 8;
            if (i < n && s[i] < 0x80) i++;
            continue;
        }
        size_t need;
        unsigned long cp;
        if (c >= 0xC2 && c <= 0xDF) need = 1, cp = c & 0x1F;
        else if (c >= 0xE0 && c <= 0xEF) need = 2, cp = c & 0x0F;
        else if (c >= 0xF0 && c <= 0xF4) need = 3, cp = c & 0x07;
        else return 0;
        if (n - i <= need) return 0;
        for (size_t k = 1; k <= need; k++) {
            if ((s[i + k] & 0xC0) != 0x80) return 0;
            cp = (cp << 6) | (s[i + k] & 0x3F);
        }
        if ((need == 2 && cp < 0x800) || (need == 3 && cp < 0x10000) || cp > 0x10FFFF ||
            (cp >= 0xD800 && cp <= 0xDFFF))
            return 0;
        i += need + 1;
    }
    return 1;
}

static int hex4(const unsigned char *p, const unsigned char *end, unsigned long *out) {
    if (end - p < 4) return 0;
    unsigned long v = 0;
    for (int i = 0; i < 4; i++) {
        unsigned char c = p[i];
        v <<= 4;
        if (c >= '0' && c <= '9') v |= (unsigned long)(c - '0');
        else if (c >= 'a' && c <= 'f') v |= (unsigned long)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= (unsigned long)(c - 'A' + 10);
        else return 0;
    }
    *out = v;
    return 1;
}

static size_t put_utf8(char *o, unsigned long cp) {
    if (cp < 0x80) {
        o[0] = (char)cp;
        return 1;
    }
    if (cp < 0x800) {
        o[0] = (char)(0xC0 | (cp >> 6));
        o[1] = (char)(0x80 | (cp & 0x3F));
        return 2;
    }
    if (cp < 0x10000) {
        o[0] = (char)(0xE0 | (cp >> 12));
        o[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
        o[2] = (char)(0x80 | (cp & 0x3F));
        return 3;
    }
    o[0] = (char)(0xF0 | (cp >> 18));
    o[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    o[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
    o[3] = (char)(0x80 | (cp & 0x3F));
    return 4;
}

/* At the opening quote. Decoded output never exceeds the raw span, so one allocation of span + 1 is enough. */
static int parse_string(parser *ps, char **out, size_t *outlen) {
    const unsigned char *q = ++ps->p;
    while (q < ps->end && *q != '"') q += (*q == '\\' && q + 1 < ps->end) ? 2 : 1;
    if (q >= ps->end) return -1;
    char *o = arena_alloc(ps, (size_t)(q - ps->p) + 1, 0);
    if (!o) return -1;
    size_t n = 0;
    const unsigned char *p = ps->p;
    while (p < q) {
        unsigned char c = *p;
        if (c < 0x20) goto fail;
        if (c != '\\') {
            o[n++] = (char)c;
            p++;
            continue;
        }
        p++;
        switch (*p++) {
            case '"': o[n++] = '"'; break;
            case '\\': o[n++] = '\\'; break;
            case '/': o[n++] = '/'; break;
            case 'b': o[n++] = '\b'; break;
            case 'f': o[n++] = '\f'; break;
            case 'n': o[n++] = '\n'; break;
            case 'r': o[n++] = '\r'; break;
            case 't': o[n++] = '\t'; break;
            case 'u': {
                unsigned long cp, lo;
                if (!hex4(p, q, &cp)) goto fail;
                p += 4;
                if (cp >= 0xDC00 && cp <= 0xDFFF) goto fail;
                if (cp >= 0xD800 && cp <= 0xDBFF) {
                    if (q - p < 6 || p[0] != '\\' || p[1] != 'u' || !hex4(p + 2, q, &lo) || lo < 0xDC00 || lo > 0xDFFF)
                        goto fail;
                    p += 6;
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                }
                n += put_utf8(o + n, cp);
                break;
            }
            default: goto fail;
        }
    }
    o[n] = '\0';
    ps->p = q + 1;
    *out = o;
    *outlen = n;
    return 0;
fail:
    return -1;
}

static int is_digit(unsigned char c) { return c >= '0' && c <= '9'; }

static int parse_number(parser *ps, jnode *n) {
    const unsigned char *s = ps->p, *p = s;
    if (p < ps->end && *p == '-') p++;
    if (p >= ps->end) return -1;
    if (*p == '0') p++;
    else if (*p >= '1' && *p <= '9') while (p < ps->end && is_digit(*p)) p++;
    else return -1;
    if (p < ps->end && *p == '.') {
        p++;
        if (p >= ps->end || !is_digit(*p)) return -1;
        while (p < ps->end && is_digit(*p)) p++;
    }
    if (p < ps->end && (*p == 'e' || *p == 'E')) {
        p++;
        if (p < ps->end && (*p == '+' || *p == '-')) p++;
        if (p >= ps->end || !is_digit(*p)) return -1;
        while (p < ps->end && is_digit(*p)) p++;
    }
    size_t len = (size_t)(p - s);
    n->str = arena_alloc(ps, len + 1, 0);
    if (!n->str) return -1;
    memcpy(n->str, s, len);
    n->str[len] = '\0';
    n->len = len;
    n->type = J_NUM;
    ps->p = p;
    return 0;
}

static int literal(parser *ps, const char *word) {
    size_t len = strlen(word);
    if ((size_t)(ps->end - ps->p) < len || memcmp(ps->p, word, len) != 0) return 0;
    ps->p += len;
    return 1;
}

static int parse_value(parser *ps, jnode *n);

static int parse_container(parser *ps, jnode *n, int is_obj) {
    if (++ps->depth > JSON_MAX_DEPTH) return -1;
    n->type = is_obj ? J_OBJ : J_ARR;
    ps->p++;
    skip_ws(ps);
    unsigned char close = is_obj ? '}' : ']';
    if (ps->p < ps->end && *ps->p == close) {
        ps->p++;
        ps->depth--;
        return 0;
    }
    jnode **tail = &n->child;
    for (;;) {
        jnode *kid = arena_alloc(ps, sizeof(*kid), 1);
        if (!kid) return -1;
        *tail = kid;
        tail = &kid->next;
        if (is_obj) {
            skip_ws(ps);
            if (ps->p >= ps->end || *ps->p != '"') return -1;
            if (parse_string(ps, &kid->key, &kid->keylen) != 0) return -1;
            skip_ws(ps);
            if (ps->p >= ps->end || *ps->p != ':') return -1;
            ps->p++;
        }
        if (parse_value(ps, kid) != 0) return -1;
        skip_ws(ps);
        if (ps->p >= ps->end) return -1;
        if (*ps->p == ',') {
            ps->p++;
            continue;
        }
        if (*ps->p != close) return -1;
        ps->p++;
        ps->depth--;
        return 0;
    }
}

static int parse_value(parser *ps, jnode *n) {
    skip_ws(ps);
    if (ps->p >= ps->end) return -1;
    switch (*ps->p) {
        case '{': return parse_container(ps, n, 1);
        case '[': return parse_container(ps, n, 0);
        case '"':
            n->type = J_STR;
            return parse_string(ps, &n->str, &n->len);
        case 't': n->type = J_TRUE; return literal(ps, "true") ? 0 : -1;
        case 'f': n->type = J_FALSE; return literal(ps, "false") ? 0 : -1;
        case 'n': n->type = J_NULL; return literal(ps, "null") ? 0 : -1;
        default: return parse_number(ps, n);
    }
}

int json_parse(const char *buf, size_t len, jnode **out) {
    *out = NULL;
    const unsigned char *b = (const unsigned char *)buf;
    if (!valid_utf8(b, len)) return -1;
    if (len >= 3 && b[0] == 0xEF && b[1] == 0xBB && b[2] == 0xBF) return -1;
    parser ps = {b, b + len, 0, NULL, NULL};
    jnode *root = arena_alloc(&ps, sizeof(*root), 1);
    if (!root) return -1;
    if (parse_value(&ps, root) != 0) {
        json_free(root);
        return -1;
    }
    skip_ws(&ps);
    if (ps.p != ps.end) {
        json_free(root);
        return -1;
    }
    *out = root;
    return 0;
}

void json_free(jnode *root) {
    if (!root) return;
    chunk *c = (chunk *)(void *)((char *)root - offsetof(chunk, data));
    while (c) {
        chunk *next = c->next;
        free(c);
        c = next;
    }
}

int json_member(const jnode *obj, const char *key, const jnode **out) {
    if (!obj || obj->type != J_OBJ) return 0;
    size_t klen = strlen(key);
    int found = 0;
    for (const jnode *k = obj->child; k; k = k->next) {
        if (k->keylen == klen && memcmp(k->key, key, klen) == 0) {
            if (found) return -1;
            found = 1;
            *out = k;
        }
    }
    return found;
}

static int key_cmp(const void *a, const void *b) {
    const jnode *x = *(const jnode *const *)a, *y = *(const jnode *const *)b;
    if (x->keylen != y->keylen) return x->keylen < y->keylen ? -1 : 1;
    return memcmp(x->key, y->key, x->keylen);
}

int json_has_dup_keys(const jnode *obj) {
    if (!obj || obj->type != J_OBJ) return 0;
    size_t n = 0;
    for (const jnode *k = obj->child; k; k = k->next) n++;
    if (n < 2) return 0;
    const jnode **v = malloc(n * sizeof(*v));
    if (!v) return -1;
    size_t i = 0;
    for (const jnode *k = obj->child; k; k = k->next) v[i++] = k;
    qsort(v, n, sizeof(*v), key_cmp);
    int dup = 0;
    for (i = 1; i < n && !dup; i++) dup = key_cmp(&v[i - 1], &v[i]) == 0;
    free(v);
    return dup;
}

int utf8_valid(const char *s, size_t n) { return valid_utf8((const unsigned char *)s, n); }

void jb_put(jbuf *b, const void *s, size_t n) {
    if (b->oom || n == 0) return;
    if (n > b->cap - b->n) {
        size_t cap = b->cap ? b->cap : 4096;
        while (n > cap - b->n) {
            if (cap > (size_t)-1 / 2) {
                b->oom = 1;
                return;
            }
            cap *= 2;
        }
        char *p = realloc(b->p, cap);
        if (!p) {
            b->oom = 1;
            return;
        }
        b->p = p;
        b->cap = cap;
    }
    memcpy(b->p + b->n, s, n);
    b->n += n;
}

void jb_putc(jbuf *b, char c) { jb_put(b, &c, 1); }

void jb_free(jbuf *b) {
    free(b->p);
    b->p = NULL;
    b->n = b->cap = 0;
    b->oom = 0;
}

void json_emit_string(jbuf *b, const char *s, size_t n) {
    static const char hex[] = "0123456789abcdef";
    jb_putc(b, '"');
    size_t run = 0; /* bytes copied as they are, flushed in one put */
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c >= 0x20 && c != '"' && c != '\\') {
            run++;
            continue;
        }
        jb_put(b, s + i - run, run);
        run = 0;
        char esc[6] = {'\\', 0, 0, 0, 0, 0};
        size_t k = 2;
        switch (c) {
            case '"': esc[1] = '"'; break;
            case '\\': esc[1] = '\\'; break;
            case '\b': esc[1] = 'b'; break;
            case '\f': esc[1] = 'f'; break;
            case '\n': esc[1] = 'n'; break;
            case '\r': esc[1] = 'r'; break;
            case '\t': esc[1] = 't'; break;
            default:
                esc[1] = 'u', esc[2] = '0', esc[3] = '0', esc[4] = hex[c >> 4], esc[5] = hex[c & 15];
                k = 6;
        }
        jb_put(b, esc, k);
    }
    jb_put(b, s + n - run, run);
    jb_putc(b, '"');
}

void json_emit(jbuf *b, const jnode *n, const char *skip) {
    switch (n->type) {
        case J_NULL: jb_put(b, "null", 4); return;
        case J_FALSE: jb_put(b, "false", 5); return;
        case J_TRUE: jb_put(b, "true", 4); return;
        case J_NUM: jb_put(b, n->str, n->len); return;
        case J_STR: json_emit_string(b, n->str, n->len); return;
        case J_ARR:
        case J_OBJ: {
            int obj = n->type == J_OBJ, first = 1;
            jb_putc(b, obj ? '{' : '[');
            for (const jnode *k = n->child; k; k = k->next) {
                if (obj && skip && k->keylen == strlen(skip) && memcmp(k->key, skip, k->keylen) == 0) continue;
                if (!first) jb_putc(b, ',');
                first = 0;
                if (obj) {
                    json_emit_string(b, k->key, k->keylen);
                    jb_putc(b, ':');
                }
                json_emit(b, k, skip);
            }
            jb_putc(b, obj ? '}' : ']');
        }
    }
}
