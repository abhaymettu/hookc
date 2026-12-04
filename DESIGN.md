# hookc design

hookc is a native gate in front of an existing Claude Code hook. It reads the hook event JSON on stdin, decides in
about a millisecond whether the hook could act on it, and either exits 0 (no trigger matched) or `exec`s the real hook
with the exact stdin bytes. The real hook stays unchanged.

## Contract

hookc is correct for a hook exactly when that hook does nothing (exit 0, empty stdout, empty stderr) on every payload
that matches none of its configured triggers. Under that contract, running a payload through hookc gives the same exit
code, stdout and stderr as running it through the real hook directly.

## Settings line

```
"command": "hookc <name> -- <real hook command words...>"
```

The real command lives on the command line, not in the config, so hookc can always reach it: a missing or broken
`hookc.toml` still runs the real hook. Claude Code passes the command string to `sh -c`; the shell expands the real
command's words before hookc sees them, so a simple command keeps its meaning. A command with shell control operators
(`| & ; < > ( )`, backticks, `$(`, newlines, a leading `VAR=value` assignment or a leading shell keyword) is wrapped as
`sh -c '<command>'` by `hookc init`.

## Config: hookc.toml

Path: `-c <path>` before the name, else `$HOOKC_CONFIG`, else `$HOME/.claude/hookc.toml`.

```toml
[guard]                     # entry name, matched against <name>
event = "PreToolUse"        # optional: PreToolUse, PostToolUse or UserPromptSubmit
tools = ["Bash"]            # optional: tool names; a tool event for another tool is skipped
field = "command"           # command | file_path | prompt
contains = ["rm ", "git push"]   # substring triggers
regex = ["^sudo[[:space:]]"]     # POSIX extended regex triggers
```

- `command` is `tool_input.command`, `file_path` is `tool_input.file_path`, `prompt` is the top-level `prompt`.
- An entry needs `field` and at least one non-empty string in `contains` or `regex`. An entry whose trigger lists
  are both empty or absent is invalid, so (by step 3) its hook always runs until triggers are added; `hookc check`
  reports it.
- TOML subset: `[name]` tables (bare or quoted names), `key = "basic"` or `'literal'` strings, arrays of strings
  (multi-line, trailing comma), `#` comments. Anything else, an unknown key, a duplicate key or table, or a regex that
  does not compile makes the whole config invalid.

## Decision order (run mode)

Each step either decides or passes to the next. "Run" means exec the real hook; "skip" means exit 0 with no output.

1. stdin larger than 4 MiB: run.
2. stdin is not valid UTF-8, not strict RFC 8259 JSON, its top level is not an object, it nests deeper than 64, a
   string holds a lone UTF-16 surrogate, or an object on the read path repeats a key: run.
3. config missing, unreadable or invalid, or no entry for `<name>`: run.
4. `hook_event_name` missing, not a string, not one of PreToolUse, PostToolUse, UserPromptSubmit, or not equal to the
   entry's `event` when set: run.
5. Tool event with `tools` set: `tool_name` missing or not a string: run; not in `tools`: skip.
6. The field is missing, not a string, or holds a NUL after decoding: run.
7. Any `contains` substring occurs in the decoded field, or any `regex` matches it: run. Otherwise skip.

hookc never writes to stdout or stderr in run mode, so its own output can never differ from the real hook's.

## Exec and stdin passthrough

- argv after `--` goes to `execvp`. Nothing after `--`, or no `--`: usage on stderr, exit 1 (there is no hook to run).
- stdin bytes are handed over through a pipe. The parent writes what fits without blocking (O_NONBLOCK); a forked
  writer child writes the rest, then copies any stdin hookc did not read (the tail of an oversized payload), so the
  real hook reads byte-identical input in every case.
- `execvp` failure: message on stderr, exit 127, as a shell would.

## Other modes

- `hookc init [-c path]`: reads `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json`),
  `.claude/settings.json` and `.claude/settings.local.json`, writes a starter `hookc.toml` (refuses to overwrite),
  one entry per distinct (event, matcher, command) for PreToolUse, PostToolUse and UserPromptSubmit hooks not
  already gated by hookc, with empty triggers. It prints, per hook, the settings line to change by hand (`-` old,
  `+` new). It never writes settings.json.
- Entry names: the last word of the command holding a `/` or `.` (else the last word), its directory and extension
  removed, reduced to `[A-Za-z0-9_-]` (`hook` if nothing is left); a name already taken by an earlier hook gets
  `-2`, `-3`, ... in settings order. A command already of the form `hookc [-c path] <name> -- ...` keeps `<name>`.
- Starter values: `event` from the settings event. `tools` lists the matcher's names when it is a plain list such as
  `Bash` or `Write|Edit`; it is left out for an empty, `*` or regex matcher. `field` is `prompt` for
  UserPromptSubmit, `file_path` when every listed tool is one of Edit, Write, MultiEdit, Read, NotebookEdit, and
  `command` otherwise.
- `hookc check [-c path]`: validates the config; exit 1 with the first error, so a typo does not stay hidden behind
  fail-open slowness.

## hook-bench

- Reads the same three settings files. For each hook command and each built-in sample payload its event and matcher
  select, it spawns `/bin/sh -c <command>` N times (`-n`, default 20) with the payload on stdin and reports p50 and
  p95 wall time (nearest rank).
- Vacuous-truth guard: a hook that exits non-zero, times out (settings `timeout`, default 10 s) or is killed on a
  sample is reported REFUSED with the reason, not timed, and hook-bench exits 1.
- `--wrap`: also times the hook through hookc (`hookc <name> -- <command>`, the name derived as `hookc init` does;
  an already wrapped hook is compared against its inner command). Every wrapped run must give byte-identical stdout,
  stderr and exit code to the direct run on the same payload; any difference is reported MISMATCH and hook-bench
  exits 1.
- `--payload FILE` adds a recorded payload of your own.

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
- T5 latency: hook-bench p50 through hookc for a no-match Bash call < 10 ms.
- T6 build: `-Wall -Wextra -Werror` clean; the full suite passes under ASan + UBSan.

## Cuts

No rule language beyond substring and POSIX ERE, no Windows, no automatic settings.json edits, no events beyond the
three above (others always run the real hook).
