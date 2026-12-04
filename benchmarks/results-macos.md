# hookc benchmarks (macos, arm64)

macOS-26.5.2-arm64-arm-64bit-Mach-O; 12 CPUs; Python 3.15.2; Node v26.13.0; Apple clang version 21.0.0 (clang-2100.1.1.101); hookc 0.2.0; 200 runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. Peak RSS: ru_maxrss from wait4.

## Table 1: dispatch, no-match PreToolUse(Bash) guard

| Hook | p50 ms | p95 ms | p99 ms | Peak RSS MiB | p50 / hookc p50 |
| --- | --- | --- | --- | --- | --- |
| python | 19.704 | 21.556 | 22.722 | 15.17 | 11.6 |
| node | 49.784 | 53.408 | 54.477 | 40.97 | 29.3 |
| bash | 3.609 | 4.158 | 4.743 | 1.95 | 2.1 |
| hookc+python | 1.702 | 2.046 | 2.252 | 1.44 | 1 |

## Table 2: compactor

| Log | Mode | Bytes in | Bytes out | Reduction % | Failure recall | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pytest | pytest | 133763 | 1356 | 98.99 | 9/9 | 2.119 | 2.574 |
| cargo | cargo | 81900 | 1191 | 98.55 | 11/11 | 1.892 | 2.145 |
| jest | jest | 101016 | 737 | 99.27 | 7/7 | 1.967 | 2.121 |
| make | make | 57794 | 1997 | 96.54 | 6/6 | 1.967 | 2.555 |
| git-diff | diff | 281507 | 1164 | 99.59 | 13/13 | 1.935 | 2.196 |
| 1mib-mixed | auto | 1123827 | 15845 | 98.59 | 99/99 | 4.601 | 5.205 |
| buried-suite | auto | 2212912 | 3144 | 99.86 | 12/12 | 2.215 | 2.663 |

## Table 3: prefix audit, one 20-request session logged four ways

| Trace | Invalidations | Cause | Reuse | Uncached x ideal | Cost x (Anthropic) | Cost x (OpenAI) | Cost x (Gemini) | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stable | 0 | none | 1 | 1.0 | 1 | 1 | 1 | 3.415 |
| timestamp-in-system | 19 | system-edit | 0.38 | 9.385 | 4.7039 | 4.2066 | 4.2066 | 3.145 |
| tool-reorder | 19 | tool-reorder | 0.0 | 14.525 | 6.9754 | 6.1733 | 6.1733 | 3.014 |
| instructions-prepended | 19 | history-edit | 0.619 | 6.163 | 3.2787 | 2.9726 | 2.9726 | 3.157 |

`prefix-audit --check` on an instruction file (the hook path): p50 1.78 ms.
