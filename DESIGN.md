# hookc design

hookc is one C99 binary (libc only) with three jobs on the path between a coding agent and its model:

- the gate (run mode, below): a native gate in front of an existing tool-call hook, for any agent runtime that runs
  hooks as processes. It reads the hook event JSON on stdin, decides in under 2 ms whether the hook could
  act on it, and either skips (exit 0 with the reply the hook gives calls it ignores) or `exec`s the real hook with
  the exact stdin bytes. The real hook stays unchanged.
- `hookc compact`: shortens build, test and diff output before it enters the model's context, and never removes a
  line that could carry a failure (Compactor, below).
- `hookc prefix-audit`: finds what breaks prompt-cache prefix reuse in instruction files and in logged API request
  sequences, and prices the loss (Prefix audit, below).

Subcommand dispatch keeps every v0.1 hook line working: `init`, `check`, `compact` and `prefix-audit` are
subcommands only when no argument is exactly `--`. A run-mode line always holds `--`, so an entry named `compact` or
`prefix-audit` still gates its hook.

## Events and runtimes

Every feature reads one neutral event. A runtime is an adapter onto it, written as data: a table in `src/runtime.c`
with one row per (runtime, native event). `docs/RUNTIMES.md` records the contract each row was read from.

- Kind: `pre-tool` (before a tool runs), `post-tool` (after it ran) or `prompt` (carries the user's prompt).
- Tool: the tool's name, when the event names one.
- Fields: `command` (the command string of a shell or patch tool), `file_path` (the path a file tool acts on),
  `prompt` (the prompt text).

A row holds the runtime, the member naming the event, the native event name, the kind, the path of the tool name
(none when the event names no tool), and for each field the paths that may hold it (none, one or two). A path is a
dotted list of member names from the top-level object.

| Runtime | Event member | Native event: kind | Tool | `command` | `file_path` | `prompt` |
| --- | --- | --- | --- | --- | --- | --- |
| `claude-code`, `codex` | `hook_event_name` | `PreToolUse`: pre-tool, `PostToolUse`: post-tool | `tool_name` | `tool_input.command` | `tool_input.file_path` | |
| `claude-code`, `codex` | `hook_event_name` | `UserPromptSubmit`: prompt | | | | `prompt` |
| `gemini-cli` | `hook_event_name` | `BeforeTool`: pre-tool, `AfterTool`: post-tool | `tool_name` | `tool_input.command` | `tool_input.file_path` | |
| `gemini-cli` | `hook_event_name` | `BeforeAgent`: prompt | | | | `prompt` |
| `cursor` | `hook_event_name` | `preToolUse`: pre-tool, `postToolUse`: post-tool | `tool_name` | `tool_input.command` | | |
| `cursor` | `hook_event_name` | `beforeShellExecution`: pre-tool | | `command` | | |
| `cursor` | `hook_event_name` | `beforeReadFile`: pre-tool, `afterFileEdit`: post-tool | | | `file_path` | |
| `cursor` | `hook_event_name` | `beforeSubmitPrompt`: prompt | | | | `prompt` |
| `antigravity` | `hookEventName` | `PreToolUse`: pre-tool, `PostToolUse`: post-tool | `toolCall.name` | `toolCall.args.CommandLine` | `toolCall.args.TargetFile`, `toolCall.args.AbsolutePath` | |
| `antigravity` | `hookEventName` | `PreInvocation`: prompt | | | | `lastUserInput` |

Codex never sends `tool_input.file_path` (its file edits are `apply_patch`, with the patch in `tool_input.command`);
the path is listed because its payloads share Claude Code's shape, so their rows agree. OpenCode and Pi have no
rows: their hooks are in-process plugins, so no process is spawned per call and there is no startup cost to remove.

The event of a payload (its top-level object, already checked by step 2 below):

- A row matches when the payload's member named by the row's event member is a string equal to the row's native
  event. An entry with `runtime` set considers only that runtime's rows; otherwise every row.
- No row matches: unknown. More than one: they must agree on the kind, the tool path and the paths of the entry's
  field; otherwise unknown. (`claude-code` and `codex` rows agree on every path.)

A path resolves member by member from the top-level object. It is absent when a member is missing. It is in doubt
when a value on the way is not an object, an object on the way repeats a key, or the value is not a string or holds a
NUL after decoding. Otherwise it is the decoded string.

## Contract

hookc is correct for a hook exactly when that hook gives one fixed reply (exit 0, stdout equal to the entry's
`skip_stdout`, empty by default, and empty stderr) on every payload that matches none of its configured triggers.
Under that contract, running a payload through hookc gives the same exit code, stdout and stderr as running it
through the real hook directly. What the runtime does with that reply does not enter: hookc reproduces the hook's
bytes, so a hook that answers `{"decision":"allow"}` to calls it ignores keeps doing so.

## Hook line

```
hookc <name> -- <real hook command words...>
```

This is the command string in the runtime's hook config. The real command lives on the command line, not in the
config, so hookc can always reach it: a missing or broken `hookc.toml` still runs the real hook. The runtimes with
rows run the command string through a shell (`sh -c` or `bash -c`); the shell expands the real command's words before
hookc sees them, so a simple command keeps its meaning. A command with shell control operators (`| & ; < > ( )`,
backticks, `$(`, newlines, a leading `VAR=value` assignment, or a leading shell keyword or builtin such as `cd`) is wrapped as
`sh -c '<command>'` by `hookc init`.

## Config: hookc.toml

Path: `-c <path>` before the name, else `$HOOKC_CONFIG`, else the first of these that exists:
`$XDG_CONFIG_HOME/hookc/hookc.toml` (`$HOME/.config/hookc/hookc.toml` when `XDG_CONFIG_HOME` is unset or not
absolute) and `$HOME/.claude/hookc.toml` (the v0.2 location). When neither exists, the first: missing, so step 3
runs the hook.

```toml
[guard]                     # entry name, matched against <name>
runtime = "claude-code"     # optional: claude-code, codex, gemini-cli, cursor, antigravity; else detected
event = "pre-tool"          # optional: a kind (pre-tool, post-tool, prompt) or a native event name
tools = ["Bash"]            # optional, non-empty: tool names; an event naming another tool is skipped
field = "command"           # command | file_path | prompt
contains = ["rm ", "git push"]   # substring triggers
regex = ["^sudo[[:space:]]"]     # POSIX extended regex triggers
skip_stdout = ""            # optional: the stdout of a skip, the hook's reply to calls it ignores
```

- `event` set to a kind requires the event's kind; set to a native event name (of any runtime, or of `runtime` when
  set) it requires that exact name. A v0.2 entry (`event = "PreToolUse"`, no `runtime`) keeps its meaning.
