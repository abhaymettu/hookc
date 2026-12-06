# Claims

Every claim `DESIGN.md` and `README.md` make, one per line, as a reader from another model family froze them before
review. Each check in `test/` names the claims it
tests; a claim no test can decide has a manual line below saying how it is held.

190 claims, 178 tested, 12 manual.

## Claims

C1 [parameter] hookc is one C99 binary using libc only. | source: DESIGN.md, hookc design | wrong if: the gate, compactor or prefix audit requires a non-libc library, another runtime, or a separate hookc implementation binary.

C2 [procedure] Run mode reads the hook event JSON on stdin, decides whether the hook could act on it, and either skips by exiting 0 after writing the entry's skip_stdout or execs the real hook with byte-identical stdin, leaving the real hook unchanged. | source: DESIGN.md, hookc design | wrong if: a payload that should skip is execed, a payload that should run is not execed, skip output differs from skip_stdout, or the real hook receives altered stdin.

C3 [procedure] Subcommand dispatch treats init, check, compact and prefix-audit as subcommands only when no argument is exactly `--`; a run-mode line containing `--` still gates its hook even when the entry is named compact or prefix-audit. | source: DESIGN.md, hookc design | wrong if: an entry named compact or prefix-audit is interpreted as a subcommand despite `--`, or a subcommand invocation without `--` is treated as run mode.

C4 [procedure] Every feature reads one neutral event with kind pre-tool, post-tool or prompt, optional tool name, and fields command, file_path and prompt; each runtime adapter is data in one row per runtime and native event holding the event member, native event name, kind, tool path and zero, one or two dotted paths for each field. | source: DESIGN.md, Events and runtimes | wrong if: event normalization is hard-coded outside the row table, a row lacks any of those data items, or a dotted path is interpreted other than member by member from the top-level object.

C5 [data] Claude Code and Codex rows use event member `hook_event_name`; `PreToolUse` is pre-tool and `PostToolUse` is post-tool, with tool path `tool_name`, command path `tool_input.command` and file path `tool_input.file_path`. | source: DESIGN.md, Events and runtimes | wrong if: either runtime's tool-event row uses another event member, kind, tool path, command path or file path.

C6 [data] Claude Code and Codex rows treat `UserPromptSubmit` as a prompt event whose prompt path is `prompt` and whose tool, command and file-path paths are absent. | source: DESIGN.md, Events and runtimes | wrong if: `UserPromptSubmit` is treated as a tool event or its prompt is read from another path.

C7 [data] Gemini CLI rows use event member `hook_event_name`; `BeforeTool` is pre-tool and `AfterTool` is post-tool, with tool path `tool_name`, command path `tool_input.command` and file path `tool_input.file_path`. | source: DESIGN.md, Events and runtimes | wrong if: either Gemini tool-event row uses another event member, kind, tool path, command path or file path.

C8 [data] Gemini CLI treats `BeforeAgent` as a prompt event whose prompt path is `prompt` and whose tool, command and file-path paths are absent. | source: DESIGN.md, Events and runtimes | wrong if: `BeforeAgent` is treated as a tool event or its prompt is read from another path.

C9 [data] Cursor rows use event member `hook_event_name`; `preToolUse` is pre-tool and `postToolUse` is post-tool, with tool path `tool_name`, command path `tool_input.command` and no file-path or prompt path. | source: DESIGN.md, Events and runtimes | wrong if: Cursor tool events are given a file-path path or their tool or command paths differ.

C10 [data] Cursor `beforeShellExecution` is a pre-tool row with no tool path, command path `command`, and no file-path or prompt path. | source: DESIGN.md, Events and runtimes | wrong if: the event is given a tool path or its command is read from `tool_input.command` instead of `command`.

C11 [data] Cursor `beforeReadFile` is pre-tool and `afterFileEdit` is post-tool; both have no tool path, file path `file_path`, and no command or prompt path. | source: DESIGN.md, Events and runtimes | wrong if: either event is given a tool path or its file path is read from another member.

C12 [data] Cursor `beforeSubmitPrompt` is a prompt event whose prompt path is `prompt` and whose tool, command and file-path paths are absent. | source: DESIGN.md, Events and runtimes | wrong if: the event is treated as a tool event or its prompt is read from another path.

C13 [data] Antigravity rows use event member `hookEventName`; `PreToolUse` is pre-tool and `PostToolUse` is post-tool, with tool path `toolCall.name`, command path `toolCall.args.CommandLine`, and file paths `toolCall.args.TargetFile` and `toolCall.args.AbsolutePath`. | source: DESIGN.md, Events and runtimes | wrong if: the event member is `hook_event_name`, either kind is wrong, or one of the two documented file paths is omitted or replaced.

C14 [data] Antigravity `PreInvocation` is a prompt event whose prompt path is `lastUserInput` and whose tool, command and file-path paths are absent. | source: DESIGN.md, Events and runtimes | wrong if: `PreInvocation` is treated as a tool event or the prompt is read from another member.

C15 [forbidden] OpenCode and Pi themselves have no runtime rows because their hooks are in-process plugins or extensions with no per-call process startup cost to remove. | source: DESIGN.md, Events and runtimes | wrong if: hookc adds native OpenCode or Pi rows as though those runtimes spawn hook processes.

C16 [data] Pi is gated through the third-party pi-hooks shim using Claude Code-shaped payloads, while Pi itself has no runtime row. | source: README.md, Runtimes; DESIGN.md, Events and runtimes | wrong if: hookc adds a native Pi row or does not treat the shim's Claude Code-shaped payloads as Claude-shaped events.

C17 [data] Codex never sends `tool_input.file_path`; its file edits are `apply_patch` with the whole patch in `tool_input.command`, so after any tool filter passes, an entry on file_path runs its hook under Codex because no file path is present. | source: DESIGN.md, Events and runtimes; DESIGN.md, Decision order (run mode) | wrong if: Codex apply_patch payloads are treated as carrying file_path or their patch text is not treated as command text.

C18 [procedure] A row matches only when the payload member named by the row's event member is a string equal to the row's native event; an entry with runtime set considers only that runtime's rows, otherwise every row. | source: DESIGN.md, Events and runtimes | wrong if: a non-string or unequal event member matches, rows from other runtimes are considered when runtime is set, or detection does not consider every row when runtime is unset.

C19 [procedure] When no row matches the event is unknown; when more than one row matches they must agree on kind, tool path and the paths of the entry's field, otherwise the event is unknown. | source: DESIGN.md, Events and runtimes | wrong if: a no-match event is classified, or disagreeing rows are used instead of making the event unknown.

C20 [procedure] A dotted path resolves member by member from the top-level object; it is absent when a member is missing, in doubt when a value on the way is not an object, an object on the way repeats a key, or the value is not a string or decodes to a string containing NUL, and otherwise it is the decoded string. | source: DESIGN.md, Events and runtimes | wrong if: missing and in-doubt paths are conflated, repeated keys or non-objects on the path are accepted, non-strings are coerced, or NUL-containing strings are accepted.

C21 [control] hookc is correct for a hook exactly when that hook gives one fixed reply, exit 0 with stdout equal to the entry's skip_stdout and empty stderr, on every payload matching none of its configured triggers. | source: DESIGN.md, Contract | wrong if: correctness is assumed for a hook whose ignored-call reply varies, has a nonzero exit, differs from skip_stdout, or writes stderr.

C22 [control] Under the fixed-reply contract, running a payload through hookc gives the same exit code, stdout and stderr as running it through the real hook directly, regardless of how the runtime interprets that reply. | source: DESIGN.md, Contract | wrong if: any covered payload produces different exit status or bytes in either output stream when routed through hookc.

C23 [procedure] The hook line has the form `hookc <name> -- <real hook command words...>` and the real command lives on the command line rather than in hookc.toml, so a missing or broken config still runs the real hook. | source: DESIGN.md, Hook line | wrong if: the real command is required in config, or a broken or missing config prevents hookc from reaching the command after `--`.

C24 [procedure] `hookc init` wraps as `sh -c '<command>'` a command containing shell control operators `| & ; < > ( )`, backticks, `$(`, newlines, a leading `VAR=value` assignment, or a leading shell keyword or builtin such as `cd`. | source: DESIGN.md, Hook line | wrong if: any listed shell construct is left unwrapped, the wrapper form differs, or a simple command is wrapped in a way that changes its meaning.

