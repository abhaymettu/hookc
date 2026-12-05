/* hook-bench: time the command hooks in each runtime's hook configs on sample payloads, directly and (--wrap) through hookc. A hook
 * that fails on a sample is refused, never timed; a wrapped run whose output differs from the direct run is a
 * mismatch. Either makes hook-bench exit 1. */
#include "json.h"
#include "runtime.h"
#include "settings.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <math.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

#define DEFAULT_RUNS 20
#define DEFAULT_TIMEOUT_S 10.0
#define MAX_PAYLOADS 128
#define MAX_SAMPLES (2 * MAX_PAYLOADS) /* the other half holds the built-in samples of every runtime */

typedef struct {
    const char *runtime; /* NULL for a recorded payload: any runtime with a row for its event */
    char *label;
    char *event;
    char *tool; /* NULL for an event without a tool */
    char *cmd;  /* the command of an event without a tool, which its matcher is tested against; else NULL */
    char *path; /* payload file */
} sample;

typedef struct {
    int code;      /* exit code, or -1 */
    int sig;       /* terminating signal, or 0 */
    int timed_out;
    double ms;
    char *out, *err;
    size_t outn, errn;
} result;

static char tmpdir[PATH_MAX - 64];
static volatile sig_atomic_t alarm_fired;

static void on_alarm(int sig) {
    (void)sig;
    alarm_fired = 1;
}

static void die(const char *what) {
    perror(what);
    exit(2);
}

static char *slurp(const char *path, size_t *n) {
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    size_t cap = 4096, len = 0;
    char *b = malloc(cap + 1);
    while (b) {
        size_t r = fread(b + len, 1, cap - len, f);
        len += r;
        if (len < cap) break;
        char *nb = realloc(b, cap * 2 + 1);
        if (!nb) {
            free(b);
            b = NULL;
            break;
        }
        b = nb;
        cap *= 2;
    }
    fclose(f);
    if (!b) return NULL;
    b[len] = '\0';
    *n = len;
    return b;
}

static void json_escape(char *o, size_t cap, const char *s) {
    size_t n = 0;
    for (; *s && n + 7 < cap; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') o[n++] = '\\', o[n++] = (char)c;
        else if (c < 0x20) n += (size_t)snprintf(o + n, cap - n, "\\u%04x", c);
        else o[n++] = (char)c;
    }
    o[n] = '\0';
}

static int add_sample(sample *s, int *ns, const char *runtime, const char *label, const char *event, const char *tool,
                      const char *cmd, const char *body, size_t len) {
    if (*ns >= MAX_SAMPLES) {
        fputs("hook-bench: too many samples\n", stderr);
        return -1;
    }
    char path[PATH_MAX];
    snprintf(path, sizeof(path), "%s/payload-%d.json", tmpdir, *ns);
    FILE *f = fopen(path, "wb");
    if (!f || fwrite(body, 1, len, f) != len || fclose(f) != 0) die(path);
    sample *x = &s[(*ns)++];
    x->runtime = runtime;
    x->label = strdup(label);
    x->event = strdup(event);
    x->tool = tool ? strdup(tool) : NULL;
    x->cmd = !tool && cmd ? strdup(cmd) : NULL;
    x->path = strdup(path);
    return 0;
}

typedef struct {
    const char *path, *value;
} pv;

/* A JSON object from (dotted path, string value) pairs; pairs sharing a prefix are adjacent. */
static void emit_object(char *o, size_t cap, size_t *n, const pv *p, int np, int depth) {
    *n += (size_t)snprintf(o + *n, cap - *n, "{");
    for (int i = 0; i < np && *n < cap;) {
        const char *k = p[i].path;
        for (int d = 0; d < depth; d++) k = strchr(k, '.') + 1;
        size_t kl = strcspn(k, ".");
        *n += (size_t)snprintf(o + *n, cap - *n, "%s\"%.*s\":", i ? "," : "", (int)kl, k);
        if (!k[kl]) {
            char ev[4 * PATH_MAX];
            json_escape(ev, sizeof(ev), p[i].value);
            *n += (size_t)snprintf(o + *n, cap - *n, "\"%s\"", ev);
            i++;
            continue;
        }
        int j = i;
        while (j < np) {
            const char *q = p[j].path;
            for (int d = 0; d < depth; d++) q = strchr(q, '.') + 1;
            if (strncmp(q, k, kl) != 0 || q[kl] != '.') break;
            j++;
        }
        emit_object(o, cap, n, p + i, j - i, depth + 1);
        i = j;
    }
    if (*n < cap) *n += (size_t)snprintf(o + *n, cap - *n, "}");
}

