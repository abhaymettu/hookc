# Design claims

The claims `DESIGN.md` makes, one per line. Every check in `test/run_tests.py` names the claim it tests (`C<n>`); a claim held by construction or by review is listed under Manual with the reason.

C1 [arm] Under the contract (a hook exits 0 with empty stdout and empty stderr on every payload matching none of its configured triggers), running a payload through hookc produces the exact same exit code, stdout, and stderr as running that payload through the real hook directly | wrong if: hookc alters stdout, stderr, or exit code compared to running the real hook directly on any payload when the hook obeys the contract.

C2 [procedure] The real hook command words live on the command line after `--` (`hookc [-c <path>] <name> -- <real hook command words...>`) and not in hookc.toml, so hookc can still run the real hook when hookc.toml is missing or broken | wrong if: hookc reads the real command from hookc.toml or cannot reach and exec the command after `--` when config is absent or invalid.

C3 [procedure] `hookc init` wraps any hook command containing shell control operators (`|`, `&`, `;`, `<`, `>`, `(`, `)`, backticks, `$(`, newlines, a leading `VAR=value` assignment, or a leading shell keyword) as `sh -c '<command>'`, and leaves simple commands without those operators unwrapped after `--` | wrong if: `hookc init` emits an unwrapped command containing any of those shell operators, leading assignment, or leading keyword, or unnecessarily wraps simple commands.

C4 [procedure] Config path resolution in run mode checks `-c <path>` before `<name>` first, else `$HOOKC_CONFIG`, else `$HOME/.claude/hookc.toml` | wrong if: the precedence order differs, `-c` after `--` is consumed by hookc instead of passed to the real hook, or `$HOOKC_CONFIG` is ignored when `-c` is absent.

C5 [procedure] Each `[name]` table in hookc.toml is matched against the `<name>` argument passed to hookc | wrong if: entry lookup does prefix, substring, or case-insensitive matching instead of exact match against `<name>`.

C6 [parameter] Optional `event` key in a config entry accepts only `"PreToolUse"`, `"PostToolUse"`, or `"UserPromptSubmit"` | wrong if: any other string or non-string value for `event` is accepted as valid, or omitting `event` is rejected.

C7 [parameter] Optional `tools` key in a config entry accepts an array of tool name strings | wrong if: a non-array or an array with non-string elements is accepted for `tools`, or omitting `tools` is rejected.

C8 [parameter] Required `field` key in a config entry accepts only `"command"`, `"file_path"`, or `"prompt"` | wrong if: an entry omits `field` or sets `field` to any other value and is still accepted as valid.

C9 [data] Target field extraction maps `command` to `tool_input.command`, `file_path` to `tool_input.file_path`, and `prompt` to top-level `prompt` | wrong if: any of the three `field` values reads from a different JSON path (e.g. top-level `command` or `tool_input.prompt`).

C10 [procedure] Every config entry requires `field` and at least one non-empty string in `contains` (array of substring trigger strings) or `regex` (array of POSIX extended regex trigger strings) | wrong if: an entry missing `field`, lacking any non-empty string across `contains` and `regex`, or having non-array/non-string values in `contains` or `regex` is accepted as valid.

C11 [procedure] An entry whose trigger lists (`contains` and `regex`) are both empty or absent is invalid, so by step 3 its hook always runs in run mode until triggers are added, and `hookc check` reports it as invalid | wrong if: an entry with both trigger lists empty or absent is accepted by `hookc check` or allows run mode to skip instead of running the real hook.

C12 [procedure] The TOML parser supports `[name]` tables with bare or quoted names, `key = "basic"` (with escapes) or `'literal'` (unescaped) strings, single-line and multi-line arrays of strings with optional trailing commas, and `#` comments | wrong if: any valid config using bare/quoted table names, basic or literal strings, multi-line arrays, trailing commas, or `#` comments fails to parse or misparses escapes.

C13 [forbidden] Any syntax outside the supported TOML subset, any unknown key, any duplicate key, any duplicate table, or any regex that fails to compile makes the entire config invalid | wrong if: unsupported TOML types/constructs, unknown keys, duplicate keys or tables, or uncompilable regexes are silently ignored or invalidate only one entry while allowing other entries to skip.

C14 [procedure] Run mode executes decision steps 1 through 7 in order, where "run" execs the real hook and "skip" exits 0 with no output | wrong if: a later step can produce "skip" when an earlier step's condition requires "run".

C15 [parameter] Step 1: if stdin is larger than 4 MiB (4,194,304 bytes), hookc decides "run" | wrong if: stdin strictly larger than 4 MiB is skipped, rejected with an error, or truncated, or stdin of 4 MiB or less is treated as oversized.

