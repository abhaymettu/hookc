# Runtime hook contracts

What hookc relies on in each runtime's hook contract, and where it was read. hookc reads these facts as data:
`src/runtime.c` holds one row per (runtime, native event), and `DESIGN.md` (Events and runtimes) states the rules
that apply to every row. Read 2026-12-04.

## The facts hookc needs

For the gate: the member naming the event, the native event names, the path of the tool name and of the command,
file path and prompt strings. For `compact --hook`: whether a post-tool hook can replace the tool output the model
sees, and in what shape. What a runtime does with a hook's reply does not matter to the gate: on a skip, hookc
writes the reply the hook gives every call it ignores (`skip_stdout`, empty by default), so the runtime sees the
same bytes either way.

## Matrix

| Runtime | Exec hooks | Gate events (pre-tool, post-tool, prompt) | `compact --hook` | Checked against |
| --- | --- | --- | --- | --- |
| Claude Code | yes | `PreToolUse`, `PostToolUse`, `UserPromptSubmit` | yes | docs [1] |
| Codex CLI | yes | `PreToolUse`, `PostToolUse`, `UserPromptSubmit` | no: no output replacement [2] | docs and source [2] |
| Gemini CLI | yes | `BeforeTool`, `AfterTool`, `BeforeAgent` | no: only a deny reason replaces output [3] | source [3] |
| Cursor | yes | `preToolUse`, `beforeShellExecution`, `beforeReadFile`, `postToolUse`, `afterFileEdit`, `beforeSubmitPrompt` | no: MCP tools only [4] | docs [4] |
| Antigravity | yes | `PreToolUse`, `PostToolUse`, `PreInvocation` | no: the hook never sees the output [5] | shipped docs and binary [5] |
| OpenCode | no: in-process plugins | not applicable | not applicable | docs and source [6] |
| Pi | no: in-process extensions | through the third-party pi-hooks shim only | no | source [7] |

## Payload paths

Paths are dotted member names from the top-level object.

| Runtime | Event member | Tool name | Command | File path | Prompt |
| --- | --- | --- | --- | --- | --- |
| Claude Code | `hook_event_name` | `tool_name` | `tool_input.command` | `tool_input.file_path` | `prompt` |
| Codex CLI | `hook_event_name` | `tool_name` | `tool_input.command` | `tool_input.file_path` (never sent) | `prompt` |
| Gemini CLI | `hook_event_name` | `tool_name` | `tool_input.command` | `tool_input.file_path` | `prompt` |
| Cursor `preToolUse`, `postToolUse` | `hook_event_name` | `tool_name` | `tool_input.command` | none (not documented) | |
| Cursor `beforeShellExecution` | `hook_event_name` | none | `command` | | |
| Cursor `beforeReadFile`, `afterFileEdit` | `hook_event_name` | none | | `file_path` | |
| Cursor `beforeSubmitPrompt` | `hook_event_name` | | | | `prompt` |
| Antigravity | `hookEventName` | `toolCall.name` | `toolCall.args.CommandLine` | `toolCall.args.TargetFile`, `toolCall.args.AbsolutePath` | `lastUserInput` |

Tool names: Claude Code `Bash`, `Read`, `Edit`, `Write`, `MultiEdit`, `NotebookEdit`; Codex `Bash`, `apply_patch`
(its `tool_input.command` is the whole patch); Gemini CLI `run_shell_command`, `read_file`, `write_file`,
`replace`; Cursor `Shell`, `Read`, `Write`, `MCP:<name>`; Antigravity `run_command`, `view_file`.

## Per runtime

### Claude Code

- Config: `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR`), `.claude/settings.json`,
  `.claude/settings.local.json`; `hooks.<Event>[].{matcher, hooks[].{type, command}}`. Commands run under `sh -c`.
- Exit 0 with no output is a pass: "exit 0 # No decision: the normal permission flow applies". Exit 2 blocks with
  stderr as the reason; other codes are non-blocking errors.
- `PostToolUse` can replace a tool's output: `hookSpecificOutput.updatedToolOutput`, which must match the tool's
  output shape (Bash: `{stdout, stderr, interrupted, isImage}`).

### Codex CLI

- Config: `$CODEX_HOME/hooks.json` (default `~/.codex/hooks.json`), `.codex/hooks.json` in trusted projects, or
  `[hooks]` in `config.toml`; the same `hooks.<Event>[].{matcher, hooks[]}` layout. Launched as `<shell> -c`.
