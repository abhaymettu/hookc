#include "settings.h"

#include "json.h"
#include "runtime.h"

#include <limits.h>
#include <regex.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define MAX_SETTINGS (4 * 1024 * 1024)

static char *dup_n(const char *s, size_t n) {
    char *o = malloc(n + 1);
    if (!o) {
        perror("malloc");
        exit(1);
    }
    memcpy(o, s, n);
    o[n] = '\0';
    return o;
}

static char *dup_s(const char *s) { return dup_n(s, strlen(s)); }

static char *read_file(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    char *buf = malloc(MAX_SETTINGS + 1);
    size_t n = buf ? fread(buf, 1, MAX_SETTINGS + 1, f) : 0;
    fclose(f);
    if (!buf || n > MAX_SETTINGS) {
        free(buf);
        *len = n;
        return NULL;
    }
    *len = n;
    return buf;
}

static int is_space(char c) { return c == ' ' || c == '\t' || c == '\n'; }

/* For "hookc [-c path] name -- real...": set *name and *real (malloc'd). 0 when the command is not a hookc line. */
static int parse_hookc_line(const char *cmd, char **name, char **real) {
    const char *p = cmd, *w[5];
    size_t wl[5];
    int nw = 0, dd = -1;
    while (nw < 5 && dd < 0) {
        while (is_space(*p)) p++;
        if (!*p) return 0;
        w[nw] = p;
        while (*p && !is_space(*p)) p++;
        wl[nw] = (size_t)(p - w[nw]);
        if (wl[nw] == 2 && memcmp(w[nw], "--", 2) == 0) dd = nw;
        nw++;
    }
    if (dd < 0) return 0;
    const char *base = w[0];
    for (const char *q = w[0]; q < w[0] + wl[0]; q++)
        if (*q == '/') base = q + 1;
    if ((size_t)(w[0] + wl[0] - base) != 5 || memcmp(base, "hookc", 5) != 0) return 0;
    int ni;
    if (dd == 2) ni = 1;
    else if (dd == 4 && wl[1] == 2 && memcmp(w[1], "-c", 2) == 0) ni = 3;
    else return 0;
    while (is_space(*p)) p++;
    if (!*p) return 0;
    *name = dup_n(w[ni], wl[ni]);
    *real = dup_s(p);
    return 1;
}

