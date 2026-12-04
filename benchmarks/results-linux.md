# hookc benchmarks (linux, x86_64)

Linux-6.8.0-151-generic-x86_64-with-glibc2.39; 8 CPUs; Python 3.12.3; Node v26.13.1; cc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0; hookc 0.2.0; 200 runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. Peak RSS: GNU time over 20 runs (floor about 1.1 MiB, its own size).

## Table 1: dispatch, no-match PreToolUse(Bash) guard

| Hook | p50 ms | p95 ms | p99 ms | Peak RSS MiB | p50 / hookc p50 |
| --- | --- | --- | --- | --- | --- |
| python | 29.044 | 38.286 | 43.314 | 10.75 | 25.7 |
| node | 45.138 | 58.575 | 69.368 | 46.12 | 40.0 |
| bash | 4.166 | 5.079 | 5.504 | 3.38 | 3.7 |
| hookc+python | 1.129 | 3.891 | 5.347 | 1.38 | 1 |

## Table 2: compactor

| Log | Mode | Bytes in | Bytes out | Reduction % | Failure recall | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pytest | pytest | 133763 | 1356 | 98.99 | 9/9 | 1.92 | 2.214 |
| cargo | cargo | 81900 | 1191 | 98.55 | 11/11 | 1.702 | 2.256 |
| jest | jest | 101016 | 737 | 99.27 | 7/7 | 1.948 | 3.106 |
| make | make | 57794 | 1997 | 96.54 | 6/6 | 1.448 | 1.993 |
| git-diff | diff | 281507 | 1164 | 99.59 | 13/13 | 2.182 | 2.638 |
| 1mib-mixed | auto | 1123827 | 15845 | 98.59 | 99/99 | 11.987 | 16.317 |
| buried-suite | auto | 2212912 | 3144 | 99.86 | 12/12 | 3.059 | 3.936 |

## Table 3: prefix audit, one 20-request session logged four ways

| Trace | Invalidations | Cause | Reuse | Uncached x ideal | Cost x (Anthropic) | Cost x (OpenAI) | Cost x (Gemini) | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stable | 0 | none | 1 | 1.0 | 1 | 1 | 1 | 5.131 |
| timestamp-in-system | 19 | system-edit | 0.38 | 9.385 | 4.7039 | 4.2066 | 4.2066 | 5.74 |
| tool-reorder | 19 | tool-reorder | 0.0 | 14.525 | 6.9754 | 6.1733 | 6.1733 | 5.065 |
| instructions-prepended | 19 | history-edit | 0.619 | 6.163 | 3.2787 | 2.9726 | 2.9726 | 5.442 |

`prefix-audit --check` on an instruction file (the hook path): p50 1.148 ms.
