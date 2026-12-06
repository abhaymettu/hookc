/* hookc.toml: a strict TOML subset. Any doubt makes the whole file invalid, and an invalid file runs the real hook. */
#ifndef HOOKC_CONFIG_H
#define HOOKC_CONFIG_H

#include <stddef.h>

typedef struct {
    char **v;
    size_t n;
} strlist;

typedef struct entry {
    char *name;
    char *runtime;     /* NULL when unset: detected from the payload */
    char *event;       /* NULL when unset: a kind or a native event name */
    char *field;       /* command | file_path | prompt */
    char *skip_stdout; /* NULL when unset: a skip writes nothing */
    strlist tools;     /* has_tools == 0 when unset */
    strlist contains;
    strlist regex;
    int has_tools;
    unsigned seen;     /* keys already set, for duplicate detection */
    struct entry *next;
} entry;

/* 0 on success with *out set (possibly NULL for an empty file). -1 with a one-line message in err. */
int config_load(const char *path, entry **out, char *err, size_t errcap);
void config_free(entry *e);
const entry *config_find(const entry *list, const char *name);

/* A regex trigger is compiled under each of these and matches when any one does: whole-string anchors with `.` and
   `[^x]` crossing newlines, and per-line `^` and `$`. The union never skips what either reading would match. */
#define REGEX_DIALECTS 2
extern const int regex_dialect[REGEX_DIALECTS];

/* The default path: $HOOKC_CONFIG, else the first existing of $XDG_CONFIG_HOME/hookc/hookc.toml (or
 * $HOME/.config/hookc/hookc.toml) and $HOME/.claude/hookc.toml, else the first. 0 when no path can be formed. */
int config_default_path(char *out, size_t cap);

#endif