- An entry needs `field` and at least one non-empty string in `contains` or `regex`. An entry whose trigger lists
  are both empty or absent is invalid, so (by step 3) its hook always runs until triggers are added; `hookc check`
  reports it. `tools`, when present, needs at least one non-empty name: `tools = []` would skip every tool call, so
  it makes the config invalid.
- A `regex` matches when it matches under either reading: whole string (`^` and `$` at the ends, `.` and `[^x]`
  cross newlines) or per line (`REG_NEWLINE`: `^` and `$` also at each newline). `^sudo[[:space:]]` matches
  `true\nsudo rm -rf /`. A regexec error (out of memory included) runs the hook.
- TOML subset: `[name]` tables (bare or quoted names), `key = "basic"` or `'literal'` strings, arrays of strings
  (multi-line, trailing comma), `#` comments. Anything else, an unknown key or runtime, a duplicate key or table,
  or a regex that does not compile makes the whole config invalid, as does a file over 1 MiB.

## Decision order (run mode)

Each step either decides or passes to the next. "Run" means exec the real hook; "skip" means write the entry's
`skip_stdout` to stdout and exit 0.

1. stdin larger than 4 MiB: run.
2. stdin is not valid UTF-8, not strict RFC 8259 JSON, its top level is not an object or repeats a key, it nests
   deeper than 64, or a string holds a lone UTF-16 surrogate: run.
