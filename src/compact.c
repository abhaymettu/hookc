/* hookc compact: shortens tool output without removing a line that could carry a failure. DESIGN.md, Compactor. */
#include "cmds.h"
#include "json.h"

#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define ESC 0x1B

static const char COMPACT_USAGE[] = "usage: hookc compact [--mode auto|pytest|cargo|jest|make|diff] [--hook]\n";

/* Guard words: ASCII case-insensitive (listed in lower case), and failure marks matched as bytes. */
static const char *const GUARD[] = {
    "error", "fail", "fatal", "panic", "exception", "traceback", "assert", "abort", "warn", "denied", "refused",
    "not found", "no such", "cannot", "can't", "unable", "invalid", "undefined", "unexpected", "segmentation",
    "core dumped", "killed", "signal", "timeout", "timed out", "exit", "expected", "mismatch", "conflict",
    "deprecat", "critical", "missing", "broken", "leak", "overflow", "violation",
    "\xE2\x9C\x97", "\xE2\x9C\x95", "\xE2\x9C\x98", "\xC3\x97", "\xE2\x9D\x8C", NULL};

static unsigned char lower(unsigned char c) { return c >= 'A' && c <= 'Z' ? (unsigned char)(c + 32) : c; }

static unsigned char GUARD_LEN[sizeof(GUARD) / sizeof(GUARD[0])];
static unsigned char FOLD[256];          /* ASCII lower case */
static signed char BY_FIRST[256][8];     /* guard words by folded first byte, -1 ends */
static unsigned char TRI[65536 / 8];     /* hashed raw first three bytes of a guard word, in any ASCII case */

/* The third byte past the line's end reads as 0; a 2-byte word sets every third byte, 0 included. */
static unsigned tri(unsigned a, unsigned b, unsigned c) { return (a << 9 ^ b << 4 ^ c ^ a >> 3) & 0xFFFF; }

static void guard_init(void) {
    static int ready;
    if (ready) return;
    for (int c = 0; c < 256; c++) FOLD[c] = lower((unsigned char)c);
    memset(BY_FIRST, -1, sizeof(BY_FIRST));
    for (int g = 0; GUARD[g]; g++) {
        const unsigned char *w = (const unsigned char *)GUARD[g];
        GUARD_LEN[g] = (unsigned char)strlen(GUARD[g]);
        for (unsigned v = 0; v < 8; v++)
            for (unsigned c = 0; c < 256; c++) {
                if (GUARD_LEN[g] > 2 && c != w[2]) continue;
                unsigned x[3] = {w[0], w[1], c};
                for (int j = 0; j < 3; j++)
                    if (v >> j & 1 && x[j] >= 'a' && x[j] <= 'z') x[j] -= 32;
                unsigned k = tri(x[0], x[1], x[2]);
                TRI[k >> 3] |= (unsigned char)(1u << (k & 7));
            }
        signed char *slot = BY_FIRST[w[0]];
        while (*slot >= 0) slot++;
        *slot = (signed char)g;
    }
    ready = 1;
}

static int word_at(const unsigned char *s, size_t n, size_t i, int g) {
    const unsigned char *w = (const unsigned char *)GUARD[g];
    size_t k = GUARD_LEN[g];
    if (n - i < k) return 0;
    for (size_t j = 0; j < k; j++)
        if (FOLD[s[i + j]] != w[j]) return 0;
    return 1;
}

/* A `:` then a digit, where the run of bytes other than space and tab ending at the `:` holds `.` or `/`
 * (src/x.rs:12, a.py:3). */
static int has_location(const char *s, size_t n) {
    for (const char *p = s, *end = s + n; p + 1 < end; p++) {
        p = memchr(p, ':', (size_t)(end - p) - 1);
        if (!p) return 0;
        if (p[1] < '0' || p[1] > '9') continue;
        for (const char *q = p; q > s && q[-1] != ' ' && q[-1] != '\t'; q--)
            if (q[-1] == '.' || q[-1] == '/') return 1;
    }
    return 0;
}

