/* Claude Code settings.json hooks, shared by `hookc init` and hook-bench. */
#ifndef HOOKC_SETTINGS_H
#define HOOKC_SETTINGS_H

#include <stddef.h>

typedef struct hook {
    char *source;    /* settings file it came from */
    char *event;     /* PreToolUse, PostToolUse, UserPromptSubmit, Stop, ... */
    char *matcher;   /* "" when absent */
    char *command;   /* as written in settings.json */
    char *real;      /* the hook itself: the part after `--` when command already goes through hookc */
    char *name;      /* hookc entry name: from the hookc line, else derived from real */
    double timeout;  /* seconds; 0 when absent */
    struct hook *next;
} hook;

/* Hooks of type "command" from $CLAUDE_CONFIG_DIR or ~/.claude settings.json, then ./.claude/settings.json and
 * ./.claude/settings.local.json, in file order. Unreadable files are reported on stderr and skipped. */
hook *settings_collect(void);
void settings_free(hook *h);

/* The command line that sends `real` through hookc entry `name` (malloc'd). */
char *wrap_command(const char *hookc_path, const char *name, const char *real);

/* Absolute path of program `prog`: in the directory of argv0 when it has a slash, else on PATH. 0 when not found. */
int find_program(const char *argv0, const char *prog, char *out, size_t cap);

/* `matcher` (a Claude Code hook matcher) selects `tool`. */
int matcher_selects(const char *matcher, const char *tool);

#endif
