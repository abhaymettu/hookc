#include "runtime.h"

#include <string.h>

#define PRE KIND_PRE_TOOL
#define POST KIND_POST_TOOL
#define PROMPT KIND_PROMPT

/* One row per (runtime, native event). DESIGN.md, Events and runtimes; sources in docs/RUNTIMES.md. */
const event_row EVENT_ROWS[] = {
    {"claude-code", "hook_event_name", "PreToolUse", PRE, "tool_name",
     {{"tool_input.command"}, {"tool_input.file_path"}, {NULL}}},
    {"claude-code", "hook_event_name", "PostToolUse", POST, "tool_name",
     {{"tool_input.command"}, {"tool_input.file_path"}, {NULL}}},
    {"claude-code", "hook_event_name", "UserPromptSubmit", PROMPT, NULL, {{NULL}, {NULL}, {"prompt"}}},
    {"codex", "hook_event_name", "PreToolUse", PRE, "tool_name",
     {{"tool_input.command"}, {"tool_input.file_path"}, {NULL}}},
    {"codex", "hook_event_name", "PostToolUse", POST, "tool_name",
     {{"tool_input.command"}, {"tool_input.file_path"}, {NULL}}},
    {"codex", "hook_event_name", "UserPromptSubmit", PROMPT, NULL, {{NULL}, {NULL}, {"prompt"}}},
    {"gemini-cli", "hook_event_name", "BeforeTool", PRE, "tool_name",
     {{"tool_input.command"}, {"tool_input.file_path"}, {NULL}}},
    {"gemini-cli", "hook_event_name", "AfterTool", POST, "tool_name",
     {{"tool_input.command"}, {"tool_input.file_path"}, {NULL}}},
    {"gemini-cli", "hook_event_name", "BeforeAgent", PROMPT, NULL, {{NULL}, {NULL}, {"prompt"}}},
    {"cursor", "hook_event_name", "preToolUse", PRE, "tool_name", {{"tool_input.command"}, {NULL}, {NULL}}},
    {"cursor", "hook_event_name", "postToolUse", POST, "tool_name", {{"tool_input.command"}, {NULL}, {NULL}}},
    {"cursor", "hook_event_name", "beforeShellExecution", PRE, NULL, {{"command"}, {NULL}, {NULL}}},
    {"cursor", "hook_event_name", "beforeReadFile", PRE, NULL, {{NULL}, {"file_path"}, {NULL}}},
    {"cursor", "hook_event_name", "afterFileEdit", POST, NULL, {{NULL}, {"file_path"}, {NULL}}},
    {"cursor", "hook_event_name", "beforeSubmitPrompt", PROMPT, NULL, {{NULL}, {NULL}, {"prompt"}}},
    {"antigravity", "hookEventName", "PreToolUse", PRE, "toolCall.name",
     {{"toolCall.args.CommandLine"}, {"toolCall.args.TargetFile", "toolCall.args.AbsolutePath"}, {NULL}}},
    {"antigravity", "hookEventName", "PostToolUse", POST, "toolCall.name",
     {{"toolCall.args.CommandLine"}, {"toolCall.args.TargetFile", "toolCall.args.AbsolutePath"}, {NULL}}},
    {"antigravity", "hookEventName", "PreInvocation", PROMPT, NULL, {{NULL}, {NULL}, {"lastUserInput"}}},
};
const size_t N_EVENT_ROWS = sizeof(EVENT_ROWS) / sizeof(EVENT_ROWS[0]);

