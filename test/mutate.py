#!/usr/bin/env python3
"""Mutation testing: each mutant is one exact edit to src/; the test suite must fail on every one of them (C48)."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLAGS = ["-O2", "-std=c99", "-D_DEFAULT_SOURCE", "-D_POSIX_C_SOURCE=200809L", "-D_DARWIN_C_SOURCE", "-Wall", "-Wextra"]

# (area, file, original, mutated)
MUTANTS = [
    ("trigger", "hookc.c", "if (strstr(s, e->contains.v[i])) return 1;", "if (0 && strstr(s, e->contains.v[i])) return 1;"),
    ("trigger", "hookc.c", "int hit = regexec(&re, s, 0, NULL, 0) == 0;", "int hit = regexec(&re, s, 0, NULL, 0) != 0;"),
    ("trigger", "hookc.c", "if (regcomp(&re, e->regex.v[i], REG_EXTENDED | REG_NOSUB) != 0) return 1;",
     "if (regcomp(&re, e->regex.v[i], REG_NOSUB) != 0) return 1;"),
    ("trigger", "hookc.c", "listed |= jstr_is(tool, e->tools.v[i]);", "listed = 1;"),
    ("trigger", "hookc.c", "if (e->event && !jstr_is(ev, e->event)) goto out;", ""),
    ("trigger", "json.c", "dup = key_cmp(&v[i - 1], &v[i]) == 0;", "dup = 0;"),
    ("trigger", "json.c", "if (cp >= 0xDC00 && cp <= 0xDFFF) goto fail;", ""),
    ("fail-open", "hookc.c", "if (json_parse(buf, len, &root) != 0) return RUN;", "if (json_parse(buf, len, &root) != 0) return SKIP;"),
    ("fail-open", "hookc.c", "if (oversized || !cfg_path || !name) return RUN;", "if (!cfg_path || !name) return RUN;"),
    ("fail-open", "hookc.c", "if (config_load(cfg_path, &cfg, err, sizeof(err)) != 0) return RUN;",
     "if (config_load(cfg_path, &cfg, err, sizeof(err)) != 0) return SKIP;"),
    ("fail-open", "hookc.c", 'if (!tool_event && !jstr_is(ev, "UserPromptSubmit")) goto out;',
     'if (!tool_event && !jstr_is(ev, "UserPromptSubmit")) { d = SKIP; goto out; }'),
    ("fail-open", "hookc.c", "int d = e ? decide_payload(buf, len, e) : RUN;", "int d = e ? decide_payload(buf, len, e) : SKIP;"),
    ("fail-open", "hookc.c", "if (field->type != J_STR || memchr(field->str, '\\0', field->len)) goto out;",
     "if (field->type != J_STR) goto out;"),
    ("fail-open", "json.c", "if (!valid_utf8(b, len)) return -1;", ""),
    ("fail-open", "json.c", "if (++ps->depth > JSON_MAX_DEPTH) return -1;", "if (++ps->depth > JSON_MAX_DEPTH + 1) return -1;"),
    ("fail-open", "config.c", 'if (!bit) return fail(r, "unknown key %s", key);',
     "if (!bit) { while (r->p < r->end && *r->p != '\\n') r->p++; return 0; }"),
    ("stdin", "hookc.c", "if (write_all(pfd[1], buf + off, len - off) == 0 && more) {",
     "if (write_all(pfd[1], buf + off, (len - off) / 2) == 0 && more) {"),
    ("stdin", "hookc.c", "if (r <= 0 || write_all(pfd[1], chunk, (size_t)r) != 0) break;", "break;"),
    ("bench", "bench.c", 'else if (r->code != 0) snprintf(buf, cap, "exit %d", r->code);', ""),
    ("bench", "bench.c", "if (what) {", "if (0 && what) {"),
    ("bench", "bench.c", 'if (r->timed_out) snprintf(buf, cap, "timed out");\n    else if (r->sig)',
     "if (0) {}\n    else if (0)"),
]


def build(src, out):
    common = [os.path.join(src, f) for f in ("json.c", "config.c", "settings.c")]
    for prog, main, libs in (("hookc", "hookc.c", []), ("hook-bench", "bench.c", ["-lm"])):
        cmd = ["cc"] + FLAGS + ["-o", os.path.join(out, prog), os.path.join(src, main)] + common + libs
        subprocess.run(cmd, check=True, capture_output=True)


def main():
    only = {int(a) for a in sys.argv[1:]}  # optional mutant numbers, for a quick rerun
    killed = 0
    for i, (area, fname, orig, mutated) in enumerate(MUTANTS, 1):
        if only and i not in only:
            continue
        tmp = tempfile.mkdtemp(prefix="hookc-mutant-")
        try:
            src = os.path.join(tmp, "src")
            shutil.copytree(os.path.join(ROOT, "src"), src)
            path = os.path.join(src, fname)
            text = open(path).read()
            if text.count(orig) != 1:
                print(f"mutant {i}: original text found {text.count(orig)} times in {fname}")
                return 2
            open(path, "w").write(text.replace(orig, mutated))
            build(src, tmp)
            p = subprocess.run([sys.executable, os.path.join(ROOT, "test", "run_tests.py"), "--bin", tmp,
                                "--fail-fast", "--no-latency"], capture_output=True, text=True)
            dead = p.returncode != 0
            killed += dead
            first = next((l for l in p.stdout.splitlines() if l.startswith("FAIL")), "survived")
            print(f"mutant {i:2d} [{area:9s}] {'killed' if dead else 'SURVIVED'}: {fname}: {orig[:60]!r} -> {first}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    total = len(only) if only else len(MUTANTS)
    print(f"{killed}/{total} mutants killed")
    return 0 if killed == total else 1


if __name__ == "__main__":
    sys.exit(main())