C25 [procedure] The config path is `-c <path>` before the name, else `$HOOKC_CONFIG`, else the first existing file among `$XDG_CONFIG_HOME/hookc/hookc.toml` with `$HOME/.config/hookc/hookc.toml` substituted when XDG_CONFIG_HOME is unset or not absolute, and `$HOME/.claude/hookc.toml`; when neither exists the first path is the missing config. | source: DESIGN.md, Config: hookc.toml | wrong if: precedence differs, a non-absolute XDG_CONFIG_HOME is honored, the v0.2 location is ignored, or the fallback path choice differs.

C26 [parameter] A config entry may contain runtime, event, tools, field, contains, regex and skip_stdout with the types and meanings shown in the hookc.toml example; field is one of command, file_path or prompt. | source: DESIGN.md, Config: hookc.toml | wrong if: a documented key or value type is rejected, an undocumented field value is accepted, or skip_stdout is not the stdout written on a skip.

C27 [procedure] An event setting naming a kind requires that kind; an event setting naming a native event requires exactly that native event, of any runtime when runtime is unset or of the configured runtime when set, and v0.2 `event = "PreToolUse"` without runtime keeps that meaning. | source: DESIGN.md, Config: hookc.toml | wrong if: kind and native-event settings are conflated, native matching ignores the runtime restriction, or the v0.2 form changes meaning.

C28 [control] An entry needs field and at least one non-empty string in contains or regex; empty or absent trigger lists make the entry invalid, causing its hook always to run until triggers are added and causing `hookc check` to report it. | source: DESIGN.md, Config: hookc.toml | wrong if: a triggerless entry can skip calls, is accepted as valid by check, or invalidity does not fail open.

C29 [parameter] The TOML subset contains only bare or quoted `[name]` tables, basic or literal strings, arrays of strings including multi-line arrays with trailing commas, and `#` comments; anything else, an unknown key or runtime, a duplicate key or table, or a regex that does not compile invalidates the whole config. | source: DESIGN.md, Config: hookc.toml | wrong if: unsupported TOML is partially accepted, duplicates or unknown items affect only one entry, or an invalid regex does not invalidate the file.

C30 [procedure] In decision order, stdin larger than 4 MiB runs the real hook. | source: DESIGN.md, Decision order (run mode) | wrong if: an oversized payload is skipped or rejected before exec.

C31 [procedure] In decision order, stdin that is not valid UTF-8, not strict RFC 8259 JSON, whose top level is not an object or repeats a key, that nests deeper than 64, or that contains a string with a lone UTF-16 surrogate runs the real hook. | source: DESIGN.md, Decision order (run mode) | wrong if: any listed malformed input is skipped or causes failure rather than exec.

C32 [procedure] In decision order, missing, unreadable or invalid config, or absence of an entry for `<name>`, runs the real hook. | source: DESIGN.md, Decision order (run mode) | wrong if: any of those config states can skip a payload or prevent exec.

C33 [procedure] In decision order, an unknown event, or an event for which the entry's event setting does not hold, runs the real hook. | source: DESIGN.md, Decision order (run mode) | wrong if: an unknown or excluded event is skipped.

C34 [procedure] When the row names a tool and the entry sets tools, an absent or in-doubt tool path runs the hook, while a present tool not in tools skips; a row naming no tool skips this step. | source: DESIGN.md, Decision order (run mode) | wrong if: absent or doubtful tool data can skip, a listed tool is skipped, an unlisted tool runs, or no-tool rows are filtered by tools.

C35 [procedure] When the row has no path for the entry's field, any of its paths is in doubt, or none is present, the hook runs; otherwise trigger matching uses the present field values. | source: DESIGN.md, Decision order (run mode) | wrong if: a missing or doubtful field can skip, or present alternative paths are ignored.

C36 [procedure] If any contains substring occurs in a present field value or any regex matches one, the hook runs; otherwise hookc writes skip_stdout and exits 0. | source: DESIGN.md, Decision order (run mode) | wrong if: substring or regex semantics are reversed, only the first path is examined when several are present, or a nonmatching payload does not skip exactly as specified.

C37 [forbidden] Apart from a skip's skip_stdout, run mode writes nothing to stdout or stderr. | source: DESIGN.md, Decision order (run mode) | wrong if: diagnostics, usage text or other bytes appear on either stream during a successful gate decision.

C38 [procedure] argv after `--` goes to execvp. | source: DESIGN.md, Exec and stdin passthrough | wrong if: the command is reassembled through a shell, altered, or a different argv is execed.

C39 [procedure] With nothing after `--`, or with no `--`, run mode prints usage on stderr and exits 1 because there is no hook to run. | source: DESIGN.md, Exec and stdin passthrough | wrong if: the invocation exits 0, prints usage elsewhere, or attempts exec.

C40 [procedure] stdin bytes are handed to the real hook through a pipe: the parent writes what fits without blocking using O_NONBLOCK, a forked writer child writes the rest and then copies any unread tail of an oversized payload, so the real hook reads byte-identical input in every case. | source: DESIGN.md, Exec and stdin passthrough | wrong if: large input deadlocks, bytes beyond the initial read are dropped, ordering changes, or the hook receives altered bytes.

C41 [procedure] execvp failure prints a message on stderr and exits 127 when the command is not found and 126 otherwise, as a shell would. | source: DESIGN.md, Exec and stdin passthrough | wrong if: exec failure exits with another status, is silent, writes to stdout, or does not distinguish command-not-found from other exec failures.

C42 [data] Hook configs are read in this order: Claude Code `$CLAUDE_CONFIG_DIR/settings.json` or `~/.claude/settings.json`, `.claude/settings.json`, `.claude/settings.local.json`; Codex `$CODEX_HOME/hooks.json` or `~/.codex/hooks.json`, `.codex/hooks.json`; Gemini CLI `~/.gemini/settings.json`, `.gemini/settings.json`; Cursor `~/.cursor/hooks.json`, `.cursor/hooks.json`; Antigravity `~/.gemini/config/hooks.json`, `.agents/hooks.json`. | source: DESIGN.md, Other modes | wrong if: a file is omitted, the order differs, or environment overrides are not honored as stated.

C43 [data] Hook layouts are grouped `hooks.<event>[].{matcher, hooks[].{type, command, timeout}}` for Claude Code, Codex and Gemini CLI with a handler without type counting as a command; flat `hooks.<event>[].{command, matcher, timeout}` for Cursor; and named `<hook name>.<event>[]` for Antigravity, where each element is a grouped matcher object or a flat handler. | source: DESIGN.md, Other modes | wrong if: any layout is misparsed, typeless grouped handlers are ignored, or Antigravity grouped and flat forms are not both read.

C44 [procedure] Only command handlers with a non-empty command string are read; a hook config file that is not JSON is skipped with a note on stderr. | source: DESIGN.md, Other modes | wrong if: empty or non-command handlers create entries, invalid JSON aborts reading all files, or the skip note is missing from stderr.

C45 [procedure] `hookc init [--runtime R] [-c path]` reads every runtime's hook configs or only R's and writes a starter hookc.toml, refusing to overwrite an existing file. | source: DESIGN.md, Other modes | wrong if: runtime filtering is wrong or an existing config is overwritten.

C46 [procedure] init writes one entry per distinct tuple of runtime, event, matcher and command for hooks on events that have a row and are not already gated by hookc, with empty triggers. | source: DESIGN.md, Other modes | wrong if: duplicate tuples are repeated, rowless events or already gated hooks are included, or starter entries contain triggers.

C47 [procedure] init prints for each hook the command line to change by hand as `-` old and `+` new lines, and never writes a runtime's config. | source: DESIGN.md, Other modes | wrong if: the before-and-after lines are absent or init modifies any runtime config.

C48 [procedure] An entry name is the last command word holding `/` or `.`, else the last word, with directory and extension removed, each run of characters outside `[A-Za-z0-9_-]` turned into one `_`, none added at the start, trailing `_` dropped, or `hook` when nothing is left. | source: DESIGN.md, Other modes | wrong if: the wrong word is chosen, directory or extension text remains, disallowed characters survive or are not collapsed as specified, or an empty result is not named hook.

C49 [procedure] A generated name already taken by an earlier hook receives `-2`, `-3` and so on in reading order; a command already of the form `hookc [-c path] <name> -- ...` keeps `<name>`. | source: DESIGN.md, Other modes | wrong if: collision numbering differs or wrapping an already gated command changes its entry name.

