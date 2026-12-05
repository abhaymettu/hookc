# hookc benchmarks (macos, arm64)

macOS-26.5.2-arm64-arm-64bit-Mach-O; 12 CPUs; Python 3.15.2; Node v26.13.0; Apple clang version 21.0.0 (clang-2100.1.1.101); hookc 0.2.1; 200 runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. Peak RSS: ru_maxrss from wait4.

## Table 1: dispatch, no-match pre-tool shell guard (Claude Code payload)

| Hook | p50 ms | p95 ms | p99 ms | Peak RSS MiB | p50 / hookc p50 |
| --- | --- | --- | --- | --- | --- |
| python | 18.549 | 20.182 | 20.414 | 15.19 | 10.5 |
| node | 44.937 | 48.768 | 49.75 | 40.98 | 25.5 |
| bash | 4.536 | 4.821 | 4.941 | 2.67 | 2.6 |
| hookc+python | 1.759 | 2.312 | 2.555 | 1.44 | 1 |

## Table 2: compactor

| Log | Mode | Bytes in | Bytes out | Reduction % | Failure recall | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pytest | pytest | 133763 | 1356 | 98.99 | 9/9 | 2.071 | 2.532 |
| cargo | cargo | 81900 | 1191 | 98.55 | 11/11 | 1.965 | 2.318 |
| jest | jest | 101016 | 737 | 99.27 | 7/7 | 2.058 | 2.492 |
| make | make | 57794 | 1997 | 96.54 | 6/6 | 1.888 | 2.361 |
| git-diff | diff | 281507 | 1164 | 99.59 | 13/13 | 1.916 | 2.051 |
| 1mib-mixed | auto | 1123827 | 15845 | 98.59 | 99/99 | 4.576 | 5.01 |
| buried-suite | auto | 2212912 | 3144 | 99.86 | 12/12 | 2.243 | 2.992 |

## Table 3: prefix audit, one 20-request session logged four ways

| Trace | Invalidations | Cause | Reuse | Uncached x ideal | Cost x (Anthropic) | Cost x (OpenAI) | Cost x (Gemini) | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stable | 0 | none | 1 | 1.0 | 1 | 1 | 1 | 3.496 |
| timestamp-in-system | 19 | system-edit | 0.38 | 9.385 | 4.7039 | 4.2066 | 4.2066 | 3.128 |
| tool-reorder | 19 | tool-reorder | 0.0 | 14.525 | 6.9754 | 6.1733 | 6.1733 | 3.149 |
| instructions-prepended | 19 | history-edit | 0.619 | 6.163 | 3.2787 | 2.9726 | 2.9726 | 3.226 |

`prefix-audit --check` on an instruction file (the hook path): p50 1.882 ms.