const runtime_info RUNTIMES[] = {
    {"claude-code", "CLAUDE_CONFIG_DIR", ".claude", "settings.json",
     {".claude/settings.json", ".claude/settings.local.json"}, L_GROUPED, "Bash", "Read", "Edit",
     {"Edit", "Write", "MultiEdit", "Read", "NotebookEdit"}},
    {"codex", "CODEX_HOME", ".codex", "hooks.json", {".codex/hooks.json"}, L_GROUPED, "Bash", NULL, NULL, {NULL}},
    {"gemini-cli", NULL, ".gemini", "settings.json", {".gemini/settings.json"}, L_GROUPED, "run_shell_command",
     "read_file", "replace", {"read_file", "write_file", "replace"}},
    {"cursor", NULL, ".cursor", "hooks.json", {".cursor/hooks.json"}, L_FLAT, "Shell", NULL, NULL, {NULL}},
    {"antigravity", NULL, ".gemini/config", "hooks.json", {".agents/hooks.json"}, L_NAMED, "run_command",
     "view_file", NULL, {"view_file"}},
};
const size_t N_RUNTIMES = sizeof(RUNTIMES) / sizeof(RUNTIMES[0]);

const runtime_info *runtime_find(const char *name) {
    for (size_t i = 0; i < N_RUNTIMES; i++)
        if (strcmp(RUNTIMES[i].name, name) == 0) return &RUNTIMES[i];
    return NULL;
}

int kind_parse(const char *s) {
    if (strcmp(s, "pre-tool") == 0) return KIND_PRE_TOOL;
    if (strcmp(s, "post-tool") == 0) return KIND_POST_TOOL;
    if (strcmp(s, "prompt") == 0) return KIND_PROMPT;
    return 0;
}

int field_parse(const char *s) {
    if (strcmp(s, "command") == 0) return F_COMMAND;
    if (strcmp(s, "file_path") == 0) return F_FILE_PATH;
    if (strcmp(s, "prompt") == 0) return F_PROMPT;
    return -1;
}

int native_event_known(const char *runtime, const char *event) {
    for (size_t i = 0; i < N_EVENT_ROWS; i++)
        if ((!runtime || strcmp(runtime, EVENT_ROWS[i].runtime) == 0) && strcmp(event, EVENT_ROWS[i].event) == 0)
            return 1;
    return 0;
}

static int jstr_is(const jnode *n, const char *s) {
    size_t len = strlen(s);
    return n->type == J_STR && n->len == len && memcmp(n->str, s, len) == 0;
}

int path_resolve(const jnode *root, const char *path, const jnode **out) {
    const jnode *cur = root;
    for (const char *p = path;;) {
        size_t n = strcspn(p, ".");
        if (cur->type != J_OBJ || json_has_dup_keys(cur) != 0) return P_DOUBT;
        char key[64];
        if (n >= sizeof(key)) return P_DOUBT;
        memcpy(key, p, n);
        key[n] = '\0';
        const jnode *next;
        int found = json_member(cur, key, &next);
        if (found < 0) return P_DOUBT;
        if (found == 0) return P_ABSENT;
        cur = next;
        if (!p[n]) break;
        p += n + 1;
    }
    if (cur->type != J_STR || memchr(cur->str, '\0', cur->len)) return P_DOUBT;
    *out = cur;
    return P_STRING;
}

static int same_str(const char *a, const char *b) { return a == b || (a && b && strcmp(a, b) == 0); }

/* Two rows read an entry on `field` the same way. */
static int rows_agree(const event_row *a, const event_row *b, int field) {
    if (a->kind != b->kind || !same_str(a->tool, b->tool)) return 0;
    for (int k = 0; k < MAX_PATHS; k++)
        if (!same_str(a->field[field][k], b->field[field][k])) return 0;
    return 1;
}

const event_row *event_resolve(const jnode *root, const char *runtime, int field) {
    const event_row *hit = NULL;
    for (size_t i = 0; i < N_EVENT_ROWS; i++) {
        const event_row *r = &EVENT_ROWS[i];
        if (runtime && strcmp(runtime, r->runtime) != 0) continue;
        const jnode *ev;
        if (json_member(root, r->event_key, &ev) != 1 || !jstr_is(ev, r->event)) continue;
        if (hit && !rows_agree(hit, r, field)) return NULL;
        if (!hit) hit = r;
    }
    return hit;
}