/* Last word that looks like a script path, its directory and extension removed, reduced to [A-Za-z0-9_-]. */
static char *derive_name(const char *cmd) {
    const char *best = NULL, *p = cmd;
    size_t best_len = 0;
    while (*p) {
        while (is_space(*p)) p++;
        if (!*p) break;
        const char *s = p;
        while (*p && !is_space(*p)) p++;
        size_t n = (size_t)(p - s);
        int pathy = memchr(s, '/', n) || memchr(s, '.', n);
        if (pathy || !best) best = s, best_len = n;
    }
    char out[64];
    size_t o = 0;
    if (best) {
        const char *b = best, *e = best + best_len;
        while (e > b && (e[-1] == '"' || e[-1] == '\'' || e[-1] == '/')) e--;
        for (const char *q = b; q < e; q++)
            if (*q == '/') b = q + 1;
        const char *dot = NULL;
        for (const char *q = b + 1; q < e; q++)
            if (*q == '.') dot = q;
        if (dot) e = dot;
        for (const char *q = b; q < e && o + 1 < sizeof(out); q++) {
            char c = *q;
            if ((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')
                out[o++] = c;
            else if (o && out[o - 1] != '_')
                out[o++] = '_';
        }
    }
    while (o && out[o - 1] == '_') o--;
    if (!o) return dup_s("hook");
    return dup_n(out, o);
}

static int name_taken(const hook *list, const char *name) {
    for (; list; list = list->next)
        if (list->name && strcmp(list->name, name) == 0) return 1;
    return 0;
}

static void add_hook(hook **head, const char *runtime, const char *source, const char *event, const char *matcher,
                     const char *command, double timeout) {
    hook *h = calloc(1, sizeof(*h));
    if (!h) {
        perror("calloc");
        exit(1);
    }
    h->runtime = runtime;
    h->source = dup_s(source);
    h->event = dup_s(event);
    h->matcher = dup_s(matcher);
    h->command = dup_s(command);
    h->timeout = timeout;
    if (!parse_hookc_line(command, &h->name, &h->real)) {
        h->real = dup_s(command);
        for (const hook *g = *head; g; g = g->next) {
            if (g->runtime == runtime && !strcmp(g->event, event) && !strcmp(g->matcher, matcher) &&
                !strcmp(g->command, command)) {
                h->name = dup_s(g->name);
                break;
            }
        }
    }
    if (!h->name) {
        char *base = derive_name(command);
        size_t cap = strlen(base) + 16;
        h->name = malloc(cap);
        if (!h->name) {
            perror("malloc");
            exit(1);
        }
        snprintf(h->name, cap, "%s", base);
        for (int k = 2; name_taken(*head, h->name); k++) snprintf(h->name, cap, "%s-%d", base, k);
        free(base);
    }
    hook **tail = head;
    while (*tail) tail = &(*tail)->next;
    *tail = h;
}

/* One command handler {type?, command, timeout?}; `typed` requires type "command" when type is present. */
static void add_handler(hook **head, const runtime_info *rt, const char *label, const char *event, const char *matcher,
                        const jnode *hk) {
    const jnode *type, *cmd, *to;
    if (hk->type != J_OBJ) return;
    if (json_member(hk, "type", &type) == 1 && (type->type != J_STR || strcmp(type->str, "command"))) return;
    if (json_member(hk, "command", &cmd) != 1 || cmd->type != J_STR || !cmd->str[0]) return;
    double timeout = (json_member(hk, "timeout", &to) == 1 && to->type == J_NUM) ? atof(to->str) : 0;
    add_hook(head, rt->name, label, event, matcher, cmd->str, timeout);
}

/* The handlers of one event array: grouped {matcher, hooks[]} elements, flat handlers, or (named layout) either. */
static void add_event(hook **head, const runtime_info *rt, const char *label, const jnode *ev) {
    if (ev->type != J_ARR) return;
    for (const jnode *grp = ev->child; grp; grp = grp->next) {
        const jnode *m, *list;
        const char *matcher = (json_member(grp, "matcher", &m) == 1 && m->type == J_STR) ? m->str : "";
        if (rt->layout != L_FLAT && json_member(grp, "hooks", &list) == 1 && list->type == J_ARR) {
            for (const jnode *hk = list->child; hk; hk = hk->next) add_handler(head, rt, label, ev->key, matcher, hk);
        } else if (rt->layout != L_GROUPED) {
            add_handler(head, rt, label, ev->key, matcher, grp);
        }
    }
}

static void collect_file(hook **head, const runtime_info *rt, const char *path, const char *label) {
    size_t len = 0;
    char *buf = read_file(path, &len);
    if (!buf) {
        if (len > MAX_SETTINGS) fprintf(stderr, "hookc: %s is over 4 MiB, skipped\n", label);
        return;
    }
    jnode *root;
    if (json_parse(buf, len, &root) != 0) {
        fprintf(stderr, "hookc: %s is not valid JSON, skipped\n", label);
        free(buf);
        return;
    }
    free(buf);
    const jnode *hooks;
    if (rt->layout == L_NAMED) {
        for (const jnode *named = root->type == J_OBJ ? root->child : NULL; named; named = named->next)
            if (named->type == J_OBJ && !(json_member(named, "enabled", &hooks) == 1 && hooks->type == J_FALSE))
                for (const jnode *ev = named->child; ev; ev = ev->next) add_event(head, rt, label, ev);
    } else if (json_member(root, "hooks", &hooks) == 1 && hooks->type == J_OBJ) {
        for (const jnode *ev = hooks->child; ev; ev = ev->next) add_event(head, rt, label, ev);
    }
    json_free(root);
}

hook *settings_collect(const char *runtime) {
    hook *head = NULL;
    char path[PATH_MAX], label[PATH_MAX];
    const char *home = getenv("HOME");
    for (size_t i = 0; i < N_RUNTIMES; i++) {
        const runtime_info *rt = &RUNTIMES[i];
        if (runtime && strcmp(runtime, rt->name) != 0) continue;
        const char *dir = rt->dir_env ? getenv(rt->dir_env) : NULL;
        if (dir && dir[0]) {
            snprintf(path, sizeof(path), "%s/%s", dir, rt->user_file);
            collect_file(&head, rt, path, path);
        } else if (home && home[0]) {
            snprintf(path, sizeof(path), "%s/%s/%s", home, rt->home_dir, rt->user_file);
            snprintf(label, sizeof(label), "~/%s/%s", rt->home_dir, rt->user_file);
            collect_file(&head, rt, path, label);
        }
        for (int k = 0; k < 3 && rt->project[k]; k++) collect_file(&head, rt, rt->project[k], rt->project[k]);
    }
    return head;
}

void settings_free(hook *h) {
    while (h) {
        hook *next = h->next;
        free(h->source);
        free(h->event);
        free(h->matcher);
        free(h->command);
        free(h->real);
        free(h->name);
        free(h);
        h = next;
    }
}

/* A word the shell reads as itself. */
static int plain_word(const char *s) {
    if (!*s) return 0;
    for (; *s; s++)
        if (!strchr("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./-+:,@%=", *s)) return 0;
    return 1;
}

static size_t quote_into(char *o, const char *s) {
    size_t n = 0;
    o[n++] = '\'';
    for (; *s; s++) {
        if (*s == '\'') {
            memcpy(o + n, "'\\''", 4);
            n += 4;
        } else {
            o[n++] = *s;
        }
    }
    o[n++] = '\'';
    return n;
}

/* Prefixing "hookc name --" keeps a simple command's meaning; control operators, a leading assignment or a leading
 * shell keyword or special builtin do not survive it, so those commands go through sh -c. */
static int needs_shell(const char *cmd) {
    static const char *const lead[] = {"if", "then", "for", "while", "until", "case", "{", "!", "(", "function",
                                       "cd", "exit", "export", "set", "unset", ".", "source", "eval", "exec",
                                       "trap", "return", "shift", "readonly", "alias", ":", NULL};
    if (strpbrk(cmd, "|&;()<>\n`")) return 1;
    const char *p = cmd;
    while (is_space(*p)) p++;
    size_t n = strcspn(p, " \t\n");
    if (memchr(p, '=', n)) return 1;
    for (int i = 0; lead[i]; i++)
        if (strlen(lead[i]) == n && memcmp(p, lead[i], n) == 0) return 1;
    return 0;
}

char *wrap_command(const char *hookc_path, const char *name, const char *real) {
    size_t cap = 4 * strlen(hookc_path) + strlen(name) + 4 * strlen(real) + 32;
    char *o = malloc(cap);
    if (!o) {
        perror("malloc");
        exit(1);
    }
    size_t n = 0;
    if (plain_word(hookc_path)) n += (size_t)sprintf(o + n, "%s", hookc_path);
    else n += quote_into(o + n, hookc_path);
    n += (size_t)sprintf(o + n, " %s -- ", name);
    if (needs_shell(real)) {
        n += (size_t)sprintf(o + n, "sh -c ");
        n += quote_into(o + n, real);
    } else {
        const char *p = real;
        while (is_space(*p)) p++;
        n += (size_t)sprintf(o + n, "%s", p);
    }
    o[n] = '\0';
    return o;
}

/* dir/prog when it is an executable regular file, resolved into out (PATH_MAX bytes). */
static int try_program(const char *dir, size_t dirlen, const char *prog, char *out) {
    char cand[PATH_MAX];
    struct stat st;
    int n = snprintf(cand, sizeof(cand), "%.*s/%s", (int)dirlen, dir, prog);
    if (n < 0 || (size_t)n >= sizeof(cand)) return 0;
    return stat(cand, &st) == 0 && S_ISREG(st.st_mode) && access(cand, X_OK) == 0 && realpath(cand, out) != NULL;
}

int find_program(const char *argv0, const char *prog, char *out, size_t cap) {
    if (cap < PATH_MAX) return 0;
    const char *slash = argv0 ? strrchr(argv0, '/') : NULL;
    if (slash) return try_program(slash == argv0 ? "/" : argv0, slash == argv0 ? 1 : (size_t)(slash - argv0), prog, out);
    for (const char *path = getenv("PATH"); path && *path;) {
        size_t n = strcspn(path, ":");
        if (n ? try_program(path, n, prog, out) : try_program(".", 1, prog, out)) return 1;
        path += n + (path[n] == ':');
    }
    return 0;
}

static int matcher_match(const char *matcher, const char *s, int anchored) {
    if (!matcher[0] || strcmp(matcher, "*") == 0) return 1;
    size_t cap = strlen(matcher) + 8;
    char *pat = malloc(cap);
    if (!pat) return 0;
    snprintf(pat, cap, anchored ? "^(%s)$" : "(%s)", matcher);
    regex_t re;
    int ok = 0;
    if (regcomp(&re, pat, REG_EXTENDED | REG_NOSUB) == 0) {
        ok = regexec(&re, s, 0, NULL, 0) == 0;
        regfree(&re);
    } else {
        ok = anchored ? strcmp(matcher, s) == 0 : strstr(s, matcher) != NULL;
    }
    free(pat);
    return ok;
}

int matcher_selects(const char *matcher, const char *tool) { return matcher_match(matcher, tool, 1); }

int matcher_finds(const char *matcher, const char *command) { return matcher_match(matcher, command, 0); }
