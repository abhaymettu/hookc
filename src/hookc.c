/* hookc: a native gate in front of an agent runtime's tool-call hook. See DESIGN.md for the decision order. */
#include "cmds.h"
#include "config.h"
#include "json.h"
#include "runtime.h"
#include "settings.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <regex.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define HOOKC_VERSION "0.3.0"

enum { SKIP = 0, RUN = 1 };

static const char USAGE[] =
    "usage: hookc [-c config] <name> -- <hook command...>   gate a hook (the command in a runtime's hook config)\n"
    "       hookc init [--runtime R] [-c config]            write a starter config from the runtimes' hook configs\n"
    "       hookc check [-c config]                         validate the config\n"
    "       hookc compact [--mode M] [--hook]               shorten build, test and diff output (stdin)\n"
    "       hookc prefix-audit [--json] [--check] FILE      find what breaks prompt-cache prefix reuse\n";

/* A decoded JSON string equals a C string, length included (a decoded string may hold a NUL). */
static int jstr_is(const jnode *n, const char *s) {
    size_t len = strlen(s);
    return n->type == J_STR && n->len == len && memcmp(n->str, s, len) == 0;
}

static int triggers_match(const entry *e, const char *s) {
    for (size_t i = 0; i < e->contains.n; i++)
        if (strstr(s, e->contains.v[i])) return 1;
    /* Only a clean REG_NOMATCH skips. A compile error or a regexec error runs: REG_ESPACE where libc reports it, and
       any errno set during the call, since glibc's regexec returns REG_NOMATCH when an allocation fails. */
    for (size_t i = 0; i < e->regex.n; i++)
        for (int d = 0; d < REGEX_DIALECTS; d++) {
            regex_t re;
            if (regcomp(&re, e->regex.v[i], regex_dialect[d]) != 0) return 1;
            errno = 0;
            int rc = regexec(&re, s, 0, NULL, 0);
            int err = errno;
            regfree(&re);
            if (rc != REG_NOMATCH || err != 0) return 1;
        }
    return 0;
}

/* Steps 2 and 4 to 7 of the decision order, for one valid entry. */
static int decide_payload(const char *buf, size_t len, const entry *e) {
    jnode *root;
    if (json_parse(buf, len, &root) != 0) return RUN;
    int d = RUN, field = field_parse(e->field);
    const event_row *row;
    const jnode *tool, *v;
    if (root->type != J_OBJ || json_has_dup_keys(root) != 0) goto out;
    if (!(row = event_resolve(root, e->runtime, field))) goto out;
    if (e->event && kind_parse(e->event) != row->kind && strcmp(e->event, row->event) != 0) goto out;
    if (row->tool && e->has_tools) {
        if (path_resolve(root, row->tool, &tool) != P_STRING) goto out;
        int listed = 0;
        for (size_t i = 0; i < e->tools.n; i++) listed |= jstr_is(tool, e->tools.v[i]);
        if (!listed) {
            d = SKIP;
            goto out;
        }
    }
    const jnode *present[MAX_PATHS];
    int n = 0;
    for (int k = 0; k < MAX_PATHS && row->field[field][k]; k++) {
        int r = path_resolve(root, row->field[field][k], &v);
        if (r == P_DOUBT) goto out;
        if (r == P_STRING) present[n++] = v;
    }
    if (n == 0) goto out;
    d = SKIP;
    for (int k = 0; k < n; k++)
        if (triggers_match(e, present[k]->str)) d = RUN;
out:
    json_free(root);
    return d;
}

static int write_all(int fd, const char *p, size_t n) {
    while (n) {
        ssize_t w = write(fd, p, n);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) return -1;
        p += w;
        n -= (size_t)w;
    }
    return 0;
}

/* SKIP writes the entry's skip_stdout; a failed write runs the hook instead, so doubt never ends in exit 0. */
static int decide(const char *buf, size_t len, int oversized, const char *cfg_path, const char *name) {
    if (oversized || !cfg_path || !name) return RUN;
    entry *cfg;
    char err[512];
    if (config_load(cfg_path, &cfg, err, sizeof(err)) != 0) return RUN;
    const entry *e = config_find(cfg, name);
    int d = e ? decide_payload(buf, len, e) : RUN;
    if (d == SKIP && e->skip_stdout && e->skip_stdout[0] && write_all(STDOUT_FILENO, e->skip_stdout, strlen(e->skip_stdout)) != 0)
        d = RUN;
    config_free(cfg);
    return d;
}

