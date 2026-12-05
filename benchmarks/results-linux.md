# hookc benchmarks (linux, x86_64)

Linux-6.8.0-151-generic-x86_64-with-glibc2.39; 8 CPUs; Python 3.12.3; Node v26.13.1; cc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0; hookc 0.2.1; 200 runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. Peak RSS: GNU time over 20 runs (floor about 1.1 MiB, its own size).

## Table 1: dispatch, no-match pre-tool shell guard (Claude Code payload)

| Hook | p50 ms | p95 ms | p99 ms | Peak RSS MiB | p50 / hookc p50 |
| --- | --- | --- | --- | --- | --- |
| python | 30.51 | 37.856 | 40.119 | 10.75 | 30.3 |
| node | 45.452 | 56.195 | 58.548 | 45.87 | 45.1 |
| bash | 6.646 | 8.309 | 8.786 | 3.5 | 6.6 |
| hookc+python | 1.008 | 1.398 | 1.717 | 1.38 | 1 |

## Table 2: compactor

| Log | Mode | Bytes in | Bytes out | Reduction % | Failure recall | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pytest | pytest | 133763 | 1356 | 98.99 | 9/9 | 2.438 | 3.669 |
| cargo | cargo | 81900 | 1191 | 98.55 | 11/11 | 1.66 | 2.486 |
| jest | jest | 101016 | 737 | 99.27 | 7/7 | 2.145 | 2.843 |
| make | make | 57794 | 1997 | 96.54 | 6/6 | 1.987 | 2.776 |
| git-diff | diff | 281507 | 1164 | 99.59 | 13/13 | 2.347 | 3.164 |
| 1mib-mixed | auto | 1123827 | 15845 | 98.59 | 99/99 | 12.51 | 17.119 |
| buried-suite | auto | 2212912 | 3144 | 99.86 | 12/12 | 2.956 | 4.627 |

## Table 3: prefix audit, one 20-request session logged four ways

| Trace | Invalidations | Cause | Reuse | Uncached x ideal | Cost x (Anthropic) | Cost x (OpenAI) | Cost x (Gemini) | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stable | 0 | none | 1 | 1.0 | 1 | 1 | 1 | 5.005 |
| timestamp-in-system | 19 | system-edit | 0.38 | 9.385 | 4.7039 | 4.2066 | 4.2066 | 5.22 |
| tool-reorder | 19 | tool-reorder | 0.0 | 14.525 | 6.9754 | 6.1733 | 6.1733 | 5.327 |
| instructions-prepended | 19 | history-edit | 0.619 | 6.163 | 3.2787 | 2.9726 | 2.9726 | 5.342 |

`prefix-audit --check` on an instruction file (the hook path): p50 1.195 ms.