3. config missing, unreadable or invalid, or no entry for `<name>`: run.
4. The event is unknown (Events and runtimes), or the entry's `event` is set and does not hold for it: run.
5. The row names a tool and the entry sets `tools`: the tool path absent or in doubt: run; the tool not in
   `tools`: skip. A row that names no tool (a prompt event, Cursor's `beforeShellExecution`) skips this step.
6. The row has no path for the entry's field, any of its paths is in doubt, or none is present: run.
7. Any `contains` substring occurs in a present field value, or any `regex` matches one: run. Otherwise skip.

Apart from a skip's `skip_stdout`, hookc never writes to stdout or stderr in run mode, so its own output can never
differ from the real hook's.

## Exec and stdin passthrough

- argv after `--` goes to `execvp`. Nothing after `--`, or no `--`: usage on stderr, exit 1 (there is no hook to run).
- stdin bytes are handed over through a pipe. The parent writes what fits without blocking (O_NONBLOCK); a forked
  writer child writes the rest, then copies any stdin hookc did not read (the tail of an oversized payload), so the
  real hook reads byte-identical input in every case. SIGCHLD is the default disposition across that fork, so a
  caller that ignores SIGCHLD cannot make the writer's status unreadable; the hook gets the caller's disposition.
- `execvp` failure: message on stderr, exit 127 when the command is not found and 126 otherwise, as a shell would.

## Other modes

- Hook configs: the files and layout each runtime reads its hooks from (`docs/RUNTIMES.md`), in this order:
  `claude-code`: `$CLAUDE_CONFIG_DIR/settings.json` (else `~/.claude/settings.json`), `.claude/settings.json`,
  `.claude/settings.local.json`; `codex`: `$CODEX_HOME/hooks.json` (else `~/.codex/hooks.json`),
  `.codex/hooks.json`; `gemini-cli`: `~/.gemini/settings.json`, `.gemini/settings.json`; `cursor`:
  `~/.cursor/hooks.json`, `.cursor/hooks.json`; `antigravity`: `~/.gemini/config/hooks.json`, `.agents/hooks.json`.
  Layouts: grouped (`hooks.<event>[].{matcher, hooks[].{type, command, timeout}}`: claude-code, codex, gemini-cli;
  a handler without `type` counts as a command), flat (`hooks.<event>[].{command, matcher, timeout}`: cursor) and
  named (`<hook name>.<event>[]`, each element a grouped `{matcher, hooks[]}` or a flat handler: antigravity).
  Only command handlers with a non-empty `command` string are read; a named antigravity hook with `"enabled": false`
  is skipped, as Antigravity skips it. A file that is not JSON, or is over 4 MiB, is skipped with a note on stderr.
- `hookc init [--runtime R] [-c path]`: reads every runtime's hook configs (or R's), writes a starter `hookc.toml`
  (refuses to overwrite), one entry per distinct (runtime, event, matcher, command) for hooks on events that have a
  row and are not already gated by hookc, with empty triggers. It prints, per hook, the command line to change by
  hand (`-` old, `+` new). It never writes a runtime's config. Settings text in its comments has every control
  byte written as a space, so no settings value can start a line of the written config.
- Entry names: the last word of the command holding a `/` or `.` (else the last word), its directory and extension
  removed, each run of characters outside `[A-Za-z0-9_-]` turned into one `_` (none added at the start, trailing `_` dropped; `hook` if nothing is left); a name already taken by an earlier hook gets
  `-2`, `-3`, ... in reading order. A command already of the form `hookc [-c path] <name> -- ...` keeps `<name>`.
- Starter values: `runtime` and `event` from the hook config. `tools` lists the matcher's names when the row names a
  tool and the matcher is a plain list such as `Bash` or `Write|Edit`; it is left out for an empty, `*` or regex
  matcher. `field` is `prompt` for a prompt event; for a row without a tool, the one field it has a path for; else
  `file_path` when every listed tool is one of the runtime's file tools (`claude-code`: Edit, Write, MultiEdit,
  Read, NotebookEdit; `gemini-cli`: read_file, write_file, replace; `antigravity`: view_file), and `command`
  otherwise.
- `hookc check [-c path]`: validates the config; exit 1 with the first error, so a typo does not stay hidden behind
  fail-open slowness.

## hook-bench

- Reads the same hook configs. Built-in samples, per runtime, are everyday calls a guard should let through, built
  from its rows: a shell command (`ls -la`, `git status`), a file read and an edit where the runtime's file tools
  are known, a shell command after it ran, and a prompt. A sample is selected by the hook's event, and by its matcher
  where the runtime applies one: a tool sample's tool name must match the whole matcher (POSIX extended regex,
  anchored), and a `beforeShellExecution` sample's command must contain a match. Prompt events and file events
  without a tool ignore the matcher, as the runtimes do. An empty or `*` matcher selects all; a matcher that is not a
  valid regex selects an equal tool name or a command containing it. For each hook and each sample of its runtime
  it selects, hook-bench spawns `/bin/sh -c <command>` once untimed (the warm-up), then N times (`-n`, default 20)
  with the payload on stdin. It prints one p50 and p95 per hook (nearest rank), over the timed runs of all the
  samples it selected.
