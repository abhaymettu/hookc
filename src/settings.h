/* The command hooks in each runtime's hook configs, shared by `hookc init` and hook-bench. */
#ifndef HOOKC_SETTINGS_H
#define HOOKC_SETTINGS_H

#include <stddef.h>

typedef struct hook {
    const char *runtime; /* a runtime name from runtime.h */
    char *source;    /* hook config file it came from */
    char *event;     /* the native event name */
    char *matcher;   /* "" when absent */
    char *command;   /* as written in the hook config */
    char *real;      /* the hook itself: the part after `--` when command already goes through hookc */
    char *name;      /* hookc entry name: from the hookc line, else derived from real */
    double timeout;  /* seconds; 0 when absent */
    struct hook *next;
} hook;

/* Command hooks from each runtime's hook configs (only `runtime`'s when not NULL), runtimes in table order, files in
 * their order, hooks in file order. Files that are not JSON are reported on stderr and skipped. */
hook *settings_collect(const char *runtime);
void settings_free(hook *h);

/* The command line that sends `real` through hookc entry `name` (malloc'd). */
char *wrap_command(const char *hookc_path, const char *name, const char *real);

/* Absolute path of program `prog`: in the directory of argv0 when it has a slash, else on PATH. 0 when not found. */
int find_program(const char *argv0, const char *prog, char *out, size_t cap);

/* `matcher` (a hook matcher: empty, `*`, a `|` list or an ERE, anchored) selects `tool`. */
int matcher_selects(const char *matcher, const char *tool);

/* `matcher` (empty, `*` or an ERE, unanchored) finds a match in `command`: Cursor's `beforeShellExecution` matcher. */
int matcher_finds(const char *matcher, const char *command);

#endif
