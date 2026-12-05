/* hookc prefix-audit: what breaks prompt-cache prefix reuse, and what it costs. DESIGN.md, Prefix audit. */
#include "cmds.h"
#include "json.h"

#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_LINE (64u * 1024 * 1024)

static const char AUDIT_USAGE[] =
    "usage: hookc prefix-audit [--json] [--pricing anthropic|openai|gemini] [--read R --write W] FILE\n"
    "       hookc prefix-audit --check FILE\n";

enum { K_TIMESTAMP, K_UUID, K_EPOCH, K_PID, K_TMP, K_GIT, K_COUNT };
static const char *const KIND[K_COUNT] = {"timestamp", "uuid", "epoch", "pid", "tmp-path", "git-status"};

typedef struct {
    int kind;
    size_t start, end;
} span;

static int dig(unsigned char c) { return c >= '0' && c <= '9'; }
static int alpha(unsigned char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
static int alnum(unsigned char c) { return dig(c) || alpha(c); }
static int hexd(unsigned char c) { return dig(c) || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F'); }
static int space(unsigned char c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f'; }

/* s[p..] matches a template: 'D' a digit, 'H' a hex digit, anything else itself. */
static int shape(const unsigned char *s, size_t n, size_t p, const char *t) {
    size_t k = strlen(t);
    if (n - p < k) return 0;
    for (size_t i = 0; i < k; i++) {
        unsigned char c = s[p + i];
        if (t[i] == 'D' ? !dig(c) : t[i] == 'H' ? !hexd(c) : c != (unsigned char)t[i]) return 0;
    }
    return 1;
}

/* The match at p, kinds in table order; 0 when none. */
static int match_at(const unsigned char *s, size_t n, size_t p, span *m) {
    unsigned char prev = p ? s[p - 1] : 0;
    /* Every kind starts with a digit, a hex letter, `p`, `/`, or at a line start. */
    if (!(alnum(s[p]) || s[p] == '/' || p == 0 || prev == '\n')) return 0;
    if (alpha(s[p]) && alpha(prev)) return 0;
    m->start = p;
    if (!dig(prev) && shape(s, n, p, "DDDD-DD-DDTDD:DD")) {
        m->kind = K_TIMESTAMP;
        m->end = p + 16 + (shape(s, n, p + 16, ":DD") ? 3 : 0);
        return 1;
    }
    if (!dig(prev) && shape(s, n, p, "DD:DD:DD") && !(p + 8 < n && dig(s[p + 8]))) {
        m->kind = K_TIMESTAMP;
        m->end = p + 8;
        return 1;
    }
    if (!alnum(prev) && shape(s, n, p, "HHHHHHHH-HHHH-HHHH-HHHH-HHHHHHHHHHHH") && !(p + 36 < n && alnum(s[p + 36]))) {
        m->kind = K_UUID;
        m->end = p + 36;
        return 1;
    }
    if (!dig(prev) && dig(s[p])) {
        size_t e = p;
        while (e < n && dig(s[e])) e++;
        int lead = (s[p] - '0') * 10 + (e - p > 1 ? s[p + 1] - '0' : 0);
        if ((e - p == 10 || e - p == 13) && lead >= 15 && lead <= 20) {
            m->kind = K_EPOCH;
            m->end = e;
            return 1;
        }
    }
    if (!alpha(prev) && n - p >= 3 && (s[p] | 32) == 'p' && (s[p + 1] | 32) == 'i' && (s[p + 2] | 32) == 'd') {
        size_t e = p + 3, sep = 0, d;
        while (e < n && sep < 2 && (s[e] == ' ' || s[e] == ':' || s[e] == '=' || s[e] == '#')) e++, sep++;
        for (d = e; d < n && dig(s[d]); d++) {
        }
        if (d - e >= 2) {
            m->kind = K_PID;
            m->end = d;
            return 1;
        }
    }
    if (shape(s, n, p, "/tmp/") || shape(s, n, p, "/var/tmp/")) {
        size_t e = p;
        while (e < n && !space(s[e]) && s[e] != '\'' && s[e] != '"' && s[e] != ')' && s[e] != '`') e++;
        for (size_t i = p; i < e;) {
            if (!alnum(s[i])) {
                i++;
                continue;
            }
            size_t j = i;
            int d = 0, a = 0;
            for (; j < e && alnum(s[j]); j++) d |= dig(s[j]), a |= alpha(s[j]);
            if (j - i >= 6 && d && a) {
                m->kind = K_TMP;
                m->end = e;
                return 1;
            }
            i = j;
        }
    }
    if (p == 0 || prev == '\n') {
        static const char *const codes[] = {"?? ", " M ", "M  ", "MM ", "A  ", "AM ", " D ", "D  ", "R  ", "UU ", NULL};
        for (int c = 0; codes[c]; c++) {
            if (n - p < 4 || memcmp(s + p, codes[c], 3) != 0 || space(s[p + 3])) continue;
            const unsigned char *nl = memchr(s + p, '\n', n - p);
            m->kind = K_GIT;
            m->end = nl ? (size_t)(nl - s) : n;
            return 1;
        }
    }
    return 0;
}

/* Calls fn for each match starting at or before last, left to right, resuming after each; stops early when fn
 * returns nonzero. */
static int scan(const char *buf, size_t n, size_t from, size_t last, int (*fn)(const span *, void *), void *ctx) {
    const unsigned char *s = (const unsigned char *)buf;
    span m;
    for (size_t p = from; p < n && p <= last;) {
        if (match_at(s, n, p, &m)) {
            if (fn(&m, ctx)) return 1;
            p = m.end;
        } else {
            p++;
        }
    }
    return 0;
}

typedef struct {
    const char *name;
    double read, write;
} pricing;

typedef struct {
    int json, check;
    pricing price;
    const char *path;
} opts;

/* ---- instruction files ---- */

typedef struct {
    span *v;
    size_t n, cap;
    int oom;
} spans;

static int collect(const span *m, void *ctx) {
    spans *S = ctx;
    if (S->n == S->cap) {
        size_t cap = S->cap ? S->cap * 2 : 16;
        span *v = realloc(S->v, cap * sizeof(*v));
        if (!v) {
            S->oom = 1;
            return 1;
        }
        S->v = v, S->cap = cap;
    }
    S->v[S->n++] = *m;
    return 0;
}

static int audit_text(const opts *o, const char *buf, size_t n, jbuf *out, char *summary, size_t cap) {
    spans S = {0};
    scan(buf, n, 0, (size_t)-1, collect, &S);
    if (S.oom) {
        free(S.v);
        return 2;
    }
    size_t stable = S.n ? S.v[0].start : n;
    if (S.n)
        snprintf(summary, cap, "%s: %zu volatile %s; prefix stable for the first %zu of %zu bytes", o->path, S.n,
                 S.n == 1 ? "span" : "spans", stable, n);
    else
        snprintf(summary, cap, "%s: no volatile spans in %zu bytes", o->path, n);
    char tmp[128];
    if (o->json) {
        snprintf(tmp, sizeof(tmp), "{\"mode\":\"text\",\"bytes\":%zu,\"stable_prefix_bytes\":%zu,\"findings\":[", n,
                 stable);
        jb_put(out, tmp, strlen(tmp));
    } else {
        jb_put(out, summary, strlen(summary));
        jb_putc(out, '\n');
    }
    size_t line = 1, ls = 0, at = 0;
    for (size_t i = 0; i < S.n; i++) {
        for (; at < S.v[i].start; at++)
            if (buf[at] == '\n') line++, ls = at + 1;
        const char *text = buf + S.v[i].start;
        size_t tl = S.v[i].end - S.v[i].start, col = S.v[i].start - ls + 1;
        if (o->json) {
            snprintf(tmp, sizeof(tmp), "%s{\"kind\":\"%s\",\"line\":%zu,\"col\":%zu,\"offset\":%zu,\"text\":",
                     i ? "," : "", KIND[S.v[i].kind], line, col, S.v[i].start);
            jb_put(out, tmp, strlen(tmp));
            json_emit_string(out, text, tl);
            jb_putc(out, '}');
        } else {
            snprintf(tmp, sizeof(tmp), "  %zu:%zu  %s  ", line, col, KIND[S.v[i].kind]);
            jb_put(out, tmp, strlen(tmp));
            jb_put(out, text, tl);
            jb_putc(out, '\n');
        }
    }
    if (o->json) jb_put(out, "]}\n", 3);
    int found = S.n > 0;
    free(S.v);
    return found;
}

/* ---- traces ---- */

enum { SEG_TOOL, SEG_SYSTEM, SEG_MSG };

typedef struct {
    size_t start;
    int kind;
    size_t index;
} seg;

typedef struct {
    jbuf c;
    seg *segs;
    size_t nsegs;
    char *model; /* NULL when absent or not a string; may hold NUL, so compare by model_len */
    size_t model_len;
} request;

static void request_free(request *r) {
    jb_free(&r->c);
    free(r->segs);
    free(r->model);
    memset(r, 0, sizeof(*r));
}

static int add_seg(request *r, int kind, size_t index, const jnode *v) {
    seg *s = realloc(r->segs, (r->nsegs + 1) * sizeof(*s));
    if (!s) return -1;
    r->segs = s;
    r->segs[r->nsegs++] = (seg){r->c.n, kind, index};
    json_emit(&r->c, v, "cache_control");
    jb_putc(&r->c, '\n');
    return r->c.oom ? -1 : 0;
}

/* Member key of obj, else alt; -1 when the chosen key repeats. */
static int pick(const jnode *obj, const char *key, const char *alt, const jnode **out) {
    int f = json_member(obj, key, out);
    if (f != 0 || !alt) return f;
    return json_member(obj, alt, out);
}

/* 0 ok; -1 not a request (msg says why); -2 out of memory. */
static int build_request(const char *line, size_t len, request *r, const char **msg) {
    jnode *root = NULL;
    const jnode *tools = NULL, *sys = NULL, *msgs = NULL, *model = NULL;
    int rc = -1;
    *msg = "not strict JSON";
    if (json_parse(line, len, &root) != 0) goto out;
    *msg = "not an object with a messages or contents array";
    if (root->type != J_OBJ || json_has_dup_keys(root) != 0) goto out;
    if (pick(root, "messages", "contents", &msgs) != 1 || msgs->type != J_ARR) goto out;
    *msg = "tools is not an array";
    int t = json_member(root, "tools", &tools);
    if (t < 0 || (t == 1 && tools->type != J_ARR)) goto out;
    *msg = "system is not a string, array or object";
    int s = pick(root, "system", "systemInstruction", &sys);
    if (s < 0 || (s == 1 && sys->type != J_STR && sys->type != J_ARR && sys->type != J_OBJ)) goto out;
    rc = -2;
    size_t k = 0;
    if (t == 1)
        for (const jnode *v = tools->child; v; v = v->next, k++)
            if (add_seg(r, SEG_TOOL, k, v) != 0) goto out;
    if (s == 1 && add_seg(r, SEG_SYSTEM, 0, sys) != 0) goto out;
    k = 0;
    for (const jnode *v = msgs->child; v; v = v->next, k++)
        if (add_seg(r, SEG_MSG, k, v) != 0) goto out;
    if (json_member(root, "model", &model) == 1 && model->type == J_STR) {
        r->model = malloc(model->len + 1);
        if (!r->model) goto out;
        memcpy(r->model, model->str, model->len + 1);
        r->model_len = model->len;
    }
    rc = 0;
out:
    json_free(root);
    return rc;
}

static size_t seg_at(const request *r, size_t off) {
    size_t i = 0;
    while (i + 1 < r->nsegs && r->segs[i + 1].start <= off) i++;
    return i;
}

static size_t seg_len(const request *r, size_t i) {
    return (i + 1 < r->nsegs ? r->segs[i + 1].start : r->c.n) - r->segs[i].start;
}

typedef struct {
    const char *p;
    size_t n;
} slice;

static int slice_cmp(const void *a, const void *b) {
    const slice *x = a, *y = b;
    if (x->n != y->n) return x->n < y->n ? -1 : 1;
    return memcmp(x->p, y->p, x->n);
}

/* Tool strings of r, in order; *n set. */
static slice *tool_slices(const request *r, size_t *n) {
    *n = 0;
    for (size_t i = 0; i < r->nsegs; i++) *n += r->segs[i].kind == SEG_TOOL;
    slice *v = malloc((*n ? *n : 1) * sizeof(*v));
    if (!v) return NULL;
    for (size_t i = 0, k = 0; i < r->nsegs; i++)
        if (r->segs[i].kind == SEG_TOOL) v[k++] = (slice){r->c.p + r->segs[i].start, seg_len(r, i)};
    return v;
}

/* 1 same multiset in another order, 0 not, -1 out of memory. */
static int tools_reordered(const request *a, const request *b) {
    size_t na, nb;
    slice *x = tool_slices(a, &na), *y = tool_slices(b, &nb);
    int r = -1;
    if (x && y) {
        r = 0;
        if (na == nb) {
            int same_order = 1;
            for (size_t i = 0; i < na; i++) same_order &= slice_cmp(&x[i], &y[i]) == 0;
            qsort(x, na, sizeof(*x), slice_cmp);
            qsort(y, nb, sizeof(*y), slice_cmp);
            int same_set = 1;
            for (size_t i = 0; i < na; i++) same_set &= slice_cmp(&x[i], &y[i]) == 0;
            r = same_set && !same_order;
        }
    }
    free(x);
    free(y);
    return r;
}

typedef struct {
    size_t off;
    int kind;
} spanning;

static int covers(const span *m, void *ctx) {
    spanning *w = ctx;
    if (m->start <= w->off && w->off < m->end) {
        w->kind = m->kind;
        return 1;
    }
    return 0;
}

/* No match holds a `\n` and every segment starts after one, so a scan from the start of the segment holding off
 * finds exactly the matches a scan from byte 0 finds there. */
static int volatile_at(const request *cur, const request *prev, size_t off) {
    spanning w = {off, -1};
    scan(cur->c.p, cur->c.n, cur->segs[seg_at(cur, off)].start, off, covers, &w);
    if (w.kind < 0) scan(prev->c.p, prev->c.n, prev->segs[seg_at(prev, off)].start, off, covers, &w);
    return w.kind;
}

static void seg_label(const request *r, size_t i, char *out, size_t cap) {
    const seg *s = &r->segs[i];
    if (s->kind == SEG_SYSTEM) snprintf(out, cap, "system");
    else snprintf(out, cap, "%s[%zu]", s->kind == SEG_TOOL ? "tools" : "messages", s->index);
}

/* One line of f into *buf (without the newline). 1 got a line, 0 end of file, -1 too long or read error. */
static int read_line(FILE *f, char **buf, size_t *cap, size_t *len) {
    ssize_t n = getline(buf, cap, f);
    if (n < 0) return ferror(f) ? -1 : 0;
    if (n > 0 && (*buf)[n - 1] == '\n') (*buf)[--n] = '\0';
    *len = (size_t)n;
    return *len > MAX_LINE ? -1 : 1;
}

typedef struct {
    size_t requests, bytes, hit, ideal_hit, uncached, ideal_uncached, events;
    double actual, ideal;
} totals;

static void fmt_double(char *out, size_t cap, double v, int ok) {
    if (ok) snprintf(out, cap, "%.12g", v);
    else snprintf(out, cap, "null");
}

static int audit_trace(const opts *o, FILE *f, char **line, size_t *cap, size_t first_len, jbuf *out, char *summary,
                       size_t sumcap) {
    request prev = {0}, cur = {0};
    totals t = {0};
    jbuf events = {0};
    char tmp[512];
    size_t len = first_len, lineno = 1;
    int rc = 2, got = 1;
    for (; got == 1; got = read_line(f, line, cap, &len), lineno++) {
        if (len == 0) continue;
        const char *why;
        int b = build_request(*line, len, &cur, &why);
        if (b != 0) {
            fprintf(stderr, "hookc prefix-audit: %s: line %zu: %s\n", o->path, lineno,
                    b == -2 ? "out of memory" : why);
            goto done;
        }
        size_t L = 0, I = 0, cn = cur.c.n;
        if (t.requests > 0) {
            size_t pn = prev.c.n, m = pn < cn ? pn : cn;
            I = m;
            int model_change = prev.model && cur.model &&
                               (prev.model_len != cur.model_len || memcmp(prev.model, cur.model, cur.model_len) != 0);
            if (!model_change)
                while (L < m && prev.c.p[L] == cur.c.p[L]) L++;
            if (L < I) {
                size_t si = seg_at(&cur, L), pi = seg_at(&prev, L);
                const char *cause;
                if (model_change) cause = "model-change";
                else if (cur.segs[si].kind == SEG_TOOL || prev.segs[pi].kind == SEG_TOOL) {
                    int re = tools_reordered(&prev, &cur);
                    if (re < 0) goto oom;
                    cause = re ? "tool-reorder" : "tool-change";
                } else if (cur.segs[si].kind == SEG_SYSTEM || prev.segs[pi].kind == SEG_SYSTEM) cause = "system-edit";
                else cause = "history-edit";
                int vk = volatile_at(&cur, &prev, L);
                char label[64];
                seg_label(&cur, si, label, sizeof(label));
                if (o->json) {
                    snprintf(tmp, sizeof(tmp),
                             "%s{\"turn\":%zu,\"offset\":%zu,\"segment\":\"%s\",\"cause\":\"%s\",\"volatile\":%s%s%s,"
                             "\"lost_bytes\":%zu}",
                             t.events ? "," : "", t.requests + 1, L, label, cause, vk < 0 ? "" : "\"",
                             vk < 0 ? "null" : KIND[vk], vk < 0 ? "" : "\"", I - L);
                } else {
                    snprintf(tmp, sizeof(tmp), "  turn %zu  offset %zu  %s  %s%s%s%s  lost %zu bytes\n",
                             t.requests + 1, L, label, cause, vk < 0 ? "" : " (", vk < 0 ? "" : KIND[vk],
                             vk < 0 ? "" : ")", I - L);
                }
                jb_put(&events, tmp, strlen(tmp));
                t.events++;
            }
        }
        t.requests++;
        t.bytes += cn;
        t.hit += L;
        t.ideal_hit += I;
        t.uncached += cn - L;
        t.ideal_uncached += cn - I;
        t.actual += o->price.read * (double)L + o->price.write * (double)(cn - L);
        t.ideal += o->price.read * (double)I + o->price.write * (double)(cn - I);
        request_free(&prev);
        prev = cur;
        memset(&cur, 0, sizeof(cur));
    }
    if (got < 0) {
        fprintf(stderr, "hookc prefix-audit: %s: line %zu: unreadable or over 64 MiB\n", o->path, lineno);
        goto done;
    }
    if (events.oom) goto oom;
    char reuse[32], mult[32];
    fmt_double(reuse, sizeof(reuse), (double)t.hit / (double)t.ideal_hit, t.ideal_hit > 0);
    fmt_double(mult, sizeof(mult), t.actual / t.ideal, t.ideal > 0);
    snprintf(summary, sumcap, "%s: %zu requests, %zu prefix %s", o->path, t.requests, t.events,
             t.events == 1 ? "invalidation" : "invalidations");
    if (o->json) {
        jb_put(out, "{\"mode\":\"trace\",", 16);
        snprintf(tmp, sizeof(tmp), "\"requests\":%zu,\"invalidations\":[", t.requests);
        jb_put(out, tmp, strlen(tmp));
        jb_put(out, events.p, events.n);
        snprintf(tmp, sizeof(tmp),
                 "],\"bytes_total\":%zu,\"hit_bytes\":%zu,\"ideal_hit_bytes\":%zu,\"uncached_bytes\":%zu,"
                 "\"ideal_uncached_bytes\":%zu,\"reuse\":%s,\"cost_multiplier\":%s,\"pricing\":{\"name\":\"%s\","
                 "\"read\":%.12g,\"write\":%.12g}}\n",
                 t.bytes, t.hit, t.ideal_hit, t.uncached, t.ideal_uncached, reuse, mult, o->price.name,
                 o->price.read, o->price.write);
        jb_put(out, tmp, strlen(tmp));
    } else {
        jb_put(out, summary, strlen(summary));
        jb_putc(out, '\n');
        jb_put(out, events.p, events.n);
        /* Three decimals for a reader; --json carries full precision. */
        if (t.ideal_hit > 0) snprintf(reuse, sizeof(reuse), "%.3f", (double)t.hit / (double)t.ideal_hit);
        if (t.ideal > 0) snprintf(mult, sizeof(mult), "%.3f", t.actual / t.ideal);
        snprintf(tmp, sizeof(tmp),
                 "reuse %s of an append-only ideal; uncached %zu bytes (~%zu tokens) vs %zu ideal; cost %sx ideal "
                 "(%s: read %.2f, write %.2f)\n",
                 reuse, t.uncached, t.uncached / 4, t.ideal_uncached, mult, o->price.name, o->price.read,
                 o->price.write);
        jb_put(out, tmp, strlen(tmp));
    }
    rc = out->oom ? 2 : t.events > 0;
    goto done;
oom:
    fprintf(stderr, "hookc prefix-audit: %s: out of memory\n", o->path);
done:
    request_free(&prev);
    request_free(&cur);
    jb_free(&events);
    return rc;
}

/* 0 clean, 1 findings, 2 could not audit; the report in out, a one-line summary in summary. */
static int audit(const opts *o, jbuf *out, char *summary, size_t sumcap) {
    FILE *f = strcmp(o->path, "-") == 0 ? stdin : fopen(o->path, "rb");
    if (!f) {
        fprintf(stderr, "hookc prefix-audit: %s: %s\n", o->path, strerror(errno));
        return 2;
    }
    char *line = NULL;
    size_t cap = 0, len = 0;
    int rc = 2, got = read_line(f, &line, &cap, &len);
    jnode *root = NULL;
    const jnode *msgs;
    if (got > 0 && json_parse(line, len, &root) == 0 && root->type == J_OBJ && json_has_dup_keys(root) == 0 &&
        pick(root, "messages", "contents", &msgs) == 1 && msgs->type == J_ARR) {
        json_free(root);
        rc = audit_trace(o, f, &line, &cap, len, out, summary, sumcap);
        goto done;
    }
    json_free(root);
    /* An instruction file: the first line, its newline, then the rest, up to MAX_STDIN + 1 bytes. */
    jbuf text = {0};
    if (got > 0) {
        jb_put(&text, line, len);
        int c = 0;
        if (len <= MAX_STDIN && !feof(f)) jb_putc(&text, '\n');
        char chunk[65536];
        size_t r;
        while (text.n <= MAX_STDIN && (r = fread(chunk, 1, sizeof(chunk), f)) > 0) jb_put(&text, chunk, r);
        (void)c;
    }
    if (got < 0 || ferror(f) || text.oom) {
        fprintf(stderr, "hookc prefix-audit: %s: unreadable\n", o->path);
    } else if (text.n > MAX_STDIN || (text.n && (memchr(text.p, '\0', text.n) || !utf8_valid(text.p, text.n)))) {
        fprintf(stderr, "hookc prefix-audit: %s: not text (over 4 MiB, a NUL byte or invalid UTF-8)\n", o->path);
    } else {
        rc = audit_text(o, text.p ? text.p : "", text.n, out, summary, sumcap);
    }
    jb_free(&text);
done:
    free(line);
    if (f != stdin) fclose(f);
    return rc;
}

static int parse_num(const char *s, double *out) {
    char *end;
    errno = 0;
    double v = strtod(s, &end);
    if (errno || end == s || *end || !isfinite(v) || v < 0) return -1;
    *out = v;
    return 0;
}

int audit_main(int argc, char **argv) {
    static const pricing presets[] = {{"anthropic", 0.10, 1.25}, {"openai", 0.10, 1.00}, {"gemini", 0.10, 1.00}};
    opts o = {0, 0, presets[0], NULL};
    int bad = 0, custom = 0, preset = 0;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (strcmp(a, "--json") == 0) o.json = 1;
        else if (strcmp(a, "--check") == 0) o.check = 1;
        else if (strcmp(a, "--pricing") == 0 && i + 1 < argc) {
            const char *p = argv[++i];
            int k = 0;
            while (k < 3 && strcmp(p, presets[k].name) != 0) k++;
            if (k < 3) o.price = presets[k], preset = 1;
            else bad = 1;
        } else if (strcmp(a, "--read") == 0 && i + 1 < argc) {
            bad |= parse_num(argv[++i], &o.price.read) != 0, custom = 1;
        } else if (strcmp(a, "--write") == 0 && i + 1 < argc) {
            bad |= parse_num(argv[++i], &o.price.write) != 0, custom = 1;
        } else if (!o.path && (a[0] != '-' || strcmp(a, "-") == 0)) {
            o.path = a;
        } else {
            bad = 1;
        }
    }
    if (custom) o.price.name = "custom";
    if (bad || !o.path || (custom && preset) || o.price.write <= 0) {
        fputs(AUDIT_USAGE, stderr);
        return o.check ? 0 : 2;
    }
    jbuf out = {0};
    char summary[1024] = "";
    int rc = audit(&o, &out, summary, sizeof(summary));
    if (o.check) {
        if (rc == 1) fprintf(stderr, "%s\n", summary);
        jb_free(&out);
        return rc == 1;
    }
    if (rc != 2 && (fwrite(out.p ? out.p : "", 1, out.n, stdout) != out.n || fflush(stdout) != 0)) rc = 2;
    jb_free(&out);
    return rc;
}