C16 [procedure] Step 2a: if stdin is not valid UTF-8, hookc decides "run" | wrong if: invalid UTF-8 byte sequences (overlong encodings, truncated sequences, invalid lead/continuation bytes, UTF-8 encoded surrogates) are accepted and can lead to "skip".

C17 [procedure] Step 2b: if stdin is not strict RFC 8259 JSON, hookc decides "run" | wrong if: non-RFC-8259 inputs (trailing commas, comments, single-quoted strings, unescaped control chars U+0000 to U+001F, leading zeros in numbers, trailing non-whitespace tokens) are accepted and can lead to "skip".

C18 [procedure] Step 2c: if the top-level JSON value is not an object, hookc decides "run" | wrong if: a top-level array, string, number, boolean, or null causes a skip or non-zero exit instead of running the real hook.

C19 [parameter] Step 2d: if JSON nesting depth exceeds 64, hookc decides "run" | wrong if: nesting deeper than 64 is accepted and skipped or crashes, or nesting of depth 64 or less is rejected as too deep.

C20 [procedure] Step 2e: if any JSON string holds a lone UTF-16 surrogate, hookc decides "run" | wrong if: a lone high or low `\uD800` to `\uDFFF` surrogate escape in any string is silently replaced or ignored and allows a skip, or a valid surrogate pair is wrongly rejected.

C21 [procedure] Step 2f: if any JSON object on the read path repeats a key, hookc decides "run" | wrong if: duplicate keys in the top-level object or in `tool_input` silently resolve to first or last occurrence and allow a skip.

C22 [procedure] Step 3: if config is missing, unreadable, or invalid, or has no entry for `<name>`, hookc decides "run" | wrong if: a missing, unreadable, or invalid config, or an unknown `<name>`, causes a skip, exits non-zero, or emits diagnostics in run mode.

C23 [procedure] Step 4: if `hook_event_name` is missing, not a string, not one of `PreToolUse`, `PostToolUse`, or `UserPromptSubmit`, or not equal to the entry's `event` when set, hookc decides "run" | wrong if: a missing, non-string, unrecognized, or entry-mismatching `hook_event_name` causes a skip instead of running the real hook.

C24 [procedure] Step 5: for a tool event (`PreToolUse` or `PostToolUse`) when `tools` is set on the entry, if `tool_name` is missing or not a string hookc decides "run", and if `tool_name` is a string not in `tools` hookc decides "skip" | wrong if: a missing or non-string `tool_name` causes a skip, a non-matching tool name causes a run, or `tools` causes a `UserPromptSubmit` event to skip.

C25 [procedure] Step 6: if the configured field (`tool_input.command`, `tool_input.file_path`, or top-level `prompt`) is missing (including missing or non-object `tool_input`), not a string, or holds a NUL byte after JSON decoding, hookc decides "run" | wrong if: a missing field, non-string field, non-object `tool_input`, or decoded string containing `\0` (`\u0000`) causes a skip or truncates at NUL before trigger matching.

C26 [procedure] Step 7: if any `contains` substring occurs in the decoded field or any `regex` (POSIX extended regular expression, `REG_EXTENDED`) matches the decoded field, hookc decides "run"; otherwise hookc decides "skip" | wrong if: triggers match raw JSON text instead of the decoded string, regexes use BRE instead of POSIX ERE or are implicitly anchored, or matches fail to run / non-matches fail to skip.

C27 [forbidden] hookc never writes to stdout or stderr in run mode (when invoked with a command after `--` and `execvp` succeeds) | wrong if: hookc prints any warning, error, or log to stdout or stderr on skip or before execing the real hook.

C28 [procedure] argv words after `--` are passed directly to `execvp` | wrong if: hookc wraps argv in a shell, drops or modifies arguments, or fails to search `PATH` via `execvp`.

C29 [procedure] When `--` is missing or nothing follows `--`, hookc writes a usage message to stderr and exits 1 | wrong if: missing `--` or empty command after `--` exits 0, writes nothing to stderr, or crashes.

C30 [procedure] Stdin passthrough hands stdin bytes to the real hook via a pipe: the parent writes what fits without blocking (`O_NONBLOCK`), and a forked writer child writes the remainder of the buffered bytes and copies any unread stdin (the tail of an oversized payload) so the real hook reads byte-identical input in every case | wrong if: parent deadlocks writing a payload larger than the pipe buffer, an oversized (> 4 MiB) payload loses or corrupts its tail, binary/NUL bytes are lost, or leaked write pipe descriptors prevent the real hook from seeing EOF.

C31 [procedure] When `execvp` fails, hookc writes an error message to stderr and exits 127 | wrong if: `execvp` failure exits with a code other than 127 or writes nothing to stderr.