static int has_guard_raw(const char *str, size_t n) {
    /* Most bytes of a line rule out every guard word with one bitmap lookup on the raw next three bytes. */
    const unsigned char *s = (const unsigned char *)str;
    guard_init();
    for (size_t i = 0; i + 1 < n; i++) {
        unsigned k = tri(s[i], s[i + 1], i + 2 < n ? s[i + 2] : 0);
        if (!(TRI[k >> 3] & (1u << (k & 7)))) continue;
        for (const signed char *g = BY_FIRST[FOLD[s[i]]]; *g >= 0; g++)
            if (word_at(s, n, i, *g)) return 1;
    }
    return has_location(str, n);
}

/* Words starting with `-` (compiler flags) read as spaces. */
static int has_guard_noflags(const char *s, size_t n) {
    char *t = malloc(n + 1);
    if (!t) return 1;
    memcpy(t, s, n);
    for (size_t i = 0; i < n;) {
        if (t[i] == ' ' || t[i] == '\t') {
            i++;
            continue;
        }
        size_t j = i;
        while (j < n && t[j] != ' ' && t[j] != '\t') j++;
        if (t[i] == '-') memset(t + i, ' ', j - i);
        i = j;
    }
    int g = has_guard_raw(t, n);
    free(t);
    return g;
}

static int starts(const char *s, size_t n, const char *w) {
    if (n == 0 || s[0] != w[0]) return 0;
    size_t k = strlen(w);
    return n >= k && memcmp(s, w, k) == 0;
}

static int ends(const char *s, size_t n, const char *w) {
    size_t k = strlen(w);
    return n >= k && memcmp(s + n - k, w, k) == 0;
}

static int holds(const char *s, size_t n, const char *w) {
    size_t k = strlen(w);
    for (const char *p = s, *end = s + n; (size_t)(end - p) >= k; p++) {
        p = memchr(p, w[0], (size_t)(end - p) - k + 1);
        if (!p) return 0;
        if (memcmp(p, w, k) == 0) return 1;
    }
    return 0;
}

static int starts_any(const char *s, size_t n, const char *const *ws) {
    for (; *ws; ws++)
        if (starts(s, n, *ws)) return 1;
    return 0;
}

/* Length of s without a trailing progress mark (` [ 10%]`, ` [100%]`), or n when it has none. */
static size_t strip_progress(const char *s, size_t n) {
    if (n < 2 || s[n - 1] != ']' || s[n - 2] != '%') return n;
    size_t i = n - 2, d = 0;
    while (i > 0 && s[i - 1] >= '0' && s[i - 1] <= '9' && d < 4) i--, d++;
    if (d < 1 || d > 3) return n;
    while (i > 0 && s[i - 1] == ' ') i--;
    if (i == 0 || s[i - 1] != '[') return n;
    i--;
    size_t sp = i;
    while (i > 0 && s[i - 1] == ' ') i--;
    return i < sp ? i : n;
}

enum {
    C_CARGO_PROGRESS,
    C_CARGO_TEST_OK,
    C_PYTEST_PASS,
    C_PYTEST_PROGRESS,
    C_PIP_PROGRESS,
    C_JEST_PASS,
    C_NPM_NOISE,
    C_MAKE_DIR,
    C_MAKE_QUIET,
    C_COMPILE_CMD,
    C_NONE
};

static const int CLASS_MODE[] = {M_CARGO, M_CARGO, M_PYTEST, M_PYTEST, M_PYTEST, M_JEST, M_JEST, M_MAKE, M_MAKE, M_MAKE};

