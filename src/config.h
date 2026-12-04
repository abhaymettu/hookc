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
    char *event;       /* NULL when unset */
    char *field;       /* command | file_path | prompt */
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

/* The default path: $HOOKC_CONFIG, else $HOME/.claude/hookc.toml. 0 when neither is set. */
int config_default_path(char *out, size_t cap);

#endif
