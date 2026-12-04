# hookc

A native gate for Claude Code hooks. Your Python or Node hook runs only when a call could concern it; every other call exits in about 1 ms.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/flow-dark.svg">
  <img alt="Claude Code sends the hook event to hookc. No trigger matched: exit 0 in about 3 ms. Trigger matched, or anything hookc is unsure of: exec your hook with the same stdin bytes." src="docs/flow-light.svg" width="100%">
</picture>

## Measured

`hook-bench --wrap -n 50`: a Python `PreToolUse(Bash)` guard on no-match Bash calls, wall time including `sh -c`.

| Machine | Direct p50 | hookc p50 | hookc p95 | Speedup |
| --- | --- | --- | --- | --- |
| Linux, 8 vCPU VPS, Python 3.12 | 36.0 ms | 2.9 ms | 4.2 ms | 12x |
| macOS, M4 Pro, Python 3.15 | 21.6 ms | 4.3 ms | 4.7 ms | 5x |

A heavier hook (imports, a venv, Node) saves more; hookc's own cost stays the same.

## Install

```sh
git clone https://github.com/abhaymettu/hookc && cd hookc
make && make install PREFIX=~/.local     # hookc and hook-bench, libc only
```

## Use

1. See what your hooks cost now:

   ```sh
   hook-bench
   ```

2. Write a starter config from your settings (never edits `settings.json`):

   ```sh
   hookc init
   ```

3. Add triggers to `~/.claude/hookc.toml`: the strings or regexes your hook acts on.

   ```toml
   [guard]
   event = "PreToolUse"
   tools = ["Bash"]
   field = "command"                 # command | file_path | prompt
   contains = ["git push", "rm "]
   regex = ["^sudo[[:space:]]"]      # POSIX extended
   ```

4. Change the hook's line in `settings.json` as `hookc init` printed:

   ```diff
   -  "command": "python3 ~/.claude/hooks/guard.py"
   +  "command": "/home/you/.local/bin/hookc guard -- python3 ~/.claude/hooks/guard.py"
   ```

5. Check the config, then prove the gate changes nothing:

   ```sh
   hookc check
   hook-bench --wrap      # MISMATCH if any output differs through hookc
   ```

## How it decides

hookc exits 0 only when it is certain no trigger matched. It runs your hook when:

1. A trigger matches the decoded field (`tool_input.command`, `tool_input.file_path` or `prompt`).
2. The payload is over 4 MiB, not strict JSON or not UTF-8, or repeats a key it reads.
3. The event is not `PreToolUse`, `PostToolUse` or `UserPromptSubmit`, or differs from the entry's `event`.
4. `hookc.toml` is missing or invalid, or has no entry for the name.

The real command sits after `--` in `settings.json`, so a broken config still reaches it. Your hook gets the exact stdin bytes, so its exit code, stdout and stderr are its own. A tool not in `tools` is skipped.

## The contract

hookc is correct for a hook that does nothing (exit 0, no output) on every call matching none of its triggers. Make triggers a superset of what the hook acts on. `hook-bench --wrap` checks this on sample payloads (`--payload FILE` adds your own recorded ones).

## Tests

`make test` runs 290 synthetic payloads through four reference hooks, directly and through hookc: exit code, stdout and stderr must be byte-identical on all 1,160 pairs. Each hook writes a sentinel when it runs, checked against an independent Python model of the decision order, so a fast result cannot come from skipping a hook that should run. `make asan` repeats the suite under ASan and UBSan; `make mutate` applies 21 mutants and requires every one to fail the suite.

## Limits

- Triggers are substrings and POSIX extended regexes, matched as bytes. `\b` and `\s` are not portable; use `[[:space:]]`.
- Gated events: `PreToolUse`, `PostToolUse`, `UserPromptSubmit`. Others always run the hook.
- macOS and Linux. No Windows.

## Related

[claw-hooks](https://github.com/owayo/claw-hooks) gates calls of chosen programs with its own checker protocol; [claude-hook-replay](https://github.com/EXPLOITER-tech532/claude-hook-replay) profiles simulated hook calls. hookc wraps the hook you already have, benches your real `settings.json` hooks, and ships the differential test that shows the gate changes nothing.

## License

MIT