typedef struct {
    const char *label, *tool, *value;
    int field;
} want_t;

/* The built-in payloads, per runtime and built from its rows: everyday calls a guard hook should let through. */
static void builtin_samples(sample *s, int *ns, const char *transcript) {
    char cwd[PATH_MAX], readme[PATH_MAX + 16], notes[PATH_MAX + 16], body[16384 + 8 * PATH_MAX];
    if (!getcwd(cwd, sizeof(cwd))) die("getcwd");
    snprintf(readme, sizeof(readme), "%s/README.md", cwd);
    snprintf(notes, sizeof(notes), "%s/notes.txt", cwd);
    for (size_t r = 0; r < N_EVENT_ROWS; r++) {
        const event_row *row = &EVENT_ROWS[r];
        const runtime_info *rt = runtime_find(row->runtime);
        int camel = strcmp(row->event_key, "hook_event_name") != 0;
        want_t want[5];
        int nw = 0;
        if (row->kind == KIND_PROMPT) {
            want[nw++] = (want_t){"prompt", NULL, "what does this function return", F_PROMPT};
        } else if (row->tool) {
            if (rt->shell_tool) {
                want[nw++] = (want_t){"ls -la", rt->shell_tool, "ls -la", F_COMMAND};
                if (row->kind == KIND_PRE_TOOL)
                    want[nw++] = (want_t){"git status", rt->shell_tool, "git status", F_COMMAND};
            }
            if (row->kind == KIND_PRE_TOOL && rt->read_tool && row->field[F_FILE_PATH][0])
                want[nw++] = (want_t){"read", rt->read_tool, readme, F_FILE_PATH};
            if (row->kind == KIND_PRE_TOOL && rt->edit_tool && row->field[F_FILE_PATH][0])
                want[nw++] = (want_t){"edit", rt->edit_tool, notes, F_FILE_PATH};
        } else if (row->field[F_COMMAND][0]) {
            want[nw++] = (want_t){"ls -la", NULL, "ls -la", F_COMMAND};
            want[nw++] = (want_t){"git status", NULL, "git status", F_COMMAND};
        } else if (row->field[F_FILE_PATH][0]) {
            want[nw++] = (want_t){"read", NULL, readme, F_FILE_PATH};
        }
        for (int w = 0; w < nw; w++) {
            if (!row->field[want[w].field][0]) continue;
            pv p[8];
            int np = 0;
            p[np++] = (pv){camel ? "conversationId" : "session_id", "hook-bench"};
            p[np++] = (pv){camel ? "transcriptPath" : "transcript_path", transcript};
            p[np++] = (pv){"cwd", cwd};
            p[np++] = (pv){row->event_key, row->event};
            if (want[w].tool) p[np++] = (pv){row->tool, want[w].tool};
            p[np++] = (pv){row->field[want[w].field][0], want[w].value};
            size_t n = 0;
            emit_object(body, sizeof(body), &n, p, np, 0);
            char label[256];
            snprintf(label, sizeof(label), "%s %s: %s", row->runtime, row->event, want[w].label);
            add_sample(s, ns, row->runtime, label, row->event, want[w].tool,
                       want[w].field == F_COMMAND ? want[w].value : NULL, body, n);
        }
    }
}