C32 [procedure] `hookc init [-c path]` reads `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json`), `.claude/settings.json`, and `.claude/settings.local.json`, and writes a starter `hookc.toml` (at `-c path`, else `$HOOKC_CONFIG`, else `$HOME/.claude/hookc.toml`) with one entry per distinct `(event, matcher, command)` for `PreToolUse`, `PostToolUse`, and `UserPromptSubmit` hooks not already gated by `hookc`, with empty triggers | wrong if: any of the three settings files (including `$CLAUDE_CONFIG_DIR/settings.json` when set) is not read, duplicate `(event, matcher, command)` tuples emit duplicate entries, distinct `(event, matcher, command)` tuples with the same command are collapsed, already-gated `hookc` commands emit starter entries, non-target events emit entries, or starter entries are populated with non-empty triggers.

C33 [forbidden] `hookc init` refuses to overwrite an existing `hookc.toml` | wrong if: `hookc init` overwrites or truncates an existing config file instead of failing without modifying it.

C34 [procedure] `hookc init` prints, per hook, the settings line to change by hand with `-` (old) and `+` (new) lines | wrong if: `hookc init` omits per-hook `-` old and `+` new lines or emits invalid wrapped settings lines.

C35 [forbidden] `hookc init` never writes to or modifies any `settings.json` file | wrong if: `hookc init` edits, creates, or rewrites `~/.claude/settings.json`, `.claude/settings.json`, or `.claude/settings.local.json`.

C36 [procedure] `hookc check [-c path]` validates the resolved config file (`-c path`, else `$HOOKC_CONFIG`, else `$HOME/.claude/hookc.toml`), exiting 0 if valid and exiting 1 with the first error if invalid, missing, or unreadable | wrong if: `hookc check` exits 0 on a broken/missing config, exits non-zero on a valid config, or omits the first error message on failure.

C37 [procedure] Entry names are derived from the last word of the command holding a `/` or `.` (else the last word), with its directory and extension removed, reduced to `[A-Za-z0-9_-]` (falling back to `hook` if nothing is left), appending `-2`, `-3`, ... in settings order if already taken by an earlier hook, while a command already of the form `hookc [-c path] <name> -- ...` keeps `<name>` | wrong if: entry name derivation picks the wrong word, keeps directory or extension, allows characters outside `[A-Za-z0-9_-]`, fails to fall back to `hook` when empty, omits `-2`/`-3`/... collision suffixes in settings order, or re-derives instead of keeping `<name>` for an already-wrapped `hookc` command.

C38 [procedure] `hook-bench` reads `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json`), `.claude/settings.json`, and `.claude/settings.local.json`, selects built-in sample payloads matching each hook's event and matcher, and spawns `/bin/sh -c <command>` N times with each selected payload on stdin | wrong if: any of the three settings files (including `$CLAUDE_CONFIG_DIR/settings.json` when set) is ignored, payloads are not selected by event and matcher, hooks are not executed via `/bin/sh -c`, or payload bytes are not passed on stdin.

C39 [parameter] `hook-bench` accepts `-n` to set the iteration count N, defaulting to 20 | wrong if: the default iteration count is not 20 or `-n` does not control the number of runs per hook and payload.

C40 [quantity] `hook-bench` computes and reports p50 and p95 wall time using the nearest-rank percentile method | wrong if: p50 or p95 uses linear interpolation, mean, CPU time instead of wall time, or wrong nearest-rank index (`ceil(p/100 * N)` 1-indexed).

