#!/usr/bin/env python3
"""Mutation testing: each mutant is one exact edit to src/; the test suite must fail on every one of them (T4, T13, T17: claims C132 C141 C145 C172)."""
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
    ("trigger", "hookc.c", "if (rc != REG_NOMATCH || err != 0) return 1;", "if (rc == REG_NOMATCH || err != 0) return 1;"),
    ("trigger", "config.c", "{REG_EXTENDED | REG_NOSUB, REG_EXTENDED | REG_NOSUB | REG_NEWLINE}",
     "{REG_NOSUB, REG_NOSUB | REG_NEWLINE}"),
    ("trigger", "hookc.c", "listed |= jstr_is(tool, e->tools.v[i]);", "listed = 1;"),
    ("trigger", "hookc.c", "if (e->event && kind_parse(e->event) != row->kind && strcmp(e->event, row->event) != 0) goto out;", ""),
    ("event", "hookc.c", "if (e->event && kind_parse(e->event) != row->kind && strcmp(e->event, row->event) != 0) goto out;",
     "if (e->event && kind_parse(e->event) != row->kind) goto out;"),
    ("trigger", "json.c", "dup = key_cmp(&v[i - 1], &v[i]) == 0;", "dup = 0;"),
    ("trigger", "json.c", "if (cp >= 0xDC00 && cp <= 0xDFFF) goto fail;", ""),
    ("fail-open", "hookc.c", "if (json_parse(buf, len, &root) != 0) return RUN;", "if (json_parse(buf, len, &root) != 0) return SKIP;"),
    ("fail-open", "hookc.c", "if (oversized || !cfg_path || !name) return RUN;", "if (!cfg_path || !name) return RUN;"),
    ("fail-open", "hookc.c", "if (config_load(cfg_path, &cfg, err, sizeof(err)) != 0) return RUN;",
     "if (config_load(cfg_path, &cfg, err, sizeof(err)) != 0) return SKIP;"),
    ("fail-open", "hookc.c", "if (!(row = event_resolve(root, e->runtime, field))) goto out;",
     "if (!(row = event_resolve(root, e->runtime, field))) { d = SKIP; goto out; }"),
    ("fail-open", "hookc.c", "int d = e ? decide_payload(buf, len, e) : RUN;", "int d = e ? decide_payload(buf, len, e) : SKIP;"),
    ("fail-open", "runtime.c", "if (cur->type != J_STR || memchr(cur->str, '\\0', cur->len)) return P_DOUBT;",
     "if (cur->type != J_STR) return P_DOUBT;"),
    ("rows", "runtime.c", "if (json_member(root, r->event_key, &ev) != 1 || !jstr_is(ev, r->event)) continue;",
     "if (json_member(root, r->event_key, &ev) != 1 || ev->type != J_STR) continue;"),
    ("rows", "runtime.c", "if (runtime && strcmp(runtime, r->runtime) != 0) continue;", ""),
    ("rows", "runtime.c", "if (hit && !rows_agree(hit, r, field)) return NULL;", ""),
    # Dropping the tool comparison alone is an equivalent mutant: no two rows share kind and field paths but differ
    # in tool path. Agreement on kind alone is not: a payload holding both event members then reads the first row.
    ("rows", "runtime.c", "if (a->kind != b->kind || !same_str(a->tool, b->tool)) return 0;",
     "if (a->kind == b->kind) return 1;"),
    ("rows", "runtime.c", "if (cur->type != J_OBJ || json_has_dup_keys(cur) != 0) return P_DOUBT;",
     "if (cur->type != J_OBJ) return P_DOUBT;"),
    ("paths", "hookc.c", "for (int k = 0; k < MAX_PATHS && row->field[field][k]; k++) {",
     "for (int k = 0; k < 1 && row->field[field][k]; k++) {"),
    ("paths", "hookc.c", "if (r == P_DOUBT) goto out;", "if (r == P_DOUBT) continue;"),
    ("paths", "hookc.c", "for (int k = 0; k < n; k++)", "for (int k = 0; k < 1; k++)"),
    ("paths", "hookc.c", "if (row->tool && e->has_tools) {",
     "if (!row->tool && e->has_tools) { d = SKIP; goto out; }\n    if (row->tool && e->has_tools) {"),
    ("skip-out", "hookc.c", "if (d == SKIP && e->skip_stdout && e->skip_stdout[0] && write_all(",
     "if (d == SKIP && e->skip_stdout && e->skip_stdout[0] && 0 && write_all("),
    ("config", "config.c", "access(legacy, F_OK) == 0 && strlen(legacy) < cap) {", "0) {"),
    ("config", "config.c", "if (xdg && xdg[0] == '/')", "if (xdg && xdg[0])"),
    ("config", "config.c", "if (e->runtime && !runtime_find(e->runtime))", "if (0)"),
    ("config", "runtime.c", "if ((!runtime || strcmp(runtime, EVENT_ROWS[i].runtime) == 0) && strcmp(event, EVENT_ROWS[i].event) == 0)",
     "if (strcmp(event, EVENT_ROWS[i].event) == 0)"),
    ("init", "settings.c", '!(json_member(named, "enabled", &hooks) == 1 && hooks->type == J_FALSE)', "1"),
    ("init", "settings.c", "} else if (rt->layout != L_GROUPED) {", "} else if (0) {"),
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
    ("dispatch", "hookc.c", "if (argc >= 2 && !dd) {", "if (argc >= 2) {"),
    ("guard", "compact.c", "if (word_at(s, n, i, *g)) return 1;", "if (0 && word_at(s, n, i, *g)) return 1;"),
    ("guard", "compact.c", "if (q[-1] == '.' || q[-1] == '/') return 1;", "if (q[-1] == '/') return 1;"),
    ("guard", "compact.c", "return guarded ? C_NONE : c;", "return c;"),
    ("escapes", "compact.c", "if (j < n && b[j] >= 0x40 && b[j] <= 0x7E) end = j + 1;",
     "if (j < n && b[j] >= 0x40 && b[j] <= 0x7E) end = j;"),
    ("escapes", "compact.c", "if (b[j] == 0x07) {", "if (0) {"),
    ("cr-pieces", "compact.c", "if (pieces && has_guard_raw(s + last_a, last_n)) push(L, s + last_a, last_n, NULL);",
     "if (0) push(L, s + last_a, last_n, NULL);"),
    ("runs", "compact.c", '"[... %zu similar lines collapsed ...]", run - 2);', '"[... %zu similar lines collapsed ...]", run - 3);'),
    ("runs", "compact.c", "if (count < 4) {", "if (count < 1) {"),
    ("fail-open", "compact.c", "if (more || len > MAX_STDIN || memchr(buf, '\\0', len) || !utf8_valid(buf, len)) {",
     "if (more || len > MAX_STDIN) {"),
    ("fail-open", "compact.c", 'if (json_member(root, "tool_name", &tool) != 1 || !jstr_eq(tool, "Bash")) goto out;', ""),
    ("hook-shape", "compact.c", 'int f = key_is(m, "stdout") ? 0 : key_is(m, "stderr") ? 1 : -1;',
     'int f = key_is(m, "stdout") ? 0 : -1;'),
    ("patterns", "audit.c", "m->end = p + 8;", "m->end = p + 5;"),
    ("patterns", "audit.c", "if (d - e >= 2) {", "if (d - e >= 6) {"),
    ("patterns", "audit.c", "m->end = nl ? (size_t)(nl - s) : n;", "m->end = p + 3;"),
    ("lcp", "audit.c", "while (L < m && prev.c.p[L] == cur.c.p[L]) L++;", "while (L + 1 < m && prev.c.p[L] == cur.c.p[L]) L++;"),
    ("lcp", "audit.c", 'json_emit(&r->c, v, "cache_control");', "json_emit(&r->c, v, NULL);"),
    ("lcp", "audit.c", "int model_change = prev.model && cur.model &&",
     "int model_change = 0 &&"),
    ("lcp", "audit.c", 'cause = re ? "tool-reorder" : "tool-change";', 'cause = re ? "tool-change" : "tool-reorder";'),
    ("cost", "audit.c", "t.actual += o->price.read * (double)L + o->price.write * (double)(cn - L);",
     "t.actual += o->price.write * (double)L + o->price.read * (double)(cn - L);"),
    ("refusal", "audit.c", "if (t < 0 || (t == 1 && tools->type != J_ARR)) goto out;", "if (t < 0) goto out;"),
    ("refusal", "audit.c", "return rc == 1;", "return rc;"),
    ("refusal", "audit.c",
     "} else if (text.n > MAX_STDIN || (text.n && (memchr(text.p, '\\0', text.n) || !utf8_valid(text.p, text.n)))) {",
     "} else if (text.n > MAX_STDIN || (text.n && (!utf8_valid(text.p, text.n)))) {"),
    ("audit", "audit.c", "(prev.model_len != cur.model_len || memcmp(prev.model, cur.model, cur.model_len) != 0)",
     "strcmp(prev.model, cur.model) != 0"),
    ("settings", "settings.c", 'if (len > MAX_SETTINGS) fprintf(stderr, "hookc: %s is over 4 MiB, skipped\\n", label);', ""),
    ("bench", "bench.c", "if (np == MAX_PAYLOADS) {", "if (0) {"),
    # Audit 2026-12-05 (C193 to C196): each mutant restores one fixed defect.
    ("fail-open", "hookc.c", "if (rc != REG_NOMATCH || err != 0) return 1;", "if (rc == 0) return 1;"),
    ("trigger", "config.c", "REG_EXTENDED | REG_NOSUB | REG_NEWLINE}", "REG_EXTENDED | REG_NOSUB}"),
    ("fail-open", "config.c", "if (e->has_tools && e->tools.n == 0) return", "if (0) return"),
    ("init", "hookc.c", "fputc(*p < 0x20 || *p == 0x7f ? ' ' : *p, f);", "fputc(*p, f);"),
    ("fail-open", "hookc.c", "if (sigemptyset(&dfl.sa_mask) != 0 || sigaction(SIGCHLD, &dfl, &caller) != 0) {",
     "if (sigemptyset(&dfl.sa_mask) != 0 || sigaction(SIGCHLD, NULL, &caller) != 0) {"),
]


def build(src, out):
    common = [os.path.join(src, f) for f in ("json.c", "config.c", "settings.c", "runtime.c")]
    for prog, mains in (("hookc", ("hookc.c", "compact.c", "audit.c")), ("hook-bench", ("bench.c",))):
        cmd = ["cc"] + FLAGS + ["-o", os.path.join(out, prog)] + [os.path.join(src, m) for m in mains] + common + ["-lm"]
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
            # compact.c and audit.c are reached only by their subcommands, so their mutants run the layer steps.
            steps = ["--steps", "layers"] if fname in ("compact.c", "audit.c") else []
            p = subprocess.run([sys.executable, os.path.join(ROOT, "test", "run_tests.py"), "--bin", tmp,
                                "--fail-fast", "--no-latency"] + steps, capture_output=True, text=True)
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