static int user_sample(sample *s, int *ns, const char *file) {
    size_t len;
    char *body = slurp(file, &len);
    jnode *root = NULL;
    const jnode *tool;
    const event_row *row = NULL;
    if (!body || json_parse(body, len, &root) != 0 || root->type != J_OBJ ||
        !(row = event_resolve(root, NULL, F_COMMAND))) {
        fprintf(stderr, "hook-bench: %s: not a hook payload (JSON whose event a runtime row names)\n", file);
        free(body);
        json_free(root);
        return -1;
    }
    const char *t = row->tool && path_resolve(root, row->tool, &tool) == P_STRING ? tool->str : NULL;
    const jnode *cmd;
    const char *c = !row->tool && row->field[F_COMMAND][0] && path_resolve(root, row->field[F_COMMAND][0], &cmd) == P_STRING
                        ? cmd->str : NULL;
    const char *base = strrchr(file, '/') ? strrchr(file, '/') + 1 : file;
    int rc = add_sample(s, ns, NULL, base, row->event, t, c, body, len);
    free(body);
    json_free(root);
    return rc;
}

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e3 + (double)ts.tv_nsec / 1e6;
}

static void result_free(result *r) {
    free(r->out);
    free(r->err);
    r->out = r->err = NULL;
}

/* One run of `/bin/sh -c cmd` with the payload on stdin; stdout and stderr captured. */
static void run_once(const char *cmd, const char *payload, double timeout_s, result *r) {
    char out[PATH_MAX], err[PATH_MAX];
    snprintf(out, sizeof(out), "%s/stdout", tmpdir);
    snprintf(err, sizeof(err), "%s/stderr", tmpdir);
    posix_spawn_file_actions_t fa;
    posix_spawnattr_t at;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 0, payload, O_RDONLY, 0);
    posix_spawn_file_actions_addopen(&fa, 1, out, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    posix_spawn_file_actions_addopen(&fa, 2, err, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    posix_spawnattr_init(&at);
    posix_spawnattr_setflags(&at, POSIX_SPAWN_SETPGROUP);
    posix_spawnattr_setpgroup(&at, 0);
    char *argv[] = {"sh", "-c", (char *)cmd, NULL};
    memset(r, 0, sizeof(*r));
    r->code = -1;
    struct itimerval it = {{0, 0}, {(time_t)timeout_s, (suseconds_t)((timeout_s - floor(timeout_s)) * 1e6)}};
    alarm_fired = 0;
    double t0 = now_ms();
    pid_t pid;
    if (posix_spawn(&pid, "/bin/sh", &fa, &at, argv, environ) != 0) die("posix_spawn");
    setitimer(ITIMER_REAL, &it, NULL);
    int st;
    for (;;) {
        if (waitpid(pid, &st, 0) == pid) break;
        if (errno != EINTR) die("waitpid");
        if (alarm_fired && !r->timed_out) {
            r->timed_out = 1;
            kill(-pid, SIGKILL);
        }
    }
    r->ms = now_ms() - t0;
    struct itimerval off = {{0, 0}, {0, 0}};
    setitimer(ITIMER_REAL, &off, NULL);
    posix_spawn_file_actions_destroy(&fa);
    posix_spawnattr_destroy(&at);
    if (WIFEXITED(st)) r->code = WEXITSTATUS(st);
    if (WIFSIGNALED(st)) r->sig = WTERMSIG(st);
    r->out = slurp(out, &r->outn);
    r->err = slurp(err, &r->errn);
    if (!r->out || !r->err) die("reading hook output");
}

/* Why a direct run cannot be timed, or NULL when it can. */
static const char *refusal(const result *r, char *buf, size_t cap) {
    if (r->timed_out) snprintf(buf, cap, "timed out");
    else if (r->sig) snprintf(buf, cap, "killed by signal %d", r->sig);
    else if (r->code != 0) snprintf(buf, cap, "exit %d", r->code);
    else return NULL;
    return buf;
}

static void first_line(const char *s, size_t n, char *o, size_t cap) {
    size_t k = 0;
    while (k < n && s[k] != '\n' && k + 1 < cap && k < 72) o[k] = s[k], k++;
    o[k] = '\0';
}

static int cmp_double(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

/* Nearest rank: the value at 1-based rank ceil(q * n). */
static double percentile(double *v, size_t n, double q) {
    qsort(v, n, sizeof(*v), cmp_double);
    size_t rank = (size_t)ceil(q * (double)n);
    if (rank < 1) rank = 1;
    return v[rank - 1];
}

static int bench_hook(const hook *h, sample *s, int ns, int runs, int wrap, const char *hookc_path) {
    int sel[MAX_SAMPLES], nsel = 0;
    for (int i = 0; i < ns; i++) {
        if (strcmp(s[i].event, h->event) != 0 || (s[i].runtime && strcmp(s[i].runtime, h->runtime) != 0)) continue;
        if (s[i].tool ? !matcher_selects(h->matcher, s[i].tool) : s[i].cmd && !matcher_finds(h->matcher, s[i].cmd))
            continue;
        sel[nsel++] = i;
    }
    printf("\n%s  %s %s%s%s\n", h->name, h->runtime, h->event, h->matcher[0] ? " " : "", h->matcher);
    if (!nsel) {
        printf("  skipped: no sample payload for this event and matcher\n");
        return 0;
    }
    const char *direct = wrap ? h->real : h->command;
    char *gated = wrap ? wrap_command(hookc_path, h->name, h->real) : NULL;
    double timeout = h->timeout > 0 ? h->timeout : DEFAULT_TIMEOUT_S;
    size_t cap = (size_t)nsel * (size_t)runs;
    double *dt = malloc(cap * sizeof(double)), *wt = malloc(cap * sizeof(double));
    size_t nd = 0, nw = 0;
    int bad = 0;
    char why[128], line[80];
    for (int k = 0; k < nsel && !bad; k++) {
        sample *x = &s[sel[k]];
        result ref, r;
        run_once(direct, x->path, timeout, &ref); /* warm-up; each wrapped run is compared with the direct run before it */
        if (refusal(&ref, why, sizeof(why))) {
            first_line(ref.err, ref.errn, line, sizeof(line));
            printf("  REFUSED  %s on \"%s\": a failing hook is not a fast hook\n", why, x->label);
            if (line[0]) printf("  stderr:  %s\n", line);
            result_free(&ref);
            bad = 1;
            break;
        }
        for (int i = -1; i < runs && !bad; i++) {
            if (i >= 0) {
                run_once(direct, x->path, timeout, &r);
                if (refusal(&r, why, sizeof(why))) {
                    printf("  REFUSED  %s on \"%s\" (run %d): a failing hook is not a fast hook\n", why, x->label,
                           i + 1);
                    bad = 1;
                    result_free(&r);
                    continue;
                }
                dt[nd++] = r.ms;
                result_free(&ref);
                ref = r;
            }
            if (!gated) continue;
            run_once(gated, x->path, timeout, &r);
            const char *what = NULL;
            if (r.timed_out || r.sig || r.code != ref.code) what = "exit status";
            else if (r.outn != ref.outn || memcmp(r.out, ref.out, r.outn)) what = "stdout";
            else if (r.errn != ref.errn || memcmp(r.err, ref.err, r.errn)) what = "stderr";
            if (what) {
                printf("  MISMATCH %s differs through hookc on \"%s\"\n", what, x->label);
                bad = 1;
            } else if (i >= 0) {
                wt[nw++] = r.ms;
            }
            result_free(&r);
        }
        result_free(&ref);
    }
    if (!bad) {
        double d50 = percentile(dt, nd, 0.50), d95 = percentile(dt, nd, 0.95);
        printf("  %-8s %8.1f ms %8.1f ms\n", wrap ? "direct" : "p50/p95", d50, d95);
        if (gated) {
            double w50 = percentile(wt, nw, 0.50), w95 = percentile(wt, nw, 0.95);
            double ratio = w50 > 0 ? d50 / w50 : 0.0;
            if (ratio >= 1.5) printf("  %-8s %8.1f ms %8.1f ms   %.0fx faster\n", "hookc", w50, w95, ratio);
            else printf("  %-8s %8.1f ms %8.1f ms   no gain\n", "hookc", w50, w95);
        }
    }
    free(dt);
    free(wt);
    free(gated);
    return bad;
}

static void usage(FILE *f) {
    fputs("usage: hook-bench [-n runs] [--wrap] [--payload FILE]... [--hookc PATH]\n"
          "  Times each command hook in the agent runtimes' hook configs (claude-code, codex,\n"
          "  gemini-cli, cursor, antigravity) on sample payloads; prints p50 and p95 wall time.\n"
          "  --wrap  also time each hook through hookc and require identical output\n",
          f);
}

static void cleanup(sample *s, int ns, const char *transcript) {
    char p[PATH_MAX];
    for (int i = 0; i < ns; i++) {
        unlink(s[i].path);
        free(s[i].label);
        free(s[i].event);
        free(s[i].tool);
        free(s[i].cmd);
        free(s[i].path);
    }
    unlink(transcript);
    snprintf(p, sizeof(p), "%s/stdout", tmpdir);
    unlink(p);
    snprintf(p, sizeof(p), "%s/stderr", tmpdir);
    unlink(p);
    rmdir(tmpdir);
}

int main(int argc, char **argv) {
    int runs = DEFAULT_RUNS, wrap = 0, ns = 0;
    const char *payloads[MAX_SAMPLES];
    int np = 0;
    char hookc_path[PATH_MAX] = "";
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "-n") && i + 1 < argc) {
            runs = atoi(argv[++i]);
            if (runs < 1) {
                fputs("hook-bench: -n needs a positive number\n", stderr);
                return 2;
            }
        } else if (!strcmp(argv[i], "--wrap")) {
            wrap = 1;
        } else if (!strcmp(argv[i], "--payload") && i + 1 < argc) {
            if (np == MAX_PAYLOADS) {
                fprintf(stderr, "hook-bench: at most %d --payload files\n", MAX_PAYLOADS);
                return 2;
            }
            payloads[np++] = argv[++i];
        } else if (!strcmp(argv[i], "--hookc") && i + 1 < argc) {
            snprintf(hookc_path, sizeof(hookc_path), "%s", argv[++i]);
        } else if (!strcmp(argv[i], "-h") || !strcmp(argv[i], "--help")) {
            usage(stdout);
            return 0;
        } else {
            usage(stderr);
            return 2;
        }
    }
    if (wrap && !hookc_path[0] && !find_program(argv[0], "hookc", hookc_path, sizeof(hookc_path))) {
        fputs("hook-bench: --wrap needs hookc next to hook-bench or on PATH (or --hookc PATH)\n", stderr);
        return 2;
    }
    hook *hooks = settings_collect(NULL);
    if (!hooks) {
        printf("hook-bench: no command hooks in any runtime's hook config\n");
        return 0;
    }
    const char *t = getenv("TMPDIR");
    snprintf(tmpdir, sizeof(tmpdir), "%s/hook-bench-XXXXXX", t && t[0] ? t : "/tmp");
    if (!mkdtemp(tmpdir)) die("mkdtemp");
    char transcript[PATH_MAX], cwd[PATH_MAX];
    snprintf(transcript, sizeof(transcript), "%s/transcript.jsonl", tmpdir);
    FILE *tf = fopen(transcript, "w");
    if (!tf || fclose(tf) != 0) die(transcript);
    if (getcwd(cwd, sizeof(cwd))) setenv("CLAUDE_PROJECT_DIR", cwd, 0); /* Claude Code, Gemini CLI and Cursor set it */
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_alarm; /* no SA_RESTART: the alarm interrupts waitpid */
    sigaction(SIGALRM, &sa, NULL);

    sample s[MAX_SAMPLES];
    builtin_samples(s, &ns, transcript);
    int bad = 0;
    for (int i = 0; i < np; i++) bad |= user_sample(s, &ns, payloads[i]) != 0;
    printf("hook-bench: %d %s per sample, wall time p50 and p95%s\n", runs, runs == 1 ? "run" : "runs",
           wrap ? ", direct and through hookc" : "");
    for (hook *h = hooks; h; h = h->next) bad |= bench_hook(h, s, ns, runs, wrap, hookc_path);
    cleanup(s, ns, transcript);
    settings_free(hooks);
    return bad ? 1 : 0;
}