- Vacuous-truth guard: a hook that exits non-zero, times out (settings `timeout`, default 10 s) or is killed on a
  sample is reported REFUSED with the reason, not timed, and hook-bench exits 1.
- `--wrap`: also times the hook through hookc (`hookc <name> -- <command>`, the name derived as `hookc init` does;
  an already wrapped hook is compared against its inner command). Every wrapped run must give byte-identical stdout,
  stderr and exit code to the direct run on the same payload; any difference is reported MISMATCH and hook-bench
  exits 1.
- `--payload FILE` adds a recorded payload of your own, up to 128; a 129th is a usage error (exit 2).

## Compactor: hookc compact

```
cmd 2>&1 | hookc compact [--mode auto|pytest|cargo|jest|make|diff]     # filter: stdin to stdout
hookc compact --hook [--mode M]                                         # post-tool hook
```

The compactor removes only two kinds of line: copies of an identical line, and pass-shaped lines of a known tool
(`Compiling x`, `test a ... ok`, `t.py::t PASSED`). Every removal is counted in a marker line. A line holding a guard
word or a `file:line` location is never removed unless it is an identical copy of a line that stays. It reads no
model, no network and no config.

### Fail-open

- Filter: stdin over 4 MiB (4,194,304 bytes), not valid UTF-8 (the gate's UTF-8 rule, C16), or holding a NUL byte is
  copied to stdout byte for byte, the bytes past 4 MiB included. Exit 0; exit 1 only when stdout cannot be written.
- Hook: only a runtime whose post-tool hook can replace the output the model sees has a reply form; of the runtimes
  with rows, that is `claude-code` alone (`docs/RUNTIMES.md`: Codex rejects replacement and sends the output as a
  string, Gemini CLI can only swap in a deny reason, Cursor replaces MCP output only, Antigravity never shows the
  hook the output). The form: event member `hook_event_name` equal to `PostToolUse`, `tool_name` equal to `Bash`,
  output at `tool_response`. Anything else, including a payload that is not strict JSON (the gate's step 2 rules)
  or whose `tool_response` is not an object with no repeated key holding a `stdout` or `stderr` string, prints
  nothing and exits 0, so the model sees the original output. A string holding a NUL is left as it is. When
  compaction changes neither string, nothing is printed. Otherwise hookc prints
  `{"hookSpecificOutput":{"hookEventName":"PostToolUse","updatedToolOutput":R}}` and a newline, where R is
  `tool_response` re-emitted with every member in its original order and only `stdout` and `stderr` replaced by
  their compacted text. Keeping R's shape matters: a replacement that does not match the tool's output shape is
  ignored. The hook always exits 0, so it can never block. The filter form serves every runtime: a hook or wrapper
  script can pipe a command's output through it.
- Arguments: an unknown argument or mode prints usage on stderr; the filter then copies stdin to stdout unchanged and
  exits 2, so a typo never swallows output; with `--hook` it prints nothing and exits 0.

### Steps (filter and hook alike)

1. Escapes. Remove each well-formed ECMA-48 escape sequence: CSI `ESC [` (parameter bytes 0x30 to 0x3F, then
   intermediate bytes 0x20 to 0x2F, then one final byte 0x40 to 0x7E); OSC `ESC ]` up to and including BEL (0x07) or
   `ESC \`; and any other `ESC`, intermediate bytes 0x20 to 0x2F, then one final byte 0x30 to 0x7E. `ESC [` is only
   ever read as CSI and `ESC ]` only as OSC. An `ESC` that starts no well-formed sequence is kept, with what follows it.
2. Lines. Split on `\n`; text after the last `\n` is a final line without a terminator, and the output keeps that
   property. Split each line on `\r` and drop empty pieces. One piece left: that piece is the line. More: keep the
   last piece and, before it in order, each earlier piece holding a guard word, each as its own line. No piece left:
   an empty line. (A terminal overwrites earlier pieces; a failure printed before a progress redraw still survives.)
3. Generated diffs (modes auto and diff). A line starting `diff --git ` opens a section that runs to the next such
   line or the end. The section's path is the text after the last ` b/` of that line. When the path's last component
   is a lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lock`,
   `Cargo.lock`, `poetry.lock`, `Pipfile.lock`, `uv.lock`, `go.sum`, `Gemfile.lock`, `composer.lock`, `flake.lock`)
   or the path ends in `.min.js`, `.min.css` or `.map`, every line after the section's first line starting `+++ `
   (the hunks) is replaced by one marker `[... N lines of generated diff collapsed (+A -D) ...]`, with N the lines
   replaced, A those starting `+`, D those starting `-`. Only when N >= 4; the header lines stay. Guard words do not
   apply inside such hunks: their lines are file content, not tool output.
4. Keys. Each remaining line gets a key. The first noise class in table order that is enabled by the mode and
   matches the line decides: the line gets the class as key unless it holds a guard word (under that class's rule).
   Any other line, and every step 3 marker, gets its own exact text as key; a class key never equals a text key.
5. Runs. A maximal run of consecutive lines with the same key, of length n >= 4, becomes its first line, the marker
   `[... n-2 similar lines collapsed ...]` and its last line, when the marker (plus its `\n`) is shorter in bytes
   than the n-2 lines it replaces (each plus its `\n`). Every other line is printed as it is.

Guard words, matched as ASCII case-insensitive substrings: `error`, `fail`, `fatal`, `panic`, `exception`,
`traceback`, `assert`, `abort`, `warn`, `denied`, `refused`, `not found`, `no such`, `cannot`, `can't`, `unable`,
`invalid`, `undefined`, `unexpected`, `segmentation`, `core dumped`, `killed`, `signal`, `timeout`, `timed out`,
`exit`, `expected`, `mismatch`, `conflict`, `deprecat`, `critical`, `missing`, `broken`, `leak`, `overflow`,
`violation`, and the marks `✗` `✕` `✘` `×` `❌`. A line also holds a guard word when it holds a location: a `:`
followed by a digit, where the run of bytes other than space and tab ending just before the `:` holds a `.` or `/`
(`src/main.rs:12:5`, `x.py:3`). For class `compile-cmd` only, each word (a run of bytes other than space and tab) starting with `-`, a compiler
flag such as `-Werror`, reads as spaces when looking for guard words.

Noise classes (`t` is the line without leading spaces and tabs; a progress mark is one or more spaces, `[`, zero or
more spaces, 1 to 3 digits and `%]` at the end of the line):

| Class | Modes | Line |
| --- | --- | --- |
| `cargo-progress` | cargo | `t` starts with `Compiling `, `Checking `, `Downloaded `, `Downloading `, `Fresh `, `Updating `, `Locking `, `Adding `, `Blocking `, `Building ` or `Documenting ` |
| `cargo-test-ok` | cargo | the line starts with `test ` and ends with ` ... ok` |
| `pytest-pass` | pytest | holds `::` and, without a trailing progress mark, ends with ` PASSED` |
| `pytest-progress` | pytest | `t` is a word (no space or tab), one or more spaces, one or more of `.` and `s`, then an optional progress mark and nothing else |
| `pip-progress` | pytest | `t` starts with `Collecting `, `Downloading `, `Using cached `, `Requirement already satisfied: ` or `Installing collected packages: ` |
| `jest-pass` | jest | `t` starts with `✓ ` or `√ `, or with `PASS ` |
| `npm-noise` | jest | the line starts with `npm http `, `npm timing `, `npm sill `, `npm verb ` or `npm info ` |
| `make-dir` | make | the line starts with `make` and holds `: Entering directory ` or `: Leaving directory ` |
| `make-quiet` | make | `t` starts with `CC `, `CXX `, `LD `, `AR `, `AS `, `GEN `, `CCLD `, `CXXLD `, `INSTALL `, `RANLIB `, `HOSTCC ` or `LINK ` |
| `compile-cmd` | make | `t` starts with `cc `, `gcc `, `clang `, `c++ `, `g++ ` or `clang++ ` and holds ` -c ` or ` -o ` |

Mode `auto` enables every class and step 3; `pytest`, `cargo`, `jest` and `make` enable their own classes and not
step 3; `diff` enables step 3 and no class. Steps 1, 2, 4 and 5 run in every mode, so identical copies collapse in
every mode.

What this guarantees: outside generated-diff hunks, every line of the input (after step 1, and every `\r` piece)
that holds a guard word or a location appears in the output verbatim, judged for a `compile-cmd` line with its flags
read as spaces; every removed line is an identical copy of a line that stays, a guard-free pass-shaped line, or a
`\r` piece a later piece overwrote, and every removed line is counted in a marker except those overwritten pieces.

## Prefix audit: hookc prefix-audit

```
hookc prefix-audit [--json] [--pricing anthropic|openai|gemini] [--read R --write W] FILE   # FILE or - for stdin
hookc prefix-audit --check FILE                                                              # as a hook
```

Providers reuse a cached prompt only up to the first byte that differs from an earlier request: tools, then system,
then messages, in order. One volatile byte near the top re-bills everything after it on every turn. The audit finds
those bytes. It makes no API call.

The input is a trace when its first line (the bytes before the first `\n`) is strict JSON (the gate's step 2 rules)
holding a request's messages array, and an instruction file otherwise. A request's messages value is its `messages`
member when present, else `contents`, and must appear once; its system value is `system` when present, else
`systemInstruction`.

### Instruction files (CLAUDE.md, AGENTS.md, system prompt templates, hook output)

The whole file sits in the cached prefix, so a volatile span at byte k leaves at most k bytes reusable. The file must
be valid UTF-8 without NUL and at most 4 MiB, else the audit refuses (exit 2). Patterns, ASCII, each reported with
kind, line, column (1-based, bytes), byte offset and text, scanning left to right and resuming after each match:

| Kind | Pattern |
| --- | --- |
| `timestamp` | `DDDD-DD-DDTDD:DD` not preceded by a digit, with `:DD` seconds when present; or `DD:DD:DD` not touching another digit (a clock time with seconds) |
| `uuid` | 8-4-4-4-12 hex digits (either case), not touching another letter or digit |
| `epoch` | 10 or 13 digits, not touching another digit, whose first two digits are 15 to 20 (Unix seconds or milliseconds, 2017 to 2033) |
| `pid` | `pid` (any case) not preceded by a letter, then up to 2 of ` `, `:`, `=`, `#`, then 2 or more digits |
| `tmp-path` | `/tmp/` or `/var/tmp/` followed by a path (up to whitespace, `'`, `"`, `)` or backtick) holding a run of 6 or more letters and digits with at least one of each |
| `git-status` | a line starting with a `git status --porcelain` code (`?? `, ` M `, `M  `, `MM `, `A  `, `AM `, ` D `, `D  `, `R  `, `UU `) followed by a byte that is not ASCII whitespace |

`D` is an ASCII digit; "touching" means the byte just before or just after. At each byte the kinds are tried in
table order (the ISO form of `timestamp` before the clock form), the first match is reported and the scan resumes
after it; `git-status` is tried only at the start of a line and its text runs to the end of that line. `epoch` takes
a whole digit run of exactly 10 or 13 digits; `tmp-path` text is the whole path. Dates alone are not reported: a dated note in an instruction file is usually written by hand
and stable. `stable_prefix_bytes` is the offset of the first span, or the file size when there is none.

### Traces (a request sequence)

One API request body per line (JSONL), as an API proxy logs it: Anthropic Messages (`tools`, `system`,
`messages`), OpenAI Chat (`tools`, `messages`) or Gemini (`tools`, `systemInstruction`, `contents`), each with an
optional `model` (a string, compared byte for byte, a NUL included; any other value counts as absent). An agent's session transcript does not hold the system prompt or tools, so it is not a trace.
Every non-empty line (empty: no bytes) must be a strict-JSON object with no repeated top-level key whose messages
value is an array (tools an array and the system value a string, array or object, when present), at most 64 MiB,
else the audit refuses (exit 2) naming the line: no numbers from part of a file.

Each request i becomes a byte string c_i: each tool, then the system value, then each message, every segment emitted
as compact JSON (members in their original order, strings re-escaped one way: `\"`, `\\`, `\b \f \n \r \t`,
`\u00XX` with lower-case hex for other control bytes, everything else raw UTF-8; numbers as written) and followed by
`\n`. Members named `cache_control` are left out at any depth: moving a cache breakpoint does not change the cached
prompt. For each i >= 1:

- `L_i` = the length of the longest common prefix of c_{i-1} and c_i, or 0 when both name a `model` and they differ.
- `I_i` = min(|c_{i-1}|, |c_i|), the reuse an append-only sequence would get. `L_0` = `I_0` = 0.
- An invalidation is a turn with `L_i < I_i`; `lost_i = I_i - L_i`. It is reported with `turn` = i + 1 (requests
  count from 1 in file order, empty lines skipped), `offset` = L_i, and `segment`, the label of the segment of c_i
  holding byte L_i: `tools[j]`, `system` or `messages[k]` (0-based, whatever the input's key names).
- Cause: `model-change` when the models differ; else, when the segment holding byte L_i in c_i or in c_{i-1} is a
  tool, `tool-reorder` if both requests hold the same tool strings as a multiset in a different order and
  `tool-change` otherwise; else `system-edit` when either of those segments is the system value; else
  `history-edit`.
- `volatile`: scan all of c_i, then all of c_{i-1}, with the instruction-file scanner; the kind of the first match
  (c_i first, then scan order) with start <= L_i < end, or null.

Cost, in units of one uncached input token, with r the price of a cache read and w the price of an uncached token
(it is written to the cache) relative to the base input price:

```
actual = sum_i ( r * L_i + w * (|c_i| - L_i) )
ideal  = sum_i ( r * I_i + w * (|c_i| - I_i) )
cost_multiplier = actual / ideal          reuse = sum L_i / sum I_i  (null when sum I_i = 0)
```

Bytes stand in for tokens (`token_proxy` = bytes / 4); both ratios are independent of that constant. Presets, as the
providers published them in December 2026: `anthropic` r = 0.10, w = 1.25 (5-minute cache write; some newer models
bill hits lower, pass `--read`); `openai` r = 0.10, w = 1.00 (GPT-5 family, automatic caching); `gemini` r = 0.10,
w = 1.00 (implicit caching, Gemini 2.5 and later). The model is an upper bound on reuse: real caches also need a
minimum length (about 1,024 tokens) and reuse in blocks.

### Output and exit

- Text: a summary line and one line per finding or invalidation.
- `--json`, instruction file: `{"mode":"text","bytes","stable_prefix_bytes","findings":[{"kind","line","col",
  "offset","text"}]}`. Trace: `{"mode":"trace","requests","invalidations":[{"turn","offset","segment","cause",
  "volatile","lost_bytes"}],"bytes_total","hit_bytes","ideal_hit_bytes","uncached_bytes","ideal_uncached_bytes",
  "reuse","cost_multiplier","pricing":{"name","read","write"}}` with byte sums over all requests
  (`uncached` = sum of |c_i| - L_i, `ideal_uncached` = sum of |c_i| - I_i). `cost_multiplier` is null when ideal is 0.
  `--read` and `--write` (numbers, read >= 0, write > 0) replace the preset and name the pricing `custom`; a value
  not given comes from `anthropic`; they cannot be combined with `--pricing`.
- Exit 0 clean, 1 findings or invalidations, 2 could not audit (unreadable, refused input, bad arguments): a refusal is
  never a clean report.
- `--check FILE`: for a session-start or pre-tool hook. Findings: the summary line on stderr, exit 1 (a
  non-blocking error in the runtimes with rows, shown and continued past). Clean, unreadable or refused: exit 0
  with nothing on stdout. Never exit 2, which these runtimes read as a block.

## Benchmarks (`make bench`)

`benchmarks/run.py` writes `benchmarks/results-<os>.json` and `benchmarks/results-<os>.md` from one run. Inputs are
generated by `benchmarks/gen.py` from a fixed seed with its own PRNG, so every byte count, reduction and recall figure
is identical on every machine; latencies are measured.

- Table 1, dispatch: the same no-match pre-tool shell-command guard as a Python, Node and Bash hook, and hookc in
  front of the Python one, on a Claude Code payload (the suite holds the T5 bound on every runtime's no-match shell
  payload; no per-runtime figures are reported): p50, p95, p99 wall time and peak RSS over N runs, speedup = interpreter p50 / hookc p50.
- Table 2, compactor: per log family (pytest, cargo, jest, make, git diff) bytes in and out, reduction, p50 and p95
  latency, and diagnostic recall: the share of the generator's planted failure lines found verbatim in the output.
  Plus a 1 MiB log, and an adversarial suite of 5,000-line logs each burying one failure line among noise lines at
  line 3,000.
- Table 3, prefix audit: four traces of the same session (stable prefix, timestamp in the system prompt, tool list
  reordered per turn, instruction text prepended to the first message per turn): reuse, uncached bytes and cost
  multiplier under each preset, and audit latency.

## Test plan (what decides done)

- T1 differential: >= 200 synthetic payloads x every reference hook, direct vs through hookc: identical exit code,
  stdout, stderr.
- T2 fail-open: malformed JSON, oversized stdin, unknown event, missing config, corrupt config, missing entry, bad
  regex: the real hook runs every time, and receives byte-identical stdin.
- T3 vacuous-truth sentinel: each reference hook writes a sentinel when it runs; for every payload and hook the
  sentinel exists exactly when an independent Python model of the decision order says "run", and at least 60
  payload-hook pairs must be "run".
- T4 mutation: >= 10 mutants over trigger matching, fail-open, stdin passthrough and hook-bench rejection; each must
  make `make test` fail.
- T5 latency: hook-bench p50 through hookc for a no-match Bash call < 10 ms, and hookc p50 < 10 ms on each runtime's
  no-match shell payload.
- T6 build: `-Wall -Wextra -Werror` clean; the full suite passes under ASan + UBSan.
- T7 compactor differential: `test/compact_oracle.py`, an independent Python model of the compactor steps, gives
  byte-identical output to `hookc compact` on every generated log and every adversarial case, in every mode.
- T8 compactor recall: on the generated families and the buried-failure suite, every planted failure line is in the
  output verbatim, and the run removes at least one line (a vacuous-truth guard: recall on an untouched log proves
  nothing).
- T9 compactor fail-open: over 4 MiB, invalid UTF-8 and NUL input come out byte-identical; malformed, oversized,
  non-PostToolUse, non-Bash, other-runtime, duplicate-key and NUL-string hook payloads print nothing and exit 0; a compacted hook
  reply keeps every member of `tool_response` in order.
- T10 prefix-audit differential: `test/audit_oracle.py`, an independent Python model, gives the same findings and
  the same trace numbers (exact integers, ratios to 1e-9) as `hookc prefix-audit --json` on every fixture.
- T11 prefix-audit controls: a stable trace reports no invalidation and reuse 1; each antipattern trace reports its
  cause at its offset; refused input exits 2, never 0; `--check` exits 0 on unreadable input.
- T12 compatibility: every v0.1 test passes unchanged, and an entry named `compact` or `prefix-audit` still gates.
- T13 mutation: at least 12 more mutants over guard words, escapes, `\r` pieces, runs, fail-open, hook shape,
  pattern detection, LCP and the cost formula; every mutant must fail the suite.
- T14 latency: `hookc compact` p50 < 5 ms on each generated family and < 15 ms on the 1 MiB log; `prefix-audit --check`
  p50 < 5 ms on each instruction file (the hook path); trace audit p50 < 25 ms per MiB of trace (its cost grows with
  the trace).
- T15 runtime differential: a golden fixture per runtime with rows (payloads in that runtime's documented shape, and
  reference hooks reading that shape, one with a non-empty `skip_stdout`): every payload x hook, direct vs through
  hookc with `runtime` set and with it detected, gives identical exit code, stdout and stderr, and the sentinel
  agrees with the oracle, which reads the same row table restated in Python.
- T16 detection: a payload no row matches, rows that disagree, a `runtime` that does not match the payload, a
  payload holding both event members, an absent or in-doubt path among two, and a kind or native `event` that does
  not hold all run the hook.
- T17 mutation: mutants over row matching, the agreement check, multi-path resolution, the tool step for rows
  without a tool, `skip_stdout` and the config path fallback; every mutant must fail the suite.

## Cuts

No rule language beyond substring and POSIX ERE, no Windows, no automatic edits of a runtime's hook config, no
events beyond the rows above (others always run the real hook), no in-process plugin ports for OpenCode or Pi (no
spawn cost to remove), and no per-runtime allow reply: a skip writes the hook's own `skip_stdout`. The compactor has no config, no model and no summarizing: it removes copies and pass-shaped
lines and nothing else. The prefix audit reads request logs; it does not capture them, count real tokens or call a
provider.