static int class_match(int c, const char *s, size_t n, const char *t, size_t tn) {
    static const char *const cargo[] = {"Compiling ", "Checking ", "Downloaded ", "Downloading ", "Fresh ",
                                        "Updating ", "Locking ", "Adding ", "Blocking ", "Building ",
                                        "Documenting ", NULL};
    static const char *const pip[] = {"Collecting ", "Downloading ", "Using cached ",
                                      "Requirement already satisfied: ", "Installing collected packages: ", NULL};
    static const char *const jest[] = {"\xE2\x9C\x93 ", "\xE2\x88\x9A ", "PASS ", NULL};
    static const char *const npm[] = {"npm http ", "npm timing ", "npm sill ", "npm verb ", "npm info ", NULL};
    static const char *const quiet[] = {"CC ", "CXX ", "LD ", "AR ", "AS ", "GEN ", "CCLD ", "CXXLD ",
                                        "INSTALL ", "RANLIB ", "HOSTCC ", "LINK ", NULL};
    static const char *const cc[] = {"cc ", "gcc ", "clang ", "c++ ", "g++ ", "clang++ ", NULL};
    switch (c) {
        case C_CARGO_PROGRESS: return starts_any(t, tn, cargo);
        case C_CARGO_TEST_OK: return starts(s, n, "test ") && ends(s, n, " ... ok");
        case C_PYTEST_PASS: return holds(s, n, "::") && ends(s, strip_progress(s, n), " PASSED");
        case C_PYTEST_PROGRESS: {
            size_t m = strip_progress(t, tn), i = 0, j, k;
            while (i < m && t[i] != ' ' && t[i] != '\t') i++;
            for (j = i; j < m && t[j] == ' '; j++) {
            }
            for (k = j; k < m && (t[k] == '.' || t[k] == 's'); k++) {
            }
            return i > 0 && j > i && k > j && k == m;
        }
        case C_PIP_PROGRESS: return starts_any(t, tn, pip);
        case C_JEST_PASS: return starts_any(t, tn, jest);
        case C_NPM_NOISE: return starts_any(s, n, npm);
        case C_MAKE_DIR:
            return starts(s, n, "make") && (holds(s, n, ": Entering directory ") || holds(s, n, ": Leaving directory "));
        case C_MAKE_QUIET: return starts_any(t, tn, quiet);
        case C_COMPILE_CMD: return starts_any(t, tn, cc) && (holds(s, n, " -c ") || holds(s, n, " -o "));
    }
    return 0;
}

/* The line's key: a noise class, or C_NONE for its exact text. */
static int line_key(const char *s, size_t n, int mode) {
    size_t lead = 0;
    while (lead < n && (s[lead] == ' ' || s[lead] == '\t')) lead++;
    for (int c = 0; c < C_NONE; c++) {
        if (!(CLASS_MODE[c] & mode) || !class_match(c, s, n, s + lead, n - lead)) continue;
        int guarded = c == C_COMPILE_CMD ? has_guard_noflags(s, n) : has_guard_raw(s, n);
        return guarded ? C_NONE : c;
    }
    return C_NONE;
}

/* Step 1: drop well-formed ECMA-48 escape sequences. */
static void strip_escapes(const char *in, size_t n, jbuf *out) {
    const unsigned char *b = (const unsigned char *)in;
    size_t keep = 0, osc_none = (size_t)-1; /* no OSC terminator at or after this index */
    for (size_t i = 0; i < n; i++) {
        const unsigned char *e = memchr(b + i, ESC, n - i);
        if (!e) break;
        i = (size_t)(e - b);
        size_t j = i + 1, end = 0; /* end: one past the sequence, 0 when malformed */
        if (j < n && b[j] == '[') {
            j++;
            while (j < n && b[j] >= 0x30 && b[j] <= 0x3F) j++;
            while (j < n && b[j] >= 0x20 && b[j] <= 0x2F) j++;
            if (j < n && b[j] >= 0x40 && b[j] <= 0x7E) end = j + 1;
        } else if (j < n && b[j] == ']') {
            if (i + 2 < osc_none) {
                for (j = i + 2; j < n; j++) {
                    if (b[j] == 0x07) {
                        end = j + 1;
                        break;
                    }
                    if (b[j] == ESC && j + 1 < n && b[j + 1] == '\\') {
                        end = j + 2;
                        break;
                    }
                }
                if (!end) osc_none = i + 2;
            }
        } else {
            while (j < n && b[j] >= 0x20 && b[j] <= 0x2F) j++;
            if (j < n && b[j] >= 0x30 && b[j] <= 0x7E) end = j + 1;
        }
        if (!end) continue;
        jb_put(out, in + keep, i - keep);
        keep = end;
        i = end - 1;
    }
    jb_put(out, in + keep, n - keep);
}