/* Hand the exact stdin bytes to cmd and exec it: buf, then (when more) whatever stdin still holds. */
static int exec_hook(char **cmd, const char *buf, size_t len, int more) {
    if (len > 0 || more) {
        int pfd[2];
        struct sigaction dfl = {.sa_handler = SIG_DFL}, caller;
        if (pipe(pfd) != 0) {
            perror("hookc: pipe");
            return 1;
        }
        size_t off = 0;
        if (fcntl(pfd[1], F_SETFL, O_NONBLOCK) == 0) {
            while (off < len) {
                ssize_t w = write(pfd[1], buf + off, len - off);
                if (w > 0) off += (size_t)w;
                else if (!(w < 0 && errno == EINTR)) break;
            }
        }
        if (off < len || more) {
            /* A double fork: the writer is reparented away from the hook, which never sees an extra child. SIGCHLD is
               SIG_DFL across it, so an inherited SIG_IGN cannot auto-reap mid before waitpid reads its status; the
               hook gets the caller's disposition back before exec. */
            if (sigemptyset(&dfl.sa_mask) != 0 || sigaction(SIGCHLD, &dfl, &caller) != 0) {
                perror("hookc: sigaction");
                return close(pfd[0]), close(pfd[1]), 1;
            }
            pid_t mid = fork();
            if (mid < 0) {
                perror("hookc: fork");
                sigaction(SIGCHLD, &caller, NULL);
                return close(pfd[0]), close(pfd[1]), 1;
            }
            if (mid == 0) {
                pid_t writer = fork();
                if (writer != 0) _exit(writer < 0);
                close(pfd[0]);
                fcntl(pfd[1], F_SETFL, 0);
                if (write_all(pfd[1], buf + off, len - off) == 0 && more) {
                    char chunk[65536];
                    for (;;) {
                        ssize_t r = read(STDIN_FILENO, chunk, sizeof(chunk));
                        if (r < 0 && errno == EINTR) continue;
                        if (r <= 0 || write_all(pfd[1], chunk, (size_t)r) != 0) break;
                    }
                }
                _exit(0);
            }
            int st = 0;
            pid_t got;
            while ((got = waitpid(mid, &st, 0)) < 0 && errno == EINTR) {
            }
            int restored = sigaction(SIGCHLD, &caller, NULL) == 0;
            if (got != mid || !WIFEXITED(st) || WEXITSTATUS(st) != 0 || !restored) {
                fputs(got != mid ? "hookc: waitpid failed\n" : !restored ? "hookc: sigaction failed\n" : "hookc: fork failed\n",
                      stderr);
                return close(pfd[0]), close(pfd[1]), 1;
            }
        }
        close(pfd[1]);
        if (dup2(pfd[0], STDIN_FILENO) < 0) {
            perror("hookc: dup2");
            close(pfd[0]);
            return 1;
        }
        close(pfd[0]);
    }
    execvp(cmd[0], cmd);
    int err = errno;
    fprintf(stderr, "hookc: %s: %s\n", cmd[0], strerror(err));
    return err == ENOENT ? 127 : 126;
}

char *read_stdin(size_t *len, int *more) {
    size_t cap = 16384, n = 0;
    char *buf = malloc(cap + 1);
    *more = 0;
    if (!buf) return NULL;
    for (;;) {
        if (n == cap) {
            if (cap > MAX_STDIN) {
                *more = 1;
                break;
            }
            cap = cap * 2 > MAX_STDIN + 1 ? MAX_STDIN + 1 : cap * 2;
            char *nb = realloc(buf, cap + 1);
            if (!nb) {
                *more = 1;
                break;
            }
            buf = nb;
        }
        ssize_t r = read(STDIN_FILENO, buf + n, cap - n);
        if (r < 0 && errno == EINTR) continue;
        if (r < 0) {
            *more = 1;
            break;
        }
        if (r == 0) break;
        n += (size_t)r;
    }
    buf[n] = '\0';
    *len = n;
    return buf;
}

static int run_mode(int argc, char **argv) {
    int dd = -1;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--") == 0) {
            dd = i;
            break;
        }
    }
    if (dd < 0 || dd + 1 >= argc) {
        fputs(USAGE, stderr);
        return 1;
    }
    char **cmd = argv + dd + 1;
    /* Malformed words before `--` leave name or cfg unset, which runs the hook. */
    const char *name = NULL, *cfg = NULL;
    char cfg_buf[PATH_MAX];
    int i = 1;
    if (i < dd && strcmp(argv[i], "-c") == 0) {
        cfg = i + 1 < dd ? argv[i + 1] : NULL;
        i += 2;
    } else if (config_default_path(cfg_buf, sizeof(cfg_buf))) {
        cfg = cfg_buf;
    }
    if (i < dd) name = argv[i++];
    if (i != dd) name = NULL;

    size_t len = 0;
    int more = 0;
    char *buf = read_stdin(&len, &more);
    if (!buf) return exec_hook(cmd, "", 0, 1);
    int oversized = more || len > MAX_STDIN;
    if (decide(buf, len, oversized, cfg, name) == SKIP) {
        free(buf);
        return 0;
    }
    int rc = exec_hook(cmd, buf, len, more); /* returns only when the hook could not start */
    free(buf);
    return rc;
}

