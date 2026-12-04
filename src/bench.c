/* hook-bench: time the command hooks in settings.json on sample payloads, directly and (--wrap) through hookc. A hook
 * that fails on a sample is refused, never timed; a wrapped run whose output differs from the direct run is a
 * mismatch. Either makes hook-bench exit 1. */
#include "json.h"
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
#define MAX_SAMPLES 64

typedef struct {
    char *label;
    char *event;
    char *tool; /* NULL for an event without a tool */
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

static int add_sample(sample *s, int *ns, const char *label, const char *event, const char *tool, const char *body,
                      size_t len) {
    if (*ns >= MAX_SAMPLES) return -1;
    char path[PATH_MAX];
    snprintf(path, sizeof(path), "%s/payload-%d.json", tmpdir, *ns);
    FILE *f = fopen(path, "wb");
    if (!f || fwrite(body, 1, len, f) != len || fclose(f) != 0) die(path);
    sample *x = &s[(*ns)++];
    x->label = strdup(label);
    x->event = strdup(event);
    x->tool = tool ? strdup(tool) : NULL;
    x->path = strdup(path);
    return 0;
}

/* The built-in payloads: everyday calls a guard hook should let through. */
static void builtin_samples(sample *s, int *ns, const char *transcript) {
    char cwd[PATH_MAX], ecwd[2 * PATH_MAX], etr[2 * PATH_MAX], body[16384 + 6 * PATH_MAX];
    if (!getcwd(cwd, sizeof(cwd))) die("getcwd");
    json_escape(ecwd, sizeof(ecwd), cwd);
    json_escape(etr, sizeof(etr), transcript);
    static const struct {
        const char *label, *event, *tool, *rest, *after_cwd; /* rest, then cwd and after_cwd when set */
    } defs[] = {
        {"Bash: ls -la", "PreToolUse", "Bash",
         "\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"ls -la\",\"description\":\"List files\"}", NULL},
        {"Bash: git status", "PreToolUse", "Bash",
         "\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"git status\",\"description\":\"Show status\"}", NULL},
        {"Read", "PreToolUse", "Read", "\"tool_name\":\"Read\",\"tool_input\":{\"file_path\":\"", "/README.md\"}"},
        {"Edit", "PreToolUse", "Edit",
         "\"tool_name\":\"Edit\",\"tool_input\":{\"file_path\":\"",
         "/notes.txt\",\"old_string\":\"draft\",\"new_string\":\"final\"}"},
        {"Bash: ls -la (after)", "PostToolUse", "Bash",
         "\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"ls -la\"},\"tool_response\":{\"stdout\":\"README.md\\n\","
         "\"stderr\":\"\",\"interrupted\":false}", NULL},
        {"prompt", "UserPromptSubmit", NULL, "\"prompt\":\"what does this function return\"", NULL},
    };
    for (size_t i = 0; i < sizeof(defs) / sizeof(defs[0]); i++) {
        char rest[8192 + 2 * PATH_MAX];
        snprintf(rest, sizeof(rest), "%s%s%s", defs[i].rest, defs[i].after_cwd ? ecwd : "",
                 defs[i].after_cwd ? defs[i].after_cwd : "");
        int n = snprintf(body, sizeof(body),
                         "{\"session_id\":\"hook-bench\",\"transcript_path\":\"%s\",\"cwd\":\"%s\","
                         "\"permission_mode\":\"default\",\"hook_event_name\":\"%s\",%s}",
                         etr, ecwd, defs[i].event, rest);
        add_sample(s, ns, defs[i].label, defs[i].event, defs[i].tool, body, (size_t)n);
    }
}

static int user_sample(sample *s, int *ns, const char *file) {
    size_t len;
    char *body = slurp(file, &len);
    jnode *root = NULL;
    const jnode *ev, *tool;
    if (!body || json_parse(body, len, &root) != 0 || json_member(root, "hook_event_name", &ev) != 1 ||
        ev->type != J_STR) {
        fprintf(stderr, "hook-bench: %s: not a hook payload (JSON with hook_event_name)\n", file);
        free(body);
        json_free(root);
        return -1;
    }
    const char *t = (json_member(root, "tool_name", &tool) == 1 && tool->type == J_STR) ? tool->str : NULL;
    const char *base = strrchr(file, '/') ? strrchr(file, '/') + 1 : file;
    int rc = add_sample(s, ns, base, ev->str, t, body, len);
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
        if (strcmp(s[i].event, h->event) != 0) continue;
        if (s[i].tool && !matcher_selects(h->matcher, s[i].tool)) continue;
        sel[nsel++] = i;
    }
    printf("\n%s  %s%s%s\n", h->name, h->event, h->matcher[0] ? " " : "", h->matcher);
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
          "  Times each command hook in ~/.claude/settings.json, .claude/settings.json and\n"
          "  .claude/settings.local.json on sample payloads; prints p50 and p95 wall time.\n"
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
        } else if (!strcmp(argv[i], "--payload") && i + 1 < argc && np < MAX_SAMPLES - 8) {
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
    hook *hooks = settings_collect();
    if (!hooks) {
        printf("hook-bench: no command hooks in settings.json\n");
        return 0;
    }
    const char *t = getenv("TMPDIR");
    snprintf(tmpdir, sizeof(tmpdir), "%s/hook-bench-XXXXXX", t && t[0] ? t : "/tmp");
    if (!mkdtemp(tmpdir)) die("mkdtemp");
    char transcript[PATH_MAX], cwd[PATH_MAX];
    snprintf(transcript, sizeof(transcript), "%s/transcript.jsonl", tmpdir);
    FILE *tf = fopen(transcript, "w");
    if (!tf || fclose(tf) != 0) die(transcript);
    if (getcwd(cwd, sizeof(cwd))) setenv("CLAUDE_PROJECT_DIR", cwd, 0);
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
