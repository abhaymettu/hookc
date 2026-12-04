# hookc design

hookc is one C99 binary (libc only) with three jobs on the path between a coding agent and its model:

- the gate (run mode, below): a native gate in front of an existing Claude Code hook. It reads the hook event JSON on
  stdin, decides in about a millisecond whether the hook could act on it, and either exits 0 (no trigger matched) or
  `exec`s the real hook with the exact stdin bytes. The real hook stays unchanged.
- `hookc compact`: shortens build, test and diff output before it enters the model's context, and never removes a
  line that could carry a failure (Compactor, below).
- `hookc prefix-audit`: finds what breaks prompt-cache prefix reuse in instruction files and in logged API request
  sequences, and prices the loss (Prefix audit, below).

Subcommand dispatch keeps every v0.1 settings line working: `init`, `check`, `compact` and `prefix-audit` are
subcommands only when no argument is exactly `--`. A run-mode line always holds `--`, so an entry named `compact` or
`prefix-audit` still gates its hook.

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

## Compactor: hookc compact

```
cmd 2>&1 | hookc compact [--mode auto|pytest|cargo|jest|make|diff]     # filter: stdin to stdout
hookc compact --hook [--mode M]                                         # PostToolUse hook
```

The compactor removes only two kinds of line: copies of an identical line, and pass-shaped lines of a known tool
(`Compiling x`, `test a ... ok`, `t.py::t PASSED`). Every removal is counted in a marker line. A line holding a guard
word or a `file:line` location is never removed unless it is an identical copy of a line that stays. It reads no
model, no network and no config.

### Fail-open

- Filter: stdin over 4 MiB (4,194,304 bytes), not valid UTF-8 (the gate's UTF-8 rule, C16), or holding a NUL byte is
  copied to stdout byte for byte, the bytes past 4 MiB included. Exit 0; exit 1 only when stdout cannot be written.
- Hook: anything other than a strict-JSON PostToolUse event (the gate's step 2 rules) for tool `Bash`, whose
  `tool_response` is an object with no repeated key holding a `stdout` or `stderr` string, prints nothing and exits 0,
  so the model sees the original output. A string holding a NUL is left as it is. When compaction changes neither
  string, nothing is printed. Otherwise hookc prints
  `{"hookSpecificOutput":{"hookEventName":"PostToolUse","updatedToolOutput":R}}` and a newline, where R is `tool_response`
  re-emitted with every member in its original order and only `stdout` and `stderr` replaced by their compacted
  text. Keeping R's shape matters: Claude Code ignores an `updatedToolOutput` that does not match the tool's output
  shape. The hook always exits 0, so it can never block.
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
optional `model`. A Claude Code session transcript does not hold the system prompt or tools, so it is not a trace.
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
- `--check FILE`: for a SessionStart or PreToolUse hook. Findings: the summary line on stderr, exit 1 (Claude Code
  shows it and continues). Clean, unreadable or refused: exit 0 with nothing on stdout. Never exit 2, which a
  PreToolUse hook reads as a block.

## Benchmarks (`make bench`)

`benchmarks/run.py` writes `benchmarks/results-<os>.json` and `benchmarks/results-<os>.md` from one run. Inputs are
generated by `benchmarks/gen.py` from a fixed seed with its own PRNG, so every byte count, reduction and recall figure
is identical on every machine; latencies are measured.

- Table 1, dispatch: the same no-match `PreToolUse(Bash)` guard as a Python, Node and Bash hook, and hookc in front
  of the Python one: p50, p95, p99 wall time and peak RSS over N runs, speedup = interpreter p50 / hookc p50.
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
- T5 latency: hook-bench p50 through hookc for a no-match Bash call < 10 ms.
- T6 build: `-Wall -Wextra -Werror` clean; the full suite passes under ASan + UBSan.
- T7 compactor differential: `test/compact_oracle.py`, an independent Python model of the compactor steps, gives
  byte-identical output to `hookc compact` on every generated log and every adversarial case, in every mode.
- T8 compactor recall: on the generated families and the buried-failure suite, every planted failure line is in the
  output verbatim, and the run removes at least one line (a vacuous-truth guard: recall on an untouched log proves
  nothing).
- T9 compactor fail-open: over 4 MiB, invalid UTF-8 and NUL input come out byte-identical; malformed, oversized,
  non-PostToolUse, non-Bash, duplicate-key and NUL-string hook payloads print nothing and exit 0; a compacted hook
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

## Cuts

No rule language beyond substring and POSIX ERE, no Windows, no automatic settings.json edits, no events beyond the
three above (others always run the real hook). The compactor has no config, no model and no summarizing: it removes copies and pass-shaped
lines and nothing else. The prefix audit reads request logs; it does not capture them, count real tokens or call a
provider.