static const char *config_arg(int argc, char **argv, char *buf, size_t cap) {
    if (argc == 4 && strcmp(argv[2], "-c") == 0) return argv[3];
    if (argc != 2) return NULL;
    return config_default_path(buf, cap) ? buf : NULL;
}

static int check_mode(int argc, char **argv) {
    char buf[PATH_MAX], err[512];
    const char *path = config_arg(argc, argv, buf, sizeof(buf));
    if (!path) {
        fputs(USAGE, stderr);
        return 1;
    }
    entry *cfg;
    if (config_load(path, &cfg, err, sizeof(err)) != 0) {
        fprintf(stderr, "hookc: %s: %s\n", path, err);
        return 1;
    }
    int n = 0;
    for (const entry *e = cfg; e; e = e->next) n++;
    printf("%s: ok, %d %s\n", path, n, n == 1 ? "entry" : "entries");
    config_free(cfg);
    return 0;
}

static void json_string(FILE *f, const char *s) {
    fputc('"', f);
    for (; *s; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') fprintf(f, "\\%c", c);
        else if (c == '\n') fputs("\\n", f);
        else if (c == '\t') fputs("\\t", f);
        else if (c < 0x20) fprintf(f, "\\u%04x", c);
        else fputc(c, f);
    }
    fputc('"', f);
}

/* The first row for a hook's (runtime, event); NULL when the event has none. */
static const event_row *hook_row(const hook *h) {
    for (size_t i = 0; i < N_EVENT_ROWS; i++)
        if (!strcmp(EVENT_ROWS[i].runtime, h->runtime) && !strcmp(EVENT_ROWS[i].event, h->event)) return &EVENT_ROWS[i];
    return NULL;
}

/* A hook init writes an entry for: its event has a row and it is not gated yet. */
static int ungated(const hook *h) { return hook_row(h) && strcmp(h->command, h->real) == 0; }

/* A matcher that is a plain list of tool names (Bash, Write|Edit). */
static int simple_matcher(const char *m) {
    if (!m[0] || !strcmp(m, "*")) return 0;
    for (const char *p = m; *p; p++)
        if (!((*p >= 'A' && *p <= 'Z') || (*p >= 'a' && *p <= 'z') || (*p >= '0' && *p <= '9') || *p == '_' ||
              *p == '|'))
            return 0;
    return m[0] != '|' && m[strlen(m) - 1] != '|' && !strstr(m, "||");
}

static const char *starter_field(const hook *h) {
    const event_row *row = hook_row(h);
    static const char *const names[F_COUNT] = {"command", "file_path", "prompt"};
    if (row->kind == KIND_PROMPT) return "prompt";
    if (!row->tool) return names[row->field[F_COMMAND][0] ? F_COMMAND : F_FILE_PATH];
    const runtime_info *rt = runtime_find(h->runtime);
    if (!simple_matcher(h->matcher) || !row->field[F_FILE_PATH][0]) return "command";
    for (const char *p = h->matcher; *p;) {
        size_t k = strcspn(p, "|"), ok = 0;
        for (int i = 0; i < 6 && rt->file_tools[i]; i++)
            ok |= strlen(rt->file_tools[i]) == k && !memcmp(p, rt->file_tools[i], k);
        if (!ok) return "command";
        p += k + (p[k] == '|');
    }
    return "file_path";
}

/* Settings text goes into a TOML comment, so every control byte (newline included) becomes a space: no settings
   value, from a trusted or an untrusted settings file, can start a line of its own in the written config. */
static void put_comment_text(FILE *f, const char *s) {
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) fputc(*p < 0x20 || *p == 0x7f ? ' ' : *p, f);
}

