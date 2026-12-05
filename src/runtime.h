/* Runtime adapters as data: how each agent runtime's hook payload maps onto the neutral event. DESIGN.md, Events and
 * runtimes; the contracts are in docs/RUNTIMES.md. */
#ifndef HOOKC_RUNTIME_H
#define HOOKC_RUNTIME_H

#include "json.h"

#include <stddef.h>

enum { KIND_PRE_TOOL = 1, KIND_POST_TOOL, KIND_PROMPT };
enum { F_COMMAND, F_FILE_PATH, F_PROMPT, F_COUNT };
#define MAX_PATHS 2

typedef struct {
    const char *runtime;
    const char *event_key;                 /* the top-level member naming the event */
    const char *event;                     /* the native event name */
    int kind;
    const char *tool;                      /* path of the tool name; NULL when the event names no tool */
    const char *field[F_COUNT][MAX_PATHS]; /* paths that may hold each field; NULL ends the list */
} event_row;

extern const event_row EVENT_ROWS[];
extern const size_t N_EVENT_ROWS;

/* Where each runtime keeps its hooks, for `hookc init` and hook-bench. */
enum { L_GROUPED, L_FLAT, L_NAMED };

typedef struct {
    const char *name;
    const char *dir_env;    /* names the user config dir when set, else $HOME/home_dir */
    const char *home_dir;
    const char *user_file;  /* in that dir */
    const char *project[3]; /* relative to the working directory; NULL ends */
    int layout;
    const char *shell_tool; /* sample tool names; NULL when not known */
    const char *read_tool;
    const char *edit_tool;
    const char *file_tools[6]; /* tools a file_path entry suits, for init; NULL ends */
} runtime_info;

extern const runtime_info RUNTIMES[];
extern const size_t N_RUNTIMES;

const runtime_info *runtime_find(const char *name);

/* "pre-tool", "post-tool", "prompt" -> kind; 0 otherwise. */
int kind_parse(const char *s);
/* "command", "file_path", "prompt" -> field; -1 otherwise. */
int field_parse(const char *s);
/* A native event name of `runtime` (or of any runtime when NULL). */
int native_event_known(const char *runtime, const char *event);

/* Path resolution (DESIGN.md, Events and runtimes). */
enum { P_ABSENT, P_DOUBT, P_STRING };
int path_resolve(const jnode *root, const char *path, const jnode **out);

/* The row the payload's event resolves to, among rows of `runtime` (all when NULL), with field `field` deciding
 * agreement. NULL when unknown. */
const event_row *event_resolve(const jnode *root, const char *runtime, int field);

#endif