C50 [procedure] Starter runtime and event values come from the hook config; tools lists the matcher's names when the row names a tool and the matcher is a plain list such as `Bash` or `Write|Edit`, and tools is omitted for an empty, `*` or regex matcher. | source: DESIGN.md, Other modes | wrong if: runtime or event is invented rather than copied, plain matcher names are omitted, or empty, wildcard or regex matchers produce tools.

C51 [procedure] Starter field is prompt for a prompt event; for a row without a tool it is the one field the row has a path for; otherwise it is file_path when every listed tool is one of the runtime's file tools, namely Claude Code Edit, Write, MultiEdit, Read and NotebookEdit, Gemini CLI read_file, write_file and replace, and Antigravity view_file, and command otherwise. | source: DESIGN.md, Other modes | wrong if: any of those field-selection rules or file-tool lists differs.

C52 [control] `hookc check [-c path]` validates the config and exits 1 with the first error so a typo is not hidden behind fail-open behavior. | source: DESIGN.md, Other modes | wrong if: check reports success for an invalid config, reports no specific first error, or exits 0 on error.

C53 [procedure] hook-bench reads the same hook configs as init. | source: DESIGN.md, hook-bench | wrong if: bench uses a different file set, layout interpretation or handler filtering.

C54 [data] Built-in bench samples per runtime are everyday calls a guard should let through, built from its rows: shell commands `ls -la` and `git status`, a file read and an edit where the runtime's file tools are known, a shell command after it ran, and a prompt. | source: DESIGN.md, hook-bench | wrong if: a required sample family is missing, samples are not shaped from that runtime's rows, or samples are crafted to match the guard rather than be let through.

C55 [procedure] For each hook and each sample of its runtime selected by the hook's event and matcher, hook-bench spawns `/bin/sh -c <command>` once untimed as a warm-up and then N times with the payload on stdin, N set by `-n` and defaulting to 20, and reports nearest-rank p50 and p95 wall time of the N timed runs. | source: DESIGN.md, hook-bench | wrong if: selection ignores event or matcher, the warm-up is timed or absent, the command is spawned another way, or the default or percentile method differs.

C56 [control] A hook that exits nonzero, times out using the settings timeout with default 10 seconds, or is killed on a sample is reported REFUSED with the reason, is not timed, and makes hook-bench exit 1. | source: DESIGN.md, hook-bench | wrong if: failed runs are timed as successful, the reason or REFUSED marker is absent, or bench exits 0.

C57 [procedure] With `--wrap`, hook-bench also times the hook through `hookc <name> -- <command>`, deriving the name as init does; an already wrapped hook is compared against its inner command. | source: DESIGN.md, hook-bench | wrong if: wrapping uses another command form or double-wraps an already gated hook.

C58 [control] Every wrapped bench run must give byte-identical stdout, stderr and exit code to the direct run on the same payload; any difference is reported MISMATCH and hook-bench exits 1. | source: DESIGN.md, hook-bench | wrong if: a difference in any stream or status is ignored or bench exits 0.

C59 [procedure] `--payload FILE` adds a recorded payload to the bench samples, up to 128 recorded payloads; a 129th is a usage error and exits 2. | source: DESIGN.md, hook-bench | wrong if: the option is absent, replaces all built-ins rather than adding, the file is not used as a payload, more than 128 are accepted, or a 129th does not exit 2 as a usage error.

C60 [forbidden] The compactor removes only copies of an identical line and pass-shaped lines of a known tool, counts every removal in a marker line except overwritten carriage-return pieces, never removes a line holding a guard word or file:line location unless it is an identical copy of a line that stays, and reads no model, network or config. | source: DESIGN.md, Compactor: hookc compact | wrong if: any other kind of line is removed, removals are uncounted, guarded original lines disappear, or compaction depends on a model, network or config.

C61 [procedure] In filter mode, stdin over 4,194,304 bytes, invalid UTF-8 under the gate's UTF-8 rule, or containing a NUL byte is copied to stdout byte for byte, including bytes past 4 MiB. | source: DESIGN.md, Compactor: fail-open | wrong if: any such input is compacted, truncated at 4 MiB, rejected, or altered.

C62 [procedure] Filter mode exits 0 for copied or compacted input and exits 1 only when stdout cannot be written. | source: DESIGN.md, Compactor: fail-open | wrong if: filter exits nonzero for input content or exits 0 after a stdout write failure.

C63 [data] Among runtimes with rows, only Claude Code has a post-tool output-replacement reply form for `compact --hook`; the recognized payload has event member `hook_event_name` equal to `PostToolUse`, tool_name equal to `Bash`, and output at `tool_response`. | source: DESIGN.md, Compactor: fail-open | wrong if: another runtime is given a replacement reply or the Claude Code recognition shape differs.

C64 [procedure] A hook payload that is not strict JSON under the gate's step 2 rules, is not Claude Code PostToolUse Bash, or has a tool_response that is not an object with no repeated key holding a stdout or stderr string prints nothing and exits 0. | source: DESIGN.md, Compactor: fail-open | wrong if: invalid or inapplicable hook input emits replacement JSON, exits nonzero, or blocks the tool.

C65 [vague] Claude Code Bash replacement output must match the tool's output shape, and a replacement that does not match that shape is ignored. | source: DESIGN.md, Compactor: fail-open | wrong if: the exact shape is not stated in the design; to be directly checkable it would have to enumerate the required members and types.

C66 [procedure] In hook mode a string containing NUL is left as it is, and when compaction changes neither stdout nor stderr nothing is printed. | source: DESIGN.md, Compactor: fail-open | wrong if: NUL-containing strings are rewritten or an unchanged response still emits a replacement object.

C67 [procedure] When hook compaction changes output it prints exactly `{"hookSpecificOutput":{"hookEventName":"PostToolUse","updatedToolOutput":R}}` plus a newline, where R is tool_response re-emitted with every member in original order and only stdout and stderr replaced by compacted text. | source: DESIGN.md, Compactor: fail-open | wrong if: member order changes, non-output members are altered, stdout or stderr are omitted, or extra bytes precede the JSON.

C68 [control] `compact --hook` always exits 0 so it can never block. | source: DESIGN.md, Compactor: fail-open | wrong if: any input or write-path decision produces a nonzero hook exit.

C69 [procedure] An unknown compact argument or mode prints usage on stderr; filter mode then copies stdin unchanged and exits 2, while hook mode prints nothing and exits 0. | source: DESIGN.md, Compactor: fail-open | wrong if: bad arguments are silently accepted, filter output is compacted or lost, or hook mode emits output or exits nonzero.

