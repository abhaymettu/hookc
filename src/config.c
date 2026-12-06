#include "config.h"

#include "runtime.h"

#include <regex.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define MAX_CONFIG (1024 * 1024)

typedef struct {
    const char *p, *end;
    int line;
    char *err;
    size_t errcap;
} reader;

__attribute__((format(printf, 2, 3))) static int fail(reader *r, const char *fmt, ...);

static int fail(reader *r, const char *fmt, ...) {
    va_list ap;
    int n = snprintf(r->err, r->errcap, "line %d: ", r->line);
    va_start(ap, fmt);
    if (n >= 0 && (size_t)n < r->errcap) vsnprintf(r->err + n, r->errcap - (size_t)n, fmt, ap);
    va_end(ap);
    return -1;
}

static void skip_blank(reader *r) {
    while (r->p < r->end && (*r->p == ' ' || *r->p == '\t')) r->p++;
}

static void skip_comment(reader *r) {
    if (r->p < r->end && *r->p == '#')
        while (r->p < r->end && *r->p != '\n') r->p++;
}

/* Spaces, a comment, then a newline or the end. */
static int end_of_line(reader *r) {
    skip_blank(r);
    skip_comment(r);
    if (r->p < r->end && *r->p == '\r') r->p++;
    if (r->p >= r->end) return 0;
    if (*r->p != '\n') return fail(r, "unexpected text after value");
    r->p++;
    r->line++;
    return 0;
}

static int bare_char(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-';
}