typedef struct {
    const char *p;
    size_t n;
    char *own; /* a marker this compaction wrote */
    int key;
} line;

typedef struct {
    line *v;
    size_t n, cap;
    int oom;
} lines;

static void push(lines *L, const char *p, size_t n, char *own) {
    if (L->oom) {
        free(own);
        return;
    }
    if (L->n == L->cap) {
        size_t cap = L->cap ? L->cap * 2 : 256;
        line *v = realloc(L->v, cap * sizeof(*v));
        if (!v) {
            L->oom = 1;
            free(own);
            return;
        }
        L->v = v;
        L->cap = cap;
    }
    L->v[L->n++] = (line){p, n, own, C_NONE};
}

/* Step 2: lines, and `\r` pieces within each. */
static void split_lines(const char *s, size_t n, lines *L) {
    size_t a = 0;
    while (a < n) {
        const char *nl = memchr(s + a, '\n', n - a);
        size_t b = nl ? (size_t)(nl - s) : n;
        size_t last_a = 0, last_n = 0, pieces = 0;
        for (size_t p = a; p <= b;) {
            const char *cr = memchr(s + p, '\r', b - p);
            size_t q = cr ? (size_t)(cr - s) : b;
            if (q > p) {
                if (pieces && has_guard_raw(s + last_a, last_n)) push(L, s + last_a, last_n, NULL);
                last_a = p, last_n = q - p, pieces++;
            }
            p = q + 1;
        }
        push(L, s + (pieces ? last_a : a), pieces ? last_n : 0, NULL);
        a = b + 1;
    }
}

static int generated_path(const char *s, size_t n) {
    static const char *const locks[] = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
                                        "bun.lock", "Cargo.lock", "poetry.lock", "Pipfile.lock", "uv.lock",
                                        "go.sum", "Gemfile.lock", "composer.lock", "flake.lock", NULL};
    size_t p = n, found = 0;
    for (size_t i = 0; i + 3 <= n; i++)
        if (memcmp(s + i, " b/", 3) == 0) p = i + 3, found = 1;
    if (!found) return 0;
    const char *path = s + p;
    size_t plen = n - p, base = plen;
    while (base > 0 && path[base - 1] != '/') base--;
    for (int i = 0; locks[i]; i++)
        if (plen - base == strlen(locks[i]) && memcmp(path + base, locks[i], plen - base) == 0) return 1;
    return ends(path, plen, ".min.js") || ends(path, plen, ".min.css") || ends(path, plen, ".map");
}

/* Step 3: hunks of a generated file's diff section become one marker. */
static void collapse_generated(lines *in, lines *out) {
    size_t i = 0;
    while (i < in->n) {
        line *l = &in->v[i];
        if (!starts(l->p, l->n, "diff --git ") || !generated_path(l->p, l->n)) {
            push(out, l->p, l->n, NULL);
            i++;
            continue;
        }
        size_t end = i + 1;
        while (end < in->n && !starts(in->v[end].p, in->v[end].n, "diff --git ")) end++;
        size_t h = i + 1;
        while (h < end && !starts(in->v[h].p, in->v[h].n, "+++ ")) h++;
        size_t count = h < end ? end - h - 1 : 0;
        if (count < 4) {
            for (; i < end; i++) push(out, in->v[i].p, in->v[i].n, NULL);
            continue;
        }
        for (; i <= h; i++) push(out, in->v[i].p, in->v[i].n, NULL);
        size_t add = 0, del = 0;
        for (; i < end; i++) {
            add += in->v[i].n > 0 && in->v[i].p[0] == '+';
            del += in->v[i].n > 0 && in->v[i].p[0] == '-';
        }
        char *m = malloc(96);
        if (!m) {
            out->oom = 1;
            return;
        }
        int k = snprintf(m, 96, "[... %zu lines of generated diff collapsed (+%zu -%zu) ...]", count, add, del);
        push(out, m, (size_t)k, m);
    }
}