static int init_mode(int argc, char **argv) {
    char buf[PATH_MAX], self[PATH_MAX];
    const char *runtime = NULL;
    if (argc >= 4 && strcmp(argv[2], "--runtime") == 0) {
        runtime = argv[3];
        if (!runtime_find(runtime)) {
            fprintf(stderr, "hookc: unknown runtime %s (claude-code, codex, gemini-cli, cursor, antigravity)\n", runtime);
            return 1;
        }
        argv[2] = argv[0];
        argc -= 2;
        argv += 2;
    }
    const char *path = config_arg(argc, argv, buf, sizeof(buf));
    if (!path) {
        fputs(USAGE, stderr);
        return 1;
    }
    hook *hooks = settings_collect(runtime);
    int n = 0;
    for (hook *h = hooks; h; h = h->next) {
        if (!ungated(h)) continue;
        int dup = 0;
        for (hook *g = hooks; g != h; g = g->next) dup |= !strcmp(g->name, h->name);
        if (!dup) n++;
    }
    if (n == 0) {
        printf("No ungated tool or prompt hooks found; nothing written.\n");
        settings_free(hooks);
        return 0;
    }
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL, 0644);
    if (fd < 0) {
        fprintf(stderr, "hookc: %s: %s%s\n", path, strerror(errno),
                errno == EEXIST ? " (init never overwrites; edit it or pass -c <new path>)" : "");
        settings_free(hooks);
        return 1;
    }
    FILE *f = fdopen(fd, "w");
    fputs("# hookc.toml: the real hook runs when any trigger matches the field, or when hookc is unsure.\n"
          "# An entry with no triggers is invalid, so its hook always runs. Validate with `hookc check`.\n"
          "# A hook that prints a reply on calls it ignores needs skip_stdout set to that exact reply.\n",
          f);
    for (hook *h = hooks; h; h = h->next) {
        if (!ungated(h)) continue;
        int dup = 0;
        for (hook *g = hooks; g != h; g = g->next) dup |= !strcmp(g->name, h->name);
        if (dup) continue;
        fprintf(f, "\n# %s %s ", h->runtime, h->event);
        put_comment_text(f, h->matcher[0] ? h->matcher : "(all)");
        fputs(", from ", f);
        put_comment_text(f, h->source);
        fputs(":\n#   ", f);
        put_comment_text(f, h->command);
        fprintf(f, "\n[%s]\nruntime = \"%s\"\nevent = \"%s\"\n", h->name, h->runtime, h->event);
        if (hook_row(h)->tool && simple_matcher(h->matcher)) {
            fputs("tools = [", f);
            for (const char *p = h->matcher; *p;) {
                size_t k = strcspn(p, "|");
                fprintf(f, "%s\"%.*s\"", p == h->matcher ? "" : ", ", (int)k, p);
                p += k + (p[k] == '|');
            }
            fputs("]\n", f);
        }
        fprintf(f, "field = \"%s\"\ncontains = []  # strings this hook acts on\nregex = []     # POSIX extended regexes\n",
                starter_field(h));
    }
    fclose(f);
    const char *hookc_path = find_program(argv[0], "hookc", self, sizeof(self)) ? self : "hookc";
    printf("Wrote %s (%d %s). Add triggers to each entry, then change these lines by hand:\n", path, n,
           n == 1 ? "entry" : "entries");
    for (hook *h = hooks; h; h = h->next) {
        if (!ungated(h)) continue;
        char *wrapped = wrap_command(hookc_path, h->name, h->command);
        printf("\n%s (%s %s %s)\n-  \"command\": ", h->source, h->runtime, h->event, h->matcher);
        json_string(stdout, h->command);
        fputs("\n+  \"command\": ", stdout);
        json_string(stdout, wrapped);
        fputc('\n', stdout);
        free(wrapped);
    }
    settings_free(hooks);
    return 0;
}

int main(int argc, char **argv) {
    /* A run-mode line always holds `--`, so an entry named like a subcommand still gates its hook. */
    int dd = 0;
    for (int i = 1; i < argc; i++) dd |= strcmp(argv[i], "--") == 0;
    if (argc >= 2 && !dd) {
        if (strcmp(argv[1], "init") == 0) return init_mode(argc, argv);
        if (strcmp(argv[1], "check") == 0) return check_mode(argc, argv);
        if (strcmp(argv[1], "compact") == 0) return compact_main(argc - 1, argv + 1);
        if (strcmp(argv[1], "prefix-audit") == 0) return audit_main(argc - 1, argv + 1);
    }
    if (argc == 2 && (strcmp(argv[1], "--version") == 0)) return puts("hookc " HOOKC_VERSION) < 0;
    if (argc == 2 && (strcmp(argv[1], "-h") == 0 || strcmp(argv[1], "--help") == 0)) return fputs(USAGE, stdout) < 0;
    return run_mode(argc, argv);
}