C70 [procedure] Compactor step 1 removes each well-formed ECMA-48 escape sequence: CSI `ESC [` with parameter bytes 0x30 to 0x3F, intermediate bytes 0x20 to 0x2F and final byte 0x40 to 0x7E; OSC `ESC ]` through BEL or `ESC \`; and any other ESC, intermediate bytes 0x20 to 0x2F and final byte 0x30 to 0x7E, with `ESC [` always CSI, `ESC ]` always OSC, and malformed ESC sequences kept with what follows. | source: DESIGN.md, Compactor: steps | wrong if: a well-formed sequence survives, byte ranges or terminator rules differ, CSI and OSC are confused, or malformed ESC text is dropped.

C71 [procedure] Compactor step 2 splits text on `\n`, treats text after the last newline as a final unterminated line, and preserves whether the output ends in a newline. | source: DESIGN.md, Compactor: steps | wrong if: a final unterminated line is lost or gains a terminator, or a terminated input loses its final newline.

C72 [procedure] Each line is split on `\r` and empty pieces dropped; one remaining piece becomes the line, several pieces keep the last piece preceded in order by each earlier piece holding a guard word as its own line, and no remaining piece becomes an empty line. | source: DESIGN.md, Compactor: steps | wrong if: overwritten guarded pieces are lost, unguarded overwritten pieces survive, order changes, or empty handling differs.

C73 [procedure] In auto and diff modes a line starting `diff --git ` opens a generated-diff section running to the next such line or end, and the section path is the text after the last ` b/` of that line. | source: DESIGN.md, Compactor: steps | wrong if: section boundaries or path extraction differ.

C74 [parameter] Generated-diff collapse applies when the path's last component is package-lock.json, npm-shrinkwrap.json, yarn.lock, pnpm-lock.yaml, bun.lock, Cargo.lock, poetry.lock, Pipfile.lock, uv.lock, go.sum, Gemfile.lock, composer.lock or flake.lock, or when the path ends in `.min.js`, `.min.css` or `.map`. | source: DESIGN.md, Compactor: steps | wrong if: any listed lockfile or suffix is missed or an unlisted file is collapsed as generated.

C75 [procedure] In a generated-diff section, every line after the section's first line starting `+++ ` is replaced by one marker `[... N lines of generated diff collapsed (+A -D) ...]`, where N is the number replaced, A count lines starting `+` and D count lines starting `-`, only when N is at least 4; header lines stay. | source: DESIGN.md, Compactor: steps | wrong if: the wrong span is replaced, the marker text or counts differ, sections under 4 lines collapse, or diff headers are removed.

C76 [procedure] Guard words do not apply inside generated-diff hunks because those lines are file content rather than tool output. | source: DESIGN.md, Compactor: steps | wrong if: guard-like text inside a collapsed generated hunk prevents collapse.

C77 [procedure] In compactor step 4 the first noise class in table order that is enabled by the mode and matches a line decides the key; the line receives that class key unless it holds a guard word under that class's rule. | source: DESIGN.md, Compactor: steps | wrong if: later classes override earlier ones, disabled classes match, or guarded lines retain class keys.

C78 [procedure] Every line not taking a noise-class key and every generated-diff marker receives its own exact text as key, and a class key never equals a text key. | source: DESIGN.md, Compactor: steps | wrong if: unrelated exact text collapses together or a class key can collide with literal line text.

C79 [procedure] A maximal run of consecutive lines with the same key and length n at least 4 becomes its first line, `[... n-2 similar lines collapsed ...]`, and its last line only when the marker plus its newline is shorter in bytes than the n-2 replaced lines each plus its newline; every other line is printed as it is. | source: DESIGN.md, Compactor: steps | wrong if: runs are non-maximal, the wrong lines remain, the byte-saving test is ignored, or non-run lines are rewritten.

C80 [parameter] Guard words are ASCII case-insensitive substrings `error`, `fail`, `fatal`, `panic`, `exception`, `traceback`, `assert`, `abort`, `warn`, `denied`, `refused`, `not found`, `no such`, `cannot`, `can't`, `unable`, `invalid`, `undefined`, `unexpected`, `segmentation`, `core dumped`, `killed`, `signal`, `timeout`, `timed out`, `exit`, `expected`, `mismatch`, `conflict`, `deprecat`, `critical`, `missing`, `broken`, `leak`, `overflow`, `violation`, and the marks `✗`, `✕`, `✘`, `×` and `❌`. | source: DESIGN.md, Compactor: guard words | wrong if: any listed word or mark is not recognized, matching is case-sensitive for ASCII words, or unlisted text becomes a guard word.

C81 [procedure] A line also holds a guard word when it contains a location: a colon followed by a digit where the run of bytes other than space or tab ending just before the colon contains `.` or `/`, as in `src/main.rs:12:5` or `x.py:3`. | source: DESIGN.md, Compactor: guard words | wrong if: documented locations are missed or non-location colon-digit text is treated as a location.

C82 [procedure] For class compile-cmd only, each word consisting of a run of bytes other than space or tab and starting with `-` reads as spaces when looking for guard words. | source: DESIGN.md, Compactor: guard words | wrong if: compiler flags such as `-Werror` make compile commands uncollapsible or this flag erasure applies outside compile-cmd.

C83 [parameter] Cargo noise classes are cargo-progress, where trimmed `t` starts with `Compiling `, `Checking `, `Downloaded `, `Downloading `, `Fresh `, `Updating `, `Locking `, `Adding `, `Blocking `, `Building ` or `Documenting `, and cargo-test-ok, where the untrimmed line starts with `test ` and ends with ` ... ok`. | source: DESIGN.md, Compactor: noise classes | wrong if: any cargo prefix, trimming rule or exact ending differs.

C84 [parameter] Pytest noise classes are pytest-pass, for a line holding `::` and ending with ` PASSED` after removal of a trailing progress mark; pytest-progress, where trimmed `t` is a whitespace-free word, one or more spaces, one or more `.` or `s` characters, then an optional progress mark and nothing else; and pip-progress, where trimmed `t` starts with `Collecting `, `Downloading `, `Using cached `, `Requirement already satisfied: ` or `Installing collected packages: `, with a progress mark defined as one or more spaces, `[`, zero or more spaces, 1 to 3 digits and `%]` at end of line. | source: DESIGN.md, Compactor: noise classes | wrong if: any pytest or pip pattern, progress-mark grammar or trimming rule differs.

C85 [parameter] Jest noise classes are jest-pass, where trimmed `t` starts with `✓ ` or `√ ` or with `PASS `, and npm-noise, where the untrimmed line starts with `npm http `, `npm timing `, `npm sill `, `npm verb ` or `npm info `. | source: DESIGN.md, Compactor: noise classes | wrong if: any jest or npm prefix or trimming rule differs.

C86 [parameter] Make noise classes are make-dir, where the untrimmed line starts with `make` and contains `: Entering directory ` or `: Leaving directory `; make-quiet, where trimmed `t` starts with `CC `, `CXX `, `LD `, `AR `, `AS `, `GEN `, `CCLD `, `CXXLD `, `INSTALL `, `RANLIB `, `HOSTCC ` or `LINK `; and compile-cmd, where trimmed `t` starts with `cc `, `gcc `, `clang `, `c++ `, `g++ ` or `clang++ ` and contains ` -c ` or ` -o `. | source: DESIGN.md, Compactor: noise classes | wrong if: any make pattern, prefix list, trimming rule or required flag delimiter differs.

C87 [procedure] Mode auto enables every noise class and generated-diff step; pytest, cargo, jest and make enable only their own classes and not generated diffs; diff enables generated diffs and no class; escape removal, line handling, keys and runs operate in every mode so identical copies collapse in every mode. | source: DESIGN.md, Compactor: steps | wrong if: a mode enables the wrong classes or diff step, or the common steps vary by mode.

C88 [control] Outside generated-diff hunks, every input line after escape removal and every carriage-return piece holding a guard word or location appears verbatim in output, judged for compile-cmd with flags read as spaces; every removed line is an identical copy of a line that stays, a guard-free pass-shaped line, or an overwritten carriage-return piece, and every removed line is counted in a marker except overwritten pieces. | source: DESIGN.md, Compactor: steps | wrong if: any guarded original text is absent or altered, another kind of line is removed, or removals escape marker accounting.

C89 [procedure] `hookc prefix-audit` supports `[--json] [--pricing anthropic|openai|gemini] [--read R --write W] FILE` with FILE or `-` for stdin, and `--check FILE` for hook use, and makes no API call. | source: DESIGN.md, Prefix audit | wrong if: either invocation form is missing, stdin cannot be used as documented, or auditing contacts a provider.

C90 [procedure] Audit input is a trace when its first line, the bytes before the first `\n`, is strict JSON holding a request's messages array, and an instruction file otherwise. | source: DESIGN.md, Prefix audit | wrong if: classification inspects later lines, accepts non-strict JSON, or treats a non-messages first line as a trace.

C91 [procedure] A request's messages value is its `messages` member when present, else `contents`, and must appear once; its system value is `system` when present, else `systemInstruction`. | source: DESIGN.md, Prefix audit | wrong if: either fallback is wrong, duplicate messages representations are accepted, or the system fallback differs.

C92 [control] An instruction file must be valid UTF-8, contain no NUL and be at most 4 MiB; otherwise the audit refuses with exit 2. | source: DESIGN.md, Prefix audit: instruction files | wrong if: invalid, NUL-containing or oversized instruction input produces a clean report or findings.

C93 [procedure] Instruction-file findings are ASCII patterns reported with kind, 1-based byte line and column, byte offset and text, scanning left to right and resuming after each match. | source: DESIGN.md, Prefix audit: instruction files | wrong if: reported positions are character-based or zero-based, text is absent, scan order differs, or scanning resumes at the match start causing overlap loops.

C94 [parameter] The timestamp pattern is `DDDD-DD-DDTDD:DD` not preceded by a digit, with `:DD` seconds when present, or clock time `DD:DD:DD` not touching another digit, where D is an ASCII digit; dates alone are not reported. | source: DESIGN.md, Prefix audit: instruction files | wrong if: either timestamp form is missed, digit-boundary rules differ, non-ASCII digits match, or dates without times are reported.