static int same_key(const line *a, const line *b) {
    if (a->key != b->key) return 0;
    return a->key != C_NONE || (a->n == b->n && memcmp(a->p, b->p, a->n) == 0);
}

void compact_text(const char *in, size_t n, int mode, jbuf *out) {
    jbuf clean = {0};
    lines L = {0}, D = {0};
    strip_escapes(in, n, &clean);
    if (clean.oom) {
        out->oom = 1;
        goto done;
    }
    int ends_nl = clean.n > 0 && clean.p[clean.n - 1] == '\n';
    split_lines(clean.p, clean.n, &L);
    lines *use = &L;
    if (mode & M_DIFF) {
        collapse_generated(&L, &D);
        use = &D;
    }
    if (use->oom) {
        out->oom = 1;
        goto done;
    }
    for (size_t i = 0; i < use->n; i++) use->v[i].key = use->v[i].own ? C_NONE : line_key(use->v[i].p, use->v[i].n, mode);
    for (size_t i = 0; i < use->n;) {
        size_t j = i + 1;
        while (j < use->n && same_key(&use->v[i], &use->v[j])) j++;
        size_t run = j - i, removed = 0;
        char marker[80];
        int mlen = 0;
        if (run >= 4) {
            for (size_t k = i + 1; k + 1 < j; k++) removed += use->v[k].n + 1;
            mlen = snprintf(marker, sizeof(marker), "[... %zu similar lines collapsed ...]", run - 2);
        }
        if (run >= 4 && (size_t)mlen + 1 < removed) {
            jb_put(out, use->v[i].p, use->v[i].n);
            jb_putc(out, '\n');
            jb_put(out, marker, (size_t)mlen);
            jb_putc(out, '\n');
            jb_put(out, use->v[j - 1].p, use->v[j - 1].n);
            jb_putc(out, '\n');
        } else {
            for (size_t k = i; k < j; k++) {
                jb_put(out, use->v[k].p, use->v[k].n);
                jb_putc(out, '\n');
            }
        }
        i = j;
    }
    if (!ends_nl && out->n > 0) out->n--;
done:
    for (size_t i = 0; i < D.n; i++) free(D.v[i].own);
    free(L.v);
    free(D.v);
    jb_free(&clean);
}

static int write_all(const char *p, size_t n) {
    while (n) {
        ssize_t w = write(STDOUT_FILENO, p, n);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) return -1;
        p += w;
        n -= (size_t)w;
    }
    return 0;
}

/* Bytes read so far, then the rest of stdin, unchanged. */
static int passthrough(const char *buf, size_t len) {
    if (write_all(buf, len) != 0) return 1;
    char chunk[65536];
    for (;;) {
        ssize_t r = read(STDIN_FILENO, chunk, sizeof(chunk));
        if (r < 0 && errno == EINTR) continue;
        if (r < 0) return 1;
        if (r == 0) return 0;
        if (write_all(chunk, (size_t)r) != 0) return 1;
    }
}

static int filter(int mode) {
    size_t len = 0;
    int more = 0;
    char *buf = read_stdin(&len, &more);
    if (!buf) return passthrough("", 0);
    int rc;
    if (more || len > MAX_STDIN || memchr(buf, '\0', len) || !utf8_valid(buf, len)) {
        rc = passthrough(buf, len);
    } else {
        jbuf out = {0};
        compact_text(buf, len, mode, &out);
        rc = out.oom ? write_all(buf, len) != 0 : write_all(out.p, out.n) != 0;
        jb_free(&out);
    }
    free(buf);
    return rc;
}