static size_t put_utf8(char *o, unsigned long cp) {
    if (cp < 0x80) return o[0] = (char)cp, 1;
    if (cp < 0x800) return o[0] = (char)(0xC0 | (cp >> 6)), o[1] = (char)(0x80 | (cp & 0x3F)), 2;
    if (cp < 0x10000)
        return o[0] = (char)(0xE0 | (cp >> 12)), o[1] = (char)(0x80 | ((cp >> 6) & 0x3F)),
               o[2] = (char)(0x80 | (cp & 0x3F)), 3;
    o[0] = (char)(0xF0 | (cp >> 18));
    o[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    o[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
    o[3] = (char)(0x80 | (cp & 0x3F));
    return 4;
}

/* A basic "..." or literal '...' single-line string. Multi-line strings are outside the subset. */
static int read_string(reader *r, char **out) {
    char q = *r->p;
    if (r->end - r->p >= 3 && r->p[1] == q && r->p[2] == q) return fail(r, "multi-line strings are not supported");
    const char *s = ++r->p;
    const char *e = s;
    while (e < r->end && *e != q && *e != '\n') e += (q == '"' && *e == '\\' && e + 1 < r->end) ? 2 : 1;
    if (e >= r->end || *e != q) return fail(r, "unterminated string");
    char *o = malloc((size_t)(e - s) + 1);
    if (!o) return fail(r, "out of memory");
    size_t n = 0;
    for (const char *p = s; p < e;) {
        unsigned char c = (unsigned char)*p;
        if ((c < 0x20 && c != '\t') || c == 0x7F) {
            free(o);
            return fail(r, "control character in string");
        }
        if (q == '\'' || c != '\\') {
            o[n++] = *p++;
            continue;
        }
        p++;
        char esc = *p++;
        switch (esc) {
            case 'b': o[n++] = '\b'; break;
            case 't': o[n++] = '\t'; break;
            case 'n': o[n++] = '\n'; break;
            case 'f': o[n++] = '\f'; break;
            case 'r': o[n++] = '\r'; break;
            case '"': o[n++] = '"'; break;
            case '\\': o[n++] = '\\'; break;
            case 'u':
            case 'U': {
                int digits = esc == 'u' ? 4 : 8;
                unsigned long cp = 0;
                if (e - p < digits) goto bad_escape;
                for (int i = 0; i < digits; i++) {
                    char h = p[i];
                    cp <<= 4;
                    if (h >= '0' && h <= '9') cp |= (unsigned long)(h - '0');
                    else if (h >= 'a' && h <= 'f') cp |= (unsigned long)(h - 'a' + 10);
                    else if (h >= 'A' && h <= 'F') cp |= (unsigned long)(h - 'A' + 10);
                    else goto bad_escape;
                }
                if (cp == 0 || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) goto bad_escape;
                p += digits;
                n += put_utf8(o + n, cp);
                break;
            }
            default: goto bad_escape;
        }
    }
    o[n] = '\0';
    r->p = e + 1;
    *out = o;
    return 0;
bad_escape:
    free(o);
    return fail(r, "invalid escape in string");
}

static void list_free(strlist *l) {
    for (size_t i = 0; i < l->n; i++) free(l->v[i]);
    free(l->v);
    l->v = NULL;
    l->n = 0;
}

static int list_push(reader *r, strlist *l, char *s) {
    char **nv = realloc(l->v, (l->n + 1) * sizeof(*nv));
    if (!nv) {
        free(s);
        return fail(r, "out of memory");
    }
    l->v = nv;
    l->v[l->n++] = s;
    return 0;
}

/* Blanks, newlines and comments inside an array. */
static void skip_array_space(reader *r) {
    for (;;) {
        skip_blank(r);
        skip_comment(r);
        if (r->p < r->end && (*r->p == '\n' || *r->p == '\r')) {
            if (*r->p == '\n') r->line++;
            r->p++;
            continue;
        }
        return;
    }
}

static int read_array(reader *r, strlist *l) {
    r->p++;
    for (;;) {
        skip_array_space(r);
        if (r->p >= r->end) return fail(r, "unterminated array");
        if (*r->p == ']') {
            r->p++;
            return 0;
        }
        if (*r->p != '"' && *r->p != '\'') return fail(r, "arrays hold strings only");
        char *s;
        if (read_string(r, &s) != 0 || list_push(r, l, s) != 0) return -1;
        skip_array_space(r);
        if (r->p < r->end && *r->p == ',') {
            r->p++;
            continue;
        }
        if (r->p < r->end && *r->p == ']') {
            r->p++;
            return 0;
        }
        return fail(r, "expected , or ] in array");
    }
}

static entry *new_entry(reader *r, entry **head, char *name) {
    for (entry *e = *head; e; e = e->next) {
        if (strcmp(e->name, name) == 0) {
            fail(r, "duplicate table [%s]", name);
            free(name);
            return NULL;
        }
    }
    entry *e = calloc(1, sizeof(*e));
    if (!e) {
        free(name);
        fail(r, "out of memory");
        return NULL;
    }
    e->name = name;
    entry **tail = head;
    while (*tail) tail = &(*tail)->next;
    *tail = e;
    return e;
}

static int read_key(reader *r, char **out) {
    if (*r->p == '"' || *r->p == '\'') return read_string(r, out);
    const char *s = r->p;
    while (r->p < r->end && bare_char(*r->p)) r->p++;
    if (r->p == s) return fail(r, "expected a key");
    size_t n = (size_t)(r->p - s);
    *out = malloc(n + 1);
    if (!*out) return fail(r, "out of memory");
    memcpy(*out, s, n);
    (*out)[n] = '\0';
    return 0;
}

enum { K_EVENT = 1, K_FIELD = 2, K_TOOLS = 4, K_CONTAINS = 8, K_REGEX = 16, K_RUNTIME = 32, K_SKIP = 64 };

static int set_key(reader *r, entry *e, const char *key) {
    static const struct {
        const char *name;
        unsigned bit;
    } keys[] = {{"event", K_EVENT}, {"field", K_FIELD}, {"tools", K_TOOLS}, {"contains", K_CONTAINS}, {"regex", K_REGEX},
                  {"runtime", K_RUNTIME}, {"skip_stdout", K_SKIP}};
    unsigned bit = 0;
    for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++)
        if (strcmp(key, keys[i].name) == 0) bit = keys[i].bit;
    if (!bit) return fail(r, "unknown key %s", key);
    if (e->seen & bit) return fail(r, "duplicate key %s", key);
    e->seen |= bit;
    skip_blank(r);
    if (r->p >= r->end || *r->p != '=') return fail(r, "expected = after %s", key);
    r->p++;
    skip_blank(r);
    if (r->p >= r->end) return fail(r, "missing value for %s", key);
    if (bit == K_EVENT || bit == K_FIELD || bit == K_RUNTIME || bit == K_SKIP) {
        if (*r->p != '"' && *r->p != '\'') return fail(r, "%s takes a string", key);
        return read_string(r, bit == K_EVENT ? &e->event : bit == K_FIELD ? &e->field
                                             : bit == K_RUNTIME ? &e->runtime : &e->skip_stdout);
    }
    if (*r->p != '[') return fail(r, "%s takes an array of strings", key);
    if (bit == K_TOOLS) e->has_tools = 1;
    return read_array(r, bit == K_TOOLS ? &e->tools : bit == K_CONTAINS ? &e->contains : &e->regex);
}

const int regex_dialect[REGEX_DIALECTS] = {REG_EXTENDED | REG_NOSUB, REG_EXTENDED | REG_NOSUB | REG_NEWLINE};

static int validate(entry *e, char *err, size_t errcap) {
    if (!e->field) return snprintf(err, errcap, "[%s]: field is required", e->name), -1;
    if (field_parse(e->field) < 0)
        return snprintf(err, errcap, "[%s]: field must be command, file_path or prompt", e->name), -1;
    if (e->runtime && !runtime_find(e->runtime))
        return snprintf(err, errcap, "[%s]: unknown runtime %s (claude-code, codex, gemini-cli, cursor, antigravity)",
                        e->name, e->runtime), -1;
    if (e->event && !kind_parse(e->event) && !native_event_known(e->runtime, e->event))
        return snprintf(err, errcap, "[%s]: event must be pre-tool, post-tool, prompt or a native event name%s%s",
                        e->name, e->runtime ? " of " : "", e->runtime ? e->runtime : ""), -1;
    /* tools = [] would skip every tool call, so it is an error, never "no tools". */
    if (e->has_tools && e->tools.n == 0) return snprintf(err, errcap, "[%s]: tools is empty", e->name), -1;
    for (size_t i = 0; i < e->tools.n; i++)
        if (!e->tools.v[i][0]) return snprintf(err, errcap, "[%s]: empty tools string", e->name), -1;
    if (e->contains.n == 0 && e->regex.n == 0)
        return snprintf(err, errcap, "[%s]: no triggers (contains or regex)", e->name), -1;
    for (size_t i = 0; i < e->contains.n; i++)
        if (!e->contains.v[i][0]) return snprintf(err, errcap, "[%s]: empty contains string", e->name), -1;
    for (size_t i = 0; i < e->regex.n; i++) {
        if (!e->regex.v[i][0]) return snprintf(err, errcap, "[%s]: empty regex string", e->name), -1;
        for (int d = 0; d < REGEX_DIALECTS; d++) {
            regex_t re;
            if (regcomp(&re, e->regex.v[i], regex_dialect[d]) != 0)
                return snprintf(err, errcap, "[%s]: regex does not compile: %s", e->name, e->regex.v[i]), -1;
            regfree(&re);
        }
    }
    return 0;
}

static int valid_utf8(const unsigned char *s, size_t n) {
    for (size_t i = 0; i < n;) {
        unsigned char c = s[i];
        size_t need = c < 0x80 ? 0 : (c >= 0xC2 && c <= 0xDF) ? 1 : (c >= 0xE0 && c <= 0xEF) ? 2
                                                                    : (c >= 0xF0 && c <= 0xF4) ? 3 : 9;
        if (need == 9 || n - i <= need) return 0;
        for (size_t k = 1; k <= need; k++)
            if ((s[i + k] & 0xC0) != 0x80) return 0;
        if ((c == 0xE0 && s[i + 1] < 0xA0) || (c == 0xED && s[i + 1] > 0x9F) || (c == 0xF0 && s[i + 1] < 0x90) ||
            (c == 0xF4 && s[i + 1] > 0x8F))
            return 0;
        i += need + 1;
    }
    return 1;
}

static int parse(reader *r, entry **head) {
    entry *cur = NULL;
    while (r->p < r->end) {
        skip_blank(r);
        if (r->p >= r->end) break;
        char c = *r->p;
        if (c == '#' || c == '\n' || c == '\r') {
            if (end_of_line(r) != 0) return -1;
            continue;
        }
        if (c == '[') {
            r->p++;
            if (r->p < r->end && *r->p == '[') return fail(r, "arrays of tables are not supported");
            skip_blank(r);
            char *name;
            if (r->p >= r->end || read_key(r, &name) != 0) return r->p >= r->end ? fail(r, "bad table header") : -1;
            skip_blank(r);
            if (r->p >= r->end || *r->p != ']') {
                free(name);
                return fail(r, "bad table header (dotted names are not supported)");
            }
            r->p++;
            cur = new_entry(r, head, name);
            if (!cur) return -1;
            if (end_of_line(r) != 0) return -1;
            continue;
        }
        if (!cur) return fail(r, "key outside a [name] table");
        char *key;
        if (read_key(r, &key) != 0) return -1;
        skip_blank(r);
        if (r->p < r->end && *r->p == '.') {
            free(key);
            return fail(r, "dotted keys are not supported");
        }
        int rc = set_key(r, cur, key);
        free(key);
        if (rc != 0 || end_of_line(r) != 0) return -1;
    }
    return 0;
}

int config_load(const char *path, entry **out, char *err, size_t errcap) {
    *out = NULL;
    FILE *f = fopen(path, "rb");
    if (!f) return snprintf(err, errcap, "cannot open %s", path), -1;
    char *buf = malloc(MAX_CONFIG + 1);
    if (!buf) {
        fclose(f);
        return snprintf(err, errcap, "out of memory"), -1;
    }
    size_t n = fread(buf, 1, MAX_CONFIG + 1, f);
    int read_err = ferror(f);
    fclose(f);
    if (read_err || n > MAX_CONFIG) {
        free(buf);
        return snprintf(err, errcap, read_err ? "cannot read %s" : "%s is larger than 1 MiB", path), -1;
    }
    if (memchr(buf, '\0', n) || !valid_utf8((unsigned char *)buf, n)) {
        free(buf);
        return snprintf(err, errcap, "%s is not UTF-8 text", path), -1;
    }
    reader r = {buf, buf + n, 1, err, errcap};
    entry *head = NULL;
    int rc = parse(&r, &head);
    free(buf);
    for (entry *e = head; rc == 0 && e; e = e->next) rc = validate(e, err, errcap);
    if (rc != 0) {
        config_free(head);
        return -1;
    }
    *out = head;
    return 0;
}

void config_free(entry *e) {
    while (e) {
        entry *next = e->next;
        free(e->name);
        free(e->runtime);
        free(e->event);
        free(e->field);
        free(e->skip_stdout);
        list_free(&e->tools);
        list_free(&e->contains);
        list_free(&e->regex);
        free(e);
        e = next;
    }
}

const entry *config_find(const entry *list, const char *name) {
    for (; list; list = list->next)
        if (strcmp(list->name, name) == 0) return list;
    return NULL;
}

int config_default_path(char *out, size_t cap) {
    const char *env = getenv("HOOKC_CONFIG");
    if (env && env[0]) return snprintf(out, cap, "%s", env) < (int)cap;
    const char *home = getenv("HOME"), *xdg = getenv("XDG_CONFIG_HOME");
    int ok;
    if (xdg && xdg[0] == '/') ok = snprintf(out, cap, "%s/hookc/hookc.toml", xdg) < (int)cap;
    else if (home && home[0]) ok = snprintf(out, cap, "%s/.config/hookc/hookc.toml", home) < (int)cap;
    else return 0;
    if (ok && access(out, F_OK) == 0) return 1;
    char legacy[4096];
    if (home && home[0] && snprintf(legacy, sizeof(legacy), "%s/.claude/hookc.toml", home) < (int)sizeof(legacy) &&
        access(legacy, F_OK) == 0 && strlen(legacy) < cap) {
        memcpy(out, legacy, strlen(legacy) + 1);
        return 1;
    }
    return ok;
}