C95 [parameter] The uuid pattern is an 8-4-4-4-12 sequence of hexadecimal digits of either case not touching another letter or digit. | source: DESIGN.md, Prefix audit: instruction files | wrong if: group lengths, case handling or alphanumeric boundary rules differ.

C96 [parameter] The epoch pattern is a whole digit run of exactly 10 or 13 digits, not touching another digit, whose first two digits are 15 through 20 inclusive, representing Unix seconds or milliseconds from 2017 to 2033. | source: DESIGN.md, Prefix audit: instruction files | wrong if: other lengths or prefixes match, boundary digits are allowed, or partial digit runs are reported.

C97 [parameter] The pid pattern is `pid` in any case not preceded by a letter, then up to two characters from space, colon, equals and `#`, then two or more digits. | source: DESIGN.md, Prefix audit: instruction files | wrong if: case, predecessor, separator count or digit-count rules differ.

C98 [parameter] The tmp-path pattern is `/tmp/` or `/var/tmp/` followed by a path up to whitespace, single quote, double quote, right parenthesis or backtick, where the path contains a run of at least six letters and digits with at least one letter and one digit; the reported text is the whole path. | source: DESIGN.md, Prefix audit: instruction files | wrong if: roots, terminators, alphabet-or-digit requirement, run length or reported span differ.

C99 [parameter] The git-status pattern is tried only at the start of a line, begins with one of the porcelain codes `?? `, ` M `, `M  `, `MM `, `A  `, `AM `, ` D `, `D  `, `R  ` or `UU ` followed by a byte that is not ASCII whitespace, and its text runs to end of line. | source: DESIGN.md, Prefix audit: instruction files | wrong if: it matches mid-line, a listed code or following-byte rule differs, or the reported text stops early.

C100 [procedure] At each byte the instruction-file kinds are tried in table order with the ISO timestamp before the clock form; the first match is reported and scanning resumes after it. | source: DESIGN.md, Prefix audit: instruction files | wrong if: a later kind wins over an earlier kind at the same byte or overlapping matches alter the reported sequence.

C101 [quantity] `stable_prefix_bytes` is the byte offset of the first instruction-file volatile span, or the file size when there is none. | source: DESIGN.md, Prefix audit: instruction files | wrong if: it uses line numbers, character offsets, the end rather than start of the span, or zero for a clean nonempty file.

C102 [data] A trace is JSONL with one API request body per non-empty line in Anthropic Messages form with tools, system and messages, OpenAI Chat form with tools and messages, or Gemini form with tools, systemInstruction and contents, each optionally with model; an agent session transcript lacking system prompt or tools is not a trace. | source: DESIGN.md, Prefix audit: traces | wrong if: any documented provider shape is rejected, model is required, or a transcript is treated as a request sequence.

C103 [control] Every non-empty trace line must be a strict-JSON object at most 64 MiB with no repeated top-level key, a messages value that is an array, tools an array when present, and system value a string, array or object when present; otherwise the audit refuses with exit 2 naming the line rather than reporting numbers from part of the file. | source: DESIGN.md, Prefix audit: traces | wrong if: invalid lines are skipped, partial totals are reported, repeated keys are accepted, or the refusal lacks the line or exit 2.

C104 [procedure] Each request i becomes byte string c_i by emitting each tool, then the system value, then each message, each segment as compact JSON followed by `\n`. | source: DESIGN.md, Prefix audit: traces | wrong if: segment order differs, newline terminators are missing or extra separators are inserted.

C105 [procedure] Compact JSON emission preserves member order, re-escapes strings only as `\"`, `\\`, `\b`, `\f`, `\n`, `\r`, `\t` or lower-case `\u00XX` for other control bytes, emits everything else as raw UTF-8, and preserves numbers as written. | source: DESIGN.md, Prefix audit: traces | wrong if: member order changes, escaping uses another form, control bytes go raw, non-ASCII is escaped, or numeric spelling is normalized.

C106 [procedure] Members named `cache_control` are left out at any depth when constructing c_i. | source: DESIGN.md, Prefix audit: traces | wrong if: cache_control affects the byte strings at any nesting depth.

C107 [quantity] `L_i` is the length of the longest common prefix of c_{i-1} and c_i, or 0 when both requests name a model and they differ; `I_i` is min of their lengths; `L_0` and `I_0` are 0. | source: DESIGN.md, Prefix audit: traces | wrong if: prefix length is measured in characters rather than bytes, model changes do not zero reuse, or initial values differ.

C108 [quantity] An invalidation is a turn with `L_i < I_i`; `lost_i = I_i - L_i`, and it is reported with turn equal to i+1 where requests count from 1 in file order with empty lines skipped, offset equal to `L_i`, and segment equal to the label in c_i holding byte `L_i`, namely `tools[j]`, `system` or `messages[k]` using zero-based indices. | source: DESIGN.md, Prefix audit: traces | wrong if: turn numbering, empty-line handling, loss arithmetic, offset or segment labeling differs.

C109 [procedure] Invalidation cause is `model-change` when models differ; otherwise, when the segment holding byte `L_i` in either c_i or c_{i-1} is a tool, `tool-reorder` if both requests hold the same tool strings as a multiset in different order and `tool-change` otherwise; otherwise `system-edit` when either of those segments is the system value; otherwise `history-edit`. | source: DESIGN.md, Prefix audit: traces | wrong if: precedence differs, only c_i is inspected, multiset comparison is wrong, or any cause label differs.

C110 [procedure] The volatile field is found by scanning all of c_i and then all of c_{i-1} with the instruction-file scanner, choosing the first match, with c_i first and then scan order, whose start is at most `L_i` and whose end is past `L_i`, or null when none exists. | source: DESIGN.md, Prefix audit: traces | wrong if: scan order, span-containment test or null behavior differs.

C111 [quantity] Cost is computed in units of one uncached input token as `actual = sum_i (r * L_i + w * (|c_i| - L_i))`, `ideal = sum_i (r * I_i + w * (|c_i| - I_i))`, `cost_multiplier = actual / ideal`, and `reuse = sum L_i / sum I_i` with reuse null when `sum I_i` is 0. | source: DESIGN.md, Prefix audit: traces | wrong if: any formula, summation or null condition differs.

C112 [quantity] Bytes stand in for tokens with `token_proxy` equal to bytes divided by 4, and both ratios are independent of that constant. | source: DESIGN.md, Prefix audit: traces | wrong if: real token counts are required or changing the bytes-per-token constant changes either ratio.

C113 [parameter] Pricing presets are anthropic read 0.10 and write 1.25, openai read 0.10 and write 1.00, and gemini read 0.10 and write 1.00; the model is an upper bound because real caches require minimum lengths and reuse in blocks. | source: DESIGN.md, Prefix audit: traces | wrong if: any preset number differs or the audit claims exact provider billing rather than this upper-bound model.

C114 [procedure] `--read` and `--write` accept numbers with read at least 0 and write greater than 0, replace the preset, name pricing `custom`, take any omitted value from anthropic, and cannot be combined with `--pricing`. | source: DESIGN.md, Prefix audit: output and exit | wrong if: invalid numbers are accepted, defaults or naming differ, or combining custom values with a preset is allowed.

C115 [procedure] Text audit output consists of a summary line and one line per finding or invalidation. | source: DESIGN.md, Prefix audit: output and exit | wrong if: findings or invalidations are omitted from text output or extra unstructured diagnostics are interleaved.

C116 [data] `--json` on an instruction file emits exactly the object shape `{"mode":"text","bytes","stable_prefix_bytes","findings":[{"kind","line","col","offset","text"}]}`. | source: DESIGN.md, Prefix audit: output and exit | wrong if: mode, field names, nesting or required fields differ.

C117 [data] `--json` on a trace emits exactly the object shape `{"mode":"trace","requests","invalidations":[{"turn","offset","segment","cause","volatile","lost_bytes"}],"bytes_total","hit_bytes","ideal_hit_bytes","uncached_bytes","ideal_uncached_bytes","reuse","cost_multiplier","pricing":{"name","read","write"}}`, with uncached equal to the sum of |c_i| - L_i, ideal_uncached equal to the sum of |c_i| - I_i, and cost_multiplier null when ideal is 0. | source: DESIGN.md, Prefix audit: output and exit | wrong if: any field, byte-sum definition or null condition differs.