static int jstr_eq(const jnode *n, const char *s) {
    return n->type == J_STR && n->len == strlen(s) && memcmp(n->str, s, n->len) == 0;
}

static int key_is(const jnode *m, const char *k) { return m->keylen == strlen(k) && memcmp(m->key, k, m->keylen) == 0; }

/* Claude Code PostToolUse(Bash), the one runtime whose post-tool hook can replace the output (docs/RUNTIMES.md):
   reply with tool_response, stdout and stderr compacted; print nothing on any doubt or any other payload. */
static int hook(int mode) {
    size_t len = 0;
    int more = 0;
    char *buf = read_stdin(&len, &more);
    if (!buf) return 0;
    jnode *root = NULL;
    jbuf parts[2] = {{0}, {0}}, reply = {0};
    const jnode *ev, *tool, *resp, *field[2] = {NULL, NULL};
    static const char *const names[2] = {"stdout", "stderr"};
    if (more || len > MAX_STDIN || json_parse(buf, len, &root) != 0) goto out;
    if (root->type != J_OBJ || json_has_dup_keys(root) != 0) goto out;
    if (json_member(root, "hook_event_name", &ev) != 1 || !jstr_eq(ev, "PostToolUse")) goto out;
    if (json_member(root, "tool_name", &tool) != 1 || !jstr_eq(tool, "Bash")) goto out;
    if (json_member(root, "tool_response", &resp) != 1 || resp->type != J_OBJ || json_has_dup_keys(resp) != 0) goto out;
    int strings = 0, changed = 0;
    for (int f = 0; f < 2; f++) {
        const jnode *v;
        if (json_member(resp, names[f], &v) != 1 || v->type != J_STR) continue;
        strings++;
        if (v->len && memchr(v->str, '\0', v->len)) continue;
        compact_text(v->str, v->len, mode, &parts[f]);
        if (parts[f].oom) goto out;
        if (parts[f].n != v->len || (v->len && memcmp(parts[f].p, v->str, v->len) != 0)) field[f] = v, changed = 1;
    }
    if (!strings || !changed) goto out;
    static const char head[] = "{\"hookSpecificOutput\":{\"hookEventName\":\"PostToolUse\",\"updatedToolOutput\":{";
    jb_put(&reply, head, sizeof(head) - 1);
    for (const jnode *m = resp->child; m; m = m->next) {
        if (m != resp->child) jb_putc(&reply, ',');
        json_emit_string(&reply, m->key, m->keylen);
        jb_putc(&reply, ':');
        int f = key_is(m, "stdout") ? 0 : key_is(m, "stderr") ? 1 : -1;
        if (f >= 0 && field[f] == m) json_emit_string(&reply, parts[f].p ? parts[f].p : "", parts[f].n);
        else json_emit(&reply, m, NULL);
    }
    jb_put(&reply, "}}}\n", 4);
    if (!reply.oom) write_all(reply.p, reply.n);
out:
    json_free(root);
    jb_free(&parts[0]);
    jb_free(&parts[1]);
    jb_free(&reply);
    free(buf);
    return 0;
}

int compact_main(int argc, char **argv) {
    static const char *const modes[] = {"pytest", "cargo", "jest", "make", "diff", NULL};
    int mode = M_AUTO, as_hook = 0, bad = 0;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--hook") == 0) {
            as_hook = 1;
        } else if (strcmp(argv[i], "--mode") == 0 && i + 1 < argc) {
            const char *m = argv[++i];
            if (strcmp(m, "auto") == 0) {
                mode = M_AUTO;
                continue;
            }
            int k = 0;
            while (modes[k] && strcmp(m, modes[k]) != 0) k++;
            if (modes[k]) mode = 1 << k;
            else bad = 1;
        } else {
            bad = 1;
        }
    }
    if (bad) {
        if (as_hook) return 0; /* a hook prints nothing: the model sees the original output */
        fputs(COMPACT_USAGE, stderr);
        passthrough("", 0);
        return 2;
    }
    return as_hook ? hook(mode) : filter(mode);
}