- Payloads are Claude Code's shape: `tool_name` `Bash` with `tool_input.command`, plus `turn_id` and `model`.
  File edits go through `apply_patch`, whose `tool_input.command` holds the patch, so an entry on `file_path`
  always runs its hook under Codex.
- `PostToolUse` `tool_response` is a string, and `updatedMCPToolOutput` is rejected as unsupported: no output
  replacement. A new or changed hook command must be trusted again before Codex runs it.

### Gemini CLI

- Config: `~/.gemini/settings.json`, `.gemini/settings.json`; `hooks.<Event>[].{matcher, hooks[]}`. Launched as
  `bash -c`, stdin compact JSON without a trailing newline.
- Exit 0 with empty stdout and stderr is the same as no hook. When stdout is blank the runner parses stderr, so a
  pass must write nothing to either.
- `AfterTool` can only replace the result with "Tool result blocked: <reason>" or append context: no compaction.

### Cursor

- Config: `~/.cursor/hooks.json`, `.cursor/hooks.json`; `{"version": 1, "hooks": {"<event>": [{command, matcher}]}}`.
  The `beforeShellExecution` matcher is tested against the command, not a tool name.
- Permission hooks (`preToolUse`, `beforeShellExecution`, `beforeReadFile`) block on invalid JSON; what empty
  stdout means is not documented. Hooks that answer `{"permission":"allow"}` on calls they ignore set
  `skip_stdout` to those bytes.
- `postToolUse` `updated_mcp_tool_output` replaces output for MCP tools only; `tool_output` is a JSON string.

### Antigravity

- Config: `hooks.json` in a customization root: `.agents/hooks.json` in a project, `~/.gemini/config/hooks.json`
  globally; `{"<hook name>": {"<Event>": [...]}}`, tool events grouped under `matcher`, others a flat list. A hook
  with `"enabled": false` is off ("Defaults to `true`").
  Launched as `sh -c` in the directory holding `hooks.json`. All payload keys are camelCase.
- `PreToolUse` reads `{"decision": "allow"|"deny"|"ask"|"force_ask"}`; `"allow"` skips the permission prompt, so it
  is not a no-op. A hook that prints it on every call it ignores sets `skip_stdout` to those exact bytes.
- `PostToolUse` input carries no tool result ("The hook doesn't get the original result in its input"), so
  `overwriteResult` can only replace, never compact.
- `PreInvocation` runs before every model call and carries `lastUserInput`; hookc reads it as the prompt.
- File tool argument names are not in the shipped docs. `AbsolutePath` (`view_file`) and `TargetFile` come from the
  tool schemas in the 1.5.24 binary; an entry on `file_path` runs its hook when neither is present.

### OpenCode

In-process TypeScript plugins only (`tool.execute.before`, `tool.execute.after`); a plugin blocks by throwing. No
config-level shell hook. No process is spawned per call, so there is no startup cost for hookc to remove.

### Pi

In-process extensions only (`pi.on("tool_call", ...)`, `{block: true}`). The third-party pi-hooks package spawns
`bash -c <command>` per tool call with a Claude Code-shaped payload (`hook_event_name`, `tool_name`, `tool_input`),
so the gate reads its `command` entries. Pi's file tools name the path `path`, so a `file_path` entry always runs.

## Sources

1. Claude Code hooks reference, https://code.claude.com/docs/en/hooks (2026-12-04).
2. Codex hooks, https://developers.openai.com/codex/hooks, and https://github.com/openai/codex at `e6944d0`
   (`codex-rs/hooks/src/schema.rs`, `codex-rs/hooks/src/output_parser.rs`,
   `codex-rs/core/src/tools/handlers/apply_patch.rs`, `codex-rs/core/tests/suite/hooks.rs`).
3. https://github.com/google-gemini/gemini-cli at `8ba1fdb` (`packages/core/src/hooks/hookRunner.ts`,
   `hookPlanner.ts`, `types.ts`, `packages/core/src/core/coreToolHookTriggers.ts`, `docs/hooks/reference.md`).
4. Cursor hooks, https://cursor.com/docs/agent/hooks, which now redirects to
   https://docs.grok.com/build/agents-window/hooks (2026-12-04). Closed source.
5. Antigravity CLI 1.5.24: the shipped `agy-customizations/docs/hooks.md`, the hook result types and tool schemas
   in the binary, and a captured `PreInvocation` payload.
6. https://github.com/anomalyco/opencode at `3809c86` (plugins docs), https://opencode.ai/docs/config/.
7. https://github.com/earendil-works/pi at `800bd82` (`packages/coding-agent/docs/extensions.md`);
   https://github.com/hsingjui/pi-hooks at `8250a85` (`src/executor.ts`).