C118 [control] Prefix audit exits 0 when clean, 1 when there are findings or invalidations, and 2 when it cannot audit because input is unreadable or refused or arguments are bad; a refusal is never a clean report. | source: DESIGN.md, Prefix audit: output and exit | wrong if: any exit code is interchanged or bad input can appear clean.

C119 [procedure] `prefix-audit --check FILE` writes the summary line to stderr and exits 1 on findings; exits 0 with nothing on stdout when clean, unreadable or refused; and never exits 2. | source: DESIGN.md, Prefix audit: output and exit | wrong if: findings are silent or blocking, refused input exits 2, or stdout receives output.

C120 [data] For compact-hook support, Claude Code is the only runtime with rows that can replace the output the model sees; Codex rejects replacement and sends the output as a string, Gemini CLI can only swap in a deny reason, Cursor replaces MCP output only, Antigravity never shows the hook the output, and OpenCode and Pi have no compact-hook replacement. | source: DESIGN.md, Compactor: fail-open; README.md, Runtimes | wrong if: hookc treats any of those other runtimes as capable of Claude-style output compaction.

C122 [procedure] `benchmarks/run.py` writes `benchmarks/results-<os>.json` and `benchmarks/results-<os>.md` from one run, using inputs generated by `benchmarks/gen.py` from a fixed seed with its own PRNG so byte counts, reductions and recall figures are identical on every machine while latencies are measured. | source: DESIGN.md, Benchmarks | wrong if: outputs or generator differ, the PRNG is shared or unseeded, deterministic quantities vary by machine, or latency is fabricated.

C123 [quantity] Benchmark table 1 times the same no-match pre-tool shell-command guard as Python, Node and Bash hooks and hookc in front of the Python hook on a Claude Code payload, reporting p50, p95, p99 wall time and peak RSS over N runs, with speedup equal to interpreter p50 divided by hookc p50; the suite holds the T5 bound on every runtime's no-match shell payload and no per-runtime figures are reported. | source: DESIGN.md, Benchmarks | wrong if: an arm, metric or the speedup formula is missing, the compared guards or payload differ, a runtime's no-match shell payload is not held to the T5 bound, or per-runtime figures are reported.

C124 [quantity] Benchmark table 2 reports for pytest, cargo, jest, make and git diff families the input and output bytes, reduction, p50 and p95 latency, and diagnostic recall as the share of planted failure lines found verbatim in output, plus a 1 MiB log and an adversarial suite of 5,000-line logs each burying one failure line at line 3,000. | source: DESIGN.md, Benchmarks | wrong if: a family, metric, large-log case or adversarial placement is missing or recall is measured nonverbatim.

C125 [quantity] Benchmark table 3 uses four traces of the same session representing a stable prefix, timestamp in the system prompt, tool list reordered per turn and instruction text prepended to the first message per turn, reporting reuse, uncached bytes and cost multiplier under each pricing preset, plus audit latency. | source: DESIGN.md, Benchmarks | wrong if: an arm, metric, preset or latency measurement is missing or the traces are not the same session apart from the stated manipulation.

C126 [forbidden] The gate has no rule language beyond substring and POSIX ERE, no Windows support, no automatic edits of runtime hook configs, no events beyond the rows, no in-process plugin ports for OpenCode or Pi, and no per-runtime allow reply because a skip writes the hook's own skip_stdout. | source: DESIGN.md, Cuts | wrong if: any excluded feature is implemented or represented as supported.

C127 [forbidden] The compactor has no config, no model and no summarizing; it removes copies and pass-shaped lines and nothing else. | source: DESIGN.md, Cuts | wrong if: compaction is configurable, model-assisted, or paraphrases rather than deleting specified line classes.

C128 [forbidden] The prefix audit reads request logs but does not capture them, count real tokens or call a provider. | source: DESIGN.md, Cuts | wrong if: the audit intercepts traffic, depends on tokenizer or provider APIs, or performs network capture.

C129 [control] The test suite runs at least 200 synthetic payloads times every reference hook, direct and through hookc, and requires identical exit code, stdout and stderr. | source: DESIGN.md, Test plan | wrong if: fewer payloads or hooks are used, either direction is omitted, or a difference in status or either byte stream is accepted.

C130 [control] The fail-open suite covers malformed JSON, oversized stdin, unknown event, missing config, corrupt config, missing entry and bad regex, and in every case the real hook runs and receives byte-identical stdin. | source: DESIGN.md, Test plan | wrong if: any listed case is absent, the real hook does not run, or its stdin bytes differ.

C131 [control] Each reference hook writes a sentinel when it runs; for every payload-hook pair the sentinel exists exactly when an independent Python model of the decision order says run, and at least 60 pairs must be runs. | source: DESIGN.md, Test plan | wrong if: sentinel presence and the oracle disagree, pairs are unchecked, or fewer than 60 pairs exercise a run.

C132 [control] At least 10 mutants over trigger matching, fail-open, stdin passthrough and hook-bench rejection must each make `make test` fail. | source: DESIGN.md, Test plan | wrong if: fewer mutants exist, a listed area is uncovered, or any mutant passes the suite.

C133 [quantity] hook-bench p50 through hookc for a no-match Bash call is under 10 ms, and hookc p50 is under 10 ms on each runtime's no-match shell payload. | source: DESIGN.md, Test plan | wrong if: either measured p50 is 10 ms or greater or the wrong call shapes are benchmarked.

C134 [control] The build is clean under `-Wall -Wextra -Werror`, and the full suite passes under ASan and UBSan. | source: DESIGN.md, Test plan | wrong if: any warning becomes an error under those flags or the sanitizer suite fails or is not run.

C135 [control] The independent Python compactor oracle gives byte-identical output to `hookc compact` on every generated log and adversarial case in every mode. | source: DESIGN.md, Test plan | wrong if: the oracle is not independent, a case or mode is omitted, or any output byte differs.

C136 [control] On generated families and the buried-failure suite, every planted failure line appears in compactor output verbatim and each run removes at least one line. | source: DESIGN.md, Test plan | wrong if: any planted failure is missing or altered, or a run can pass recall while removing nothing.

C137 [control] The compactor fail-open suite requires over-4-MiB, invalid-UTF-8 and NUL filter input to come out byte-identical; malformed, oversized, non-PostToolUse, non-Bash, other-runtime, duplicate-key and NUL-string hook payloads to print nothing and exit 0; and a compacted hook reply to keep every tool_response member in order. | source: DESIGN.md, Test plan | wrong if: any listed input is altered, emits a reply, exits nonzero, or loses member order.

C138 [control] The independent Python audit oracle gives the same findings and trace numbers as `hookc prefix-audit --json` on every fixture, with exact integers and ratios to 1e-9. | source: DESIGN.md, Test plan | wrong if: the oracle is not independent, a fixture is omitted, integers differ, or ratio tolerance is looser or violated.

C139 [control] Prefix-audit controls require a stable trace to report no invalidation and reuse 1, each antipattern trace to report its cause at its offset, refused input to exit 2 and never 0, and `--check` to exit 0 on unreadable input. | source: DESIGN.md, Test plan | wrong if: any control result, cause, offset or exit code differs.

C140 [control] Compatibility requires every v0.1 test to pass unchanged and an entry named compact or prefix-audit still to gate its hook. | source: DESIGN.md, Test plan | wrong if: v0.1 tests are changed or fail, or those entry names are swallowed by subcommand dispatch.

C141 [control] At least 12 additional mutants over guard words, escapes, carriage-return pieces, runs, fail-open, hook shape, pattern detection, LCP and the cost formula must each fail the suite. | source: DESIGN.md, Test plan | wrong if: fewer mutants exist, a listed area is uncovered, or any mutant passes.

C142 [quantity] `hookc compact` p50 is under 5 ms on each generated family and under 15 ms on the 1 MiB log; `prefix-audit --check` p50 is under 5 ms on each instruction file, and trace audit p50 is under 25 ms per MiB of trace. | source: DESIGN.md, Test plan | wrong if: any stated latency budget is missing or exceeded.

C143 [control] The runtime differential uses a golden fixture per runtime with rows, with payloads in that runtime's documented shape and reference hooks reading that shape including one non-empty skip_stdout; every payload times hook, direct and through hookc with runtime set and detected, gives identical exit code, stdout and stderr, and the sentinel agrees with a Python oracle restating the same row table. | source: DESIGN.md, Test plan | wrong if: a runtime, payload shape, reference hook, nonempty skip_stdout, runtime-set or detected arm, byte equality check, sentinel check, or oracle agreement is missing.