C41 [control] `hook-bench` vacuous-truth guard: a hook that exits non-zero, times out (using the hook's settings `timeout`, defaulting to 10 s), or is killed on a sample is reported `REFUSED` with the reason, is not timed, and causes `hook-bench` to exit 1 | wrong if: a failing, timed-out, or signal-killed hook is timed, omits `REFUSED` or the reason, ignores settings `timeout` or uses a default other than 10 s, or exits 0.

C42 [procedure] `hook-bench --wrap` also times each hook through `hookc <name> -- <command>` with `<name>` derived as `hookc init` does, and compares an already-wrapped hook against its inner unwrapped command | wrong if: `--wrap` derives a different `<name>` than `hookc init`, double-wraps an already-wrapped hook instead of comparing against its inner command, or omits either direct or wrapped timing.

C43 [control] Under `hook-bench --wrap`, every wrapped run must produce byte-identical stdout, stderr, and exit code to the direct run on the same payload; any difference is reported `MISMATCH` and causes `hook-bench` to exit 1 | wrong if: differences in stdout, stderr, or exit code between direct and wrapped runs are ignored, normalized, not reported as `MISMATCH`, or do not cause exit 1.

C44 [data] `hook-bench --payload FILE` adds a user-supplied recorded payload file to the benchmarked payloads | wrong if: `--payload FILE` is unsupported, ignored, drops built-in payloads instead of adding the file, or fails to pass the file's bytes on stdin.

C45 [arm] T1 differential test: runs >= 200 synthetic payloads crossed with every reference hook, comparing direct vs through hookc and verifying identical exit code, stdout, and stderr for every pair | wrong if: fewer than 200 synthetic payloads are tested, any reference hook is excluded, or exit code, stdout, or stderr is not compared for byte identity.

C46 [control] T2 fail-open test: covers malformed JSON, oversized stdin (> 4 MiB), unknown event, missing config, corrupt config, missing entry, and bad regex, verifying the real hook runs every time and receives byte-identical stdin | wrong if: any of those seven fail-open cases is omitted, or the test does not confirm both that the real hook executed and that its stdin was byte-identical.

C47 [control] T3 vacuous-truth sentinel test: each reference hook writes a sentinel when it runs; for every (payload, hook) pair the sentinel exists if and only if an independent Python model of the decision order predicts "run", and at least 60 payload-hook pairs must be "run" | wrong if: sentinel existence is not verified as iff against an independent Python model of the decision order, or fewer than 60 payload-hook pairs are "run".

C48 [control] T4 mutation test: tests >= 10 mutants covering trigger matching, fail-open, stdin passthrough, and `hook-bench` rejection; every mutant must make `make test` fail | wrong if: fewer than 10 mutants are tested, any of the four areas lacks a mutant, or any mutant leaves `make test` passing.

C49 [quantity] T5 latency test: `hook-bench` p50 through hookc for a no-match Bash call is < 10 ms | wrong if: `hook-bench` p50 through hookc for a no-match Bash call is >= 10 ms or is measured by a different harness.

C50 [control] T6 build check: builds cleanly with `-Wall -Wextra -Werror`, and the full test suite passes under ASan + UBSan | wrong if: compilation omits `-Wall -Wextra -Werror`, emits warnings/errors, or the full test suite is not run or fails under ASan + UBSan.

C51 [forbidden] Scope cuts: no rule language beyond substring (`contains`) and POSIX ERE (`regex`), no automatic `settings.json` edits, and no events gated beyond `PreToolUse`, `PostToolUse`, and `UserPromptSubmit` (other events always run the real hook) | wrong if: an extra trigger rule language is implemented, any code path automatically edits `settings.json`, or any event outside those three can be skipped.

C52 [procedure] `hookc init` sets starter `event` from the settings event, sets starter `tools` to the matcher's names when the matcher is a plain list such as `Bash` or `Write|Edit`, and leaves `tools` out for an empty, `*`, or regex matcher | wrong if: starter `event` differs from the settings event, a plain single or pipe-separated tool matcher fails to populate `tools`, or an empty, `*`, or regex matcher emits a `tools` key.

C53 [procedure] `hookc init` sets starter `field` to `prompt` for `UserPromptSubmit`, `file_path` when every listed tool is one of `Edit`, `Write`, `MultiEdit`, `Read`, or `NotebookEdit`, and `command` otherwise | wrong if: `UserPromptSubmit` does not get `field = "prompt"`, a hook whose listed tools are all in `{Edit, Write, MultiEdit, Read, NotebookEdit}` does not get `field = "file_path"`, or a hook with any other listed tool or with `tools` omitted gets `file_path` instead of `command`.

C40 manual: nearest-rank p50/p95 is `percentile()` in src/bench.c (sort, 1-based rank ceil(q*n)); wall-clock jitter makes a black-box rank test unreliable, so it is read, not tested.

C50 manual: the Makefile builds every target with -Wall -Wextra -Werror; `make asan` runs the whole suite under ASan + UBSan (2413 passed, 0 failed, 2026-12-03) and CI runs both.

C51 manual: scope cut, held by construction: config.c accepts only the keys event, tools, field, contains, regex; no code opens settings.json for writing (init_mode writes only the new hookc.toml, O_EXCL); EVENTS lists three events and C23 tests the rest run.

## Manual

C40 manual: nearest-rank p50/p95 is `percentile()` in src/bench.c (sort, 1-based rank ceil(q*n)); wall-clock jitter makes a black-box rank test unreliable, so it is read, not tested.
C50 manual: the Makefile builds every target with -Wall -Wextra -Werror; `make asan` runs the whole suite under ASan + UBSan (2413 passed, 0 failed, 2026-12-03) and CI runs both.
C51 manual: scope cut, held by construction: config.c accepts only the keys event, tools, field, contains, regex; no code opens settings.json for writing (init_mode writes only the new hookc.toml, O_EXCL); EVENTS lists three events and C23 tests the rest run.