C144 [control] Detection tests require a payload no row matches, rows that disagree, a runtime that does not match the payload, a payload holding both event members, an absent or in-doubt path among two, and a kind or native event that does not hold all to run the hook. | source: DESIGN.md, Test plan | wrong if: any listed detection case is absent or can skip.

C145 [control] Mutants over row matching, the agreement check, multi-path resolution, the tool step for rows without a tool, skip_stdout and config path fallback must each fail the suite. | source: DESIGN.md, Test plan | wrong if: a listed mutation area is untested or any mutant passes.

C146 [parameter] `make bench` uses 200 runs per row, 40 per log in the 12-log suite, and wall time including process spawn. | source: README.md, Measured | wrong if: run counts differ or measured wall time excludes process spawn.

C147 [data] Reported benchmark measurements are Linux on an 8 vCPU AMD EPYC VPS and macOS on an M4 Pro, with seeded inputs making every byte count identical on both machines. | source: README.md, Measured | wrong if: the platforms differ, inputs are unseeded, or byte counts differ between machines.

C148 [quantity] For the measured no-match pre-tool shell-command guard on a Claude Code payload, the Python hook p50 is 30.5 ms on Linux and 18.5 ms on macOS. | source: README.md, Measured | wrong if: the reported values, guard, payload shape or units differ.

C149 [quantity] For the measured no-match pre-tool shell-command guard on a Claude Code payload, the Node hook p50 is 45.5 ms on Linux and 44.9 ms on macOS. | source: README.md, Measured | wrong if: the reported values, guard, payload shape or units differ.

C150 [quantity] For the measured no-match pre-tool shell-command guard on a Claude Code payload, the Bash-with-jq hook p50 is 6.6 ms on Linux and 4.5 ms on macOS. | source: README.md, Measured | wrong if: the reported values, use of jq, guard, payload shape or units differ.

C151 [quantity] For the measured no-match pre-tool shell-command guard on a Claude Code payload, hookc in front of the Python hook has p50 1.0 ms on Linux and 1.8 ms on macOS. | source: README.md, Measured | wrong if: the reported values, guard, payload shape or units differ.

C152 [quantity] The measured pytest log has 133,763 input bytes, 1,356 output bytes, 9 of 9 failure lines kept, and p50 2.4 ms on Linux and 2.1 ms on macOS. | source: README.md, Measured | wrong if: any byte count, recall count, latency or log family differs.

C153 [quantity] The measured cargo test log has 81,900 input bytes, 1,191 output bytes, 11 of 11 failure lines kept, and p50 1.7 ms on Linux and 2.0 ms on macOS. | source: README.md, Measured | wrong if: any byte count, recall count, latency or log family differs.

C154 [quantity] The measured jest log has 101,016 input bytes, 737 output bytes, 7 of 7 failure lines kept, and p50 2.1 ms on both Linux and macOS. | source: README.md, Measured | wrong if: any byte count, recall count, latency or log family differs.

C155 [quantity] The measured make log has 57,794 input bytes, 1,997 output bytes, 6 of 6 failure lines kept, and p50 2.0 ms on Linux and 1.9 ms on macOS. | source: README.md, Measured | wrong if: any byte count, recall count, latency or log family differs.

C156 [quantity] The measured git diff with a lockfile has 281,507 input bytes, 1,164 output bytes, 13 of 13 failure lines kept, and p50 2.3 ms on Linux and 1.9 ms on macOS. | source: README.md, Measured | wrong if: any byte count, recall count, latency or log family differs.

C157 [quantity] The measured 1 MiB mixed log has 1,123,827 input bytes, 15,845 output bytes, 99 of 99 failure lines kept, and p50 12.5 ms on Linux and 4.6 ms on macOS. | source: README.md, Measured | wrong if: any byte count, recall count, latency or log family differs.

C158 [quantity] The measured adversarial suite of 12 logs, each with one failure at line 3,000 of 5,000, has 2,212,912 input bytes, 3,144 output bytes, 12 of 12 failure lines kept, and p50 3.0 ms on Linux and 2.2 ms on macOS. | source: README.md, Measured | wrong if: the suite size, failure placement, byte counts, recall count or latencies differ.

C159 [quantity] In the measured 20-request session with a stable prefix, prefix reuse is 1.00, uncached input is 1.0x ideal, and input cost at Anthropic prices is 1.00x ideal. | source: README.md, Measured | wrong if: the session size or any reported ratio differs.

C160 [quantity] In the measured 20-request session with a timestamp in the system prompt, prefix reuse is 0.38, uncached input is 9.4x ideal, and input cost at Anthropic prices is 4.70x ideal. | source: README.md, Measured | wrong if: the session manipulation or any reported ratio differs.

C161 [quantity] In the measured 20-request session with the tool list reordered each turn, prefix reuse is 0.00, uncached input is 14.5x ideal, and input cost at Anthropic prices is 6.98x ideal. | source: README.md, Measured | wrong if: the session manipulation or any reported ratio differs.

C162 [quantity] In the measured 20-request session with instructions prepended to the first message, prefix reuse is 0.62, uncached input is 6.2x ideal, and input cost at Anthropic prices is 3.28x ideal. | source: README.md, Measured | wrong if: the session manipulation or any reported ratio differs.

C163 [quantity] The reported audit of a 0.6 MB trace takes 5.0 to 5.3 ms on Linux and 3.1 to 3.5 ms on macOS. | source: README.md, Measured | wrong if: the trace size, units or either reported latency range differs.

C164 [procedure] `make && make install PREFIX=~/.local` builds and installs both hookc and hook-bench. | source: README.md, Install | wrong if: either binary is not built and installed by that command path.

C165 [vague] Instruction-file text output includes the file name, volatile-span count, stable-prefix byte count and total byte count in its summary, and line:column, kind and text on each finding line. | source: README.md, Audit prompt-cache prefixes | wrong if: not directly checkable because the design only illustrates this layout and does not state the required fields or grammar; it would have to state them.

C166 [vague] Trace text output includes the file name, request count and invalidation count in its summary; turn, offset, segment, cause, volatile detail and lost bytes on each invalidation line; and reuse, uncached bytes with token proxy, ideal uncached bytes, cost multiplier and pricing name, read and write in the final summary. | source: README.md, Audit prompt-cache prefixes | wrong if: not directly checkable because the design only illustrates this layout and does not state the required fields or grammar; it would have to state them.

C167 [parameter] Trigger matching uses substrings and POSIX extended regular expressions matched as bytes; `\b` and `\s` are not portable regex syntax, with `[[:space:]]` the documented portable form. | source: README.md, Limits | wrong if: matching is character- rather than byte-based, a rule language beyond substring and POSIX ERE is added, or `\b` and `\s` are represented as portable.

C168 [parameter] hookc supports macOS and Linux and does not support Windows. | source: README.md, Limits | wrong if: either supported platform is absent or Windows is represented as supported.

C169 [quantity] `make test` runs 20,345 checks, each naming a claim in docs/CLAIMS.md. | source: README.md, Tests | wrong if: the check count differs or checks do not name claim IDs.

C170 [control] The reported gate suite uses 291 payloads through four reference hooks, directly and through hookc, with exit code, stdout and stderr byte-identical on all 1,164 pairs and sentinel behavior checked against an independent Python model. | source: README.md, Tests | wrong if: the payload, hook or pair counts differ, byte equality is incomplete, or the independent sentinel check is absent.

C171 [control] The reported compactor and audit suites compare byte-identical output with independent Python models written from DESIGN.md on every generated log, adversarial case and mode, and every trace under five pricings. | source: README.md, Tests | wrong if: either oracle is not independent or any generated log, adversarial case, mode, trace or pricing arm is omitted.

C172 [control] `make mutate` applies 69 mutants to the C source and requires every one to fail the suite. | source: README.md, Tests | wrong if: the mutant count differs or any mutant passes.

C173 [vague] The gate decides in under 2 ms whether a hook could act on an event, and every call the gate ignores exits in under 2 ms. | source: README.md, introduction and flow diagram; DESIGN.md, hookc design | wrong if: the performance claim is not directly checkable as stated because payload, hook, machine, percentile and measurement method are unspecified; the design would have to fix those conditions.

C174 [parameter] In a config entry, runtime is optional and when present is one of claude-code, codex, gemini-cli, cursor or antigravity, with absence meaning detection; event and tools are optional restrictions, and skip_stdout is optional with empty default. | source: DESIGN.md, Config: hookc.toml; DESIGN.md, Contract | wrong if: a listed runtime value is rejected, an unknown runtime is accepted, absence of runtime prevents detection, absent event or tools still restricts, or skip_stdout default is nonempty.

C175 [procedure] Run mode evaluates the seven decisions in the design's order: oversized stdin, malformed input, config or entry failure, unknown or excluded event, tool filter, field availability, then trigger match, with each step either deciding or passing to the next. | source: DESIGN.md, Decision order (run mode) | wrong if: any step is reordered, combined, skipped, or allowed to decide after a later step.

C176 [procedure] `hookc compact` has a stdin-to-stdout filter form accepting optional `--mode auto|pytest|cargo|jest|make|diff` and a post-tool hook form `hookc compact --hook` accepting optional `--mode M`; when mode is omitted it is auto. | source: DESIGN.md, Compactor: hookc compact; README.md, Compact tool output | wrong if: either form or a listed mode is missing, hook mode rejects `--mode`, or the default is not auto.

C177 [parameter] In noise-class patterns, trimmed `t` is the line with leading spaces and tabs removed only; no trailing or other whitespace is stripped. | source: DESIGN.md, Compactor: noise classes | wrong if: `t` trimming removes trailing whitespace, removes characters other than space or tab, or fails to remove leading spaces and tabs.

C178 [procedure] In a trace, an empty line means a line with zero bytes; whitespace-only lines are non-empty input lines subject to strict JSON validation. | source: DESIGN.md, Prefix audit: traces | wrong if: whitespace-only lines are skipped as empty or zero-byte lines are rejected.

C179 [vague] An entry without runtime is matched by payload shape so that a v0.2 config gates exactly as before. | source: README.md, Upgrading from 0.2 | wrong if: the prior v0.2 behavior is not defined in the design; to be directly checkable it would have to specify or fixture that behavior.

C180 [vague] Trace JSON byte fields are byte sums over all requests. | source: DESIGN.md, Prefix audit: output and exit | wrong if: not directly checkable because explicit formulas are given only for `uncached_bytes` and `ideal_uncached_bytes`; the design would have to define `bytes_total`, `hit_bytes` and `ideal_hit_bytes`.

C181 [control] A tool name decoding to a string containing NUL makes the tool path in doubt and therefore runs the hook. | source: README.md, Upgrading from 0.2; DESIGN.md, Events and runtimes; DESIGN.md, Decision order (run mode) | wrong if: such a payload can skip instead of running the hook.

C182 [parameter] In prefix-audit cost, `r` is the price of a cache read and `w` the price of an uncached input token, which is also written to the cache, both relative to the base input price. | source: DESIGN.md, Prefix audit: traces | wrong if: either pricing variable is given another meaning or the cache-write component of uncached input is ignored.

C184 [parameter] hook-bench, like hookc, uses libc only. | source: README.md, Install | wrong if: hook-bench requires a non-libc library or runtime.

C185 [control] The reported runtime suite uses 280 golden payloads, each in one runtime's documented shape, through 15 reference hooks that read those shapes, with each entry's `runtime` set and with it detected, producing 8,400 gated runs byte-identical to the direct hook runs with sentinel behavior checked against the model. | source: README.md, Tests | wrong if: any payload, hook, runtime-arm or run count differs, byte equality is incomplete, or the sentinel check is absent.

C186 [procedure] In hook-bench sample selection, where the runtime applies a matcher, a tool sample is selected only when its tool name matches the whole matcher as an anchored POSIX extended regex, and a `beforeShellExecution` sample is selected only when its command contains a match. | source: DESIGN.md, hook-bench | wrong if: tool matching is unanchored or not POSIX ERE, shell-command selection requires a whole-command match rather than containment, or either event family ignores the matcher where the runtime applies it.

C187 [procedure] Prompt events and file events without a tool ignore the matcher in hook-bench sample selection, as the runtimes do. | source: DESIGN.md, hook-bench | wrong if: the matcher filters a prompt sample or a file-event sample that has no tool.

C188 [procedure] An empty or `*` hook-bench matcher selects all samples; a matcher that is not a valid regex selects an equal tool name or a command containing it. | source: DESIGN.md, hook-bench | wrong if: an empty or wildcard matcher does not select all, or an invalid regex is treated as a regex error or selects nothing rather than falling back as stated.

C189 [parameter] A hookc.toml file over 1 MiB makes the whole config invalid. | source: DESIGN.md, Config: hookc.toml | wrong if: an oversized config is accepted, truncated, or invalidated only in part.

C190 [procedure] A named Antigravity hook with `"enabled": false` is skipped when hook configs are read, as Antigravity skips it. | source: DESIGN.md, Other modes | wrong if: a disabled named Antigravity hook creates entries or is read as enabled.

C191 [procedure] A hook config file over 4 MiB is skipped with a note on stderr. | source: DESIGN.md, Other modes | wrong if: an oversized hook config is read, aborts the other files, or is skipped without the stderr note.

C192 [data] In a trace, `model` is optional; a string model is compared byte for byte, NUL included, and any non-string model value counts as absent. | source: DESIGN.md, Prefix audit: traces | wrong if: model is required, comparison normalizes text or stops at NUL, or a non-string model is rejected or treated as present.

C193 [forbidden] A regex trigger whose `regexec` fails (out of memory, `REG_ESPACE`, or an errno set during the call) decides "run". | source: DESIGN.md, Config: hookc.toml | wrong if: any regexec error, including glibc's allocation failure reported as `REG_NOMATCH`, lets hookc skip the hook.

C194 [procedure] A regex trigger matches when it matches the decoded field as a whole string (`REG_EXTENDED`) or line by line (`REG_EXTENDED | REG_NEWLINE`). | source: DESIGN.md, Config: hookc.toml | wrong if: `^` or `$` fails to match at a newline inside the field, or `.` or `[^x]` stops matching across a newline.

C195 [forbidden] `hookc init` writes no control byte other than the line-ending newline, so no settings text can start a line of the written config; `tools = []` or an empty `tools` string makes the config invalid. | source: DESIGN.md, Other modes | wrong if: a hostile matcher, source or command injects a TOML line, or an empty `tools` list is accepted by `hookc check` or skips in run mode.

C196 [procedure] Run mode reaches the hook with byte-identical stdin past the pipe buffer when the caller ignores SIGCHLD, and the hook inherits the caller's SIGCHLD disposition. | source: DESIGN.md, Exec and stdin passthrough | wrong if: an inherited `SIGCHLD = SIG_IGN` makes hookc exit without running the hook, or the hook sees a different SIGCHLD disposition than its caller set.

## Manual

C1 manual: build property; Makefile links src/*.c with -lm only (the C standard library's math part), every #include is a libc header; CI builds it on Linux and macOS.

C15 manual: scope of src/runtime.c, whose RUNTIMES and EVENT_ROWS tables hold five runtimes and no opencode or pi row; docs/RUNTIMES.md records the in-process contracts.

C126 manual: scope cuts, held by construction: config.c accepts only the documented keys, init and hook-bench only read hook configs (C47 test), a skip writes the entry's skip_stdout (C2 runtime differential).

C127 manual: src/compact.c takes no config path and opens no file; its removal classes are fixed by the compactor differential (C135).

C128 manual: src/audit.c has no socket or tokenizer code and links libc only; it reads the given file or stdin.

C134 manual: `make` builds with -Wall -Wextra -Werror and `make asan` reruns the suite under ASan and UBSan; both are CI steps on Linux.

C147 manual: hardware of the committed benchmarks/results-linux.md and results-macos.md runs; byte counts come from gen.py's seeded inputs.

C164 manual: Makefile `install: all` copies hookc and hook-bench to $(PREFIX)/bin; two lines, read by review.

C168 manual: platform scope; CI runs Linux and macOS, nothing builds for Windows.

C169 manual: the README count is the "N passed" line `make test` prints at the release commit.

C173 manual: README, flow diagram and DESIGN.md now all say under 2 ms, the measured p50 (C151); C133 bounds it in the suite.

C184 manual: hook-bench links the same libc-only sources as hookc (Makefile), plus -lm.
