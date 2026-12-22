# hookc 0.3.0 on two clean 4 vCPU machines, 22 December 2026

`make bench` at commit `bf17363`, 200 runs per arm, on two rented machines started for this run. These are the tables the benchmark printed. The headline tables in this folder are from the 8 vCPU server and the M4 Pro.

## Dedicated cores

Linux-7.0.0-38-generic-x86_64-with-glibc2.36; 4 CPUs; Python 3.11.2; Node v24.22.1; cc (Debian 12.2.0-14+deb12u1) 12.2.0; hookc 0.3.0; 200 runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. Peak RSS: GNU time over 20 runs (floor about 1.1 MiB, its own size).

### Table 1: dispatch, no-match pre-tool shell guard (Claude Code payload)

| Hook | p50 ms | p95 ms | p99 ms | Peak RSS MiB | p50 / hookc p50 |
| --- | --- | --- | --- | --- | --- |
| python | 49.952 | 51.343 | 52.853 | None | 54.9 |
| node | 23.978 | 26.598 | 27.4 | None | 26.3 |
| bash | 19.799 | 20.323 | 20.757 | None | 21.8 |
| hookc+python | 0.91 | 0.945 | 1.001 | None | 1 |

### Table 2: compactor

| Log | Mode | Bytes in | Bytes out | Reduction % | Failure recall | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pytest | pytest | 133763 | 1356 | 98.99 | 9/9 | 1.534 | 1.59 |
| cargo | cargo | 81900 | 1191 | 98.55 | 11/11 | 1.391 | 1.446 |
| jest | jest | 101016 | 737 | 99.27 | 7/7 | 1.44 | 1.497 |
| make | make | 57794 | 1997 | 96.54 | 6/6 | 1.218 | 1.312 |
| git-diff | diff | 281507 | 1164 | 99.59 | 13/13 | 1.507 | 1.57 |
| 1mib-mixed | auto | 1123827 | 15845 | 98.59 | 99/99 | 6.235 | 6.528 |
| buried-suite | auto | 2212912 | 3144 | 99.86 | 12/12 | 1.843 | 2.542 |

### Table 3: prefix audit, one 20-request session logged four ways

| Trace | Invalidations | Cause | Reuse | Uncached x ideal | Cost x (Anthropic) | Cost x (OpenAI) | Cost x (Gemini) | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stable | 0 | none | 1 | 1.0 | 1 | 1 | 1 | 3.045 |
| timestamp-in-system | 19 | system-edit | 0.38 | 9.385 | 4.7039 | 4.2066 | 4.2066 | 2.985 |
| tool-reorder | 19 | tool-reorder | 0.0 | 14.525 | 6.9754 | 6.1733 | 6.1733 | 2.961 |
| instructions-prepended | 19 | history-edit | 0.619 | 6.163 | 3.2787 | 2.9726 | 2.9726 | 3.024 |

`prefix-audit --check` on an instruction file (the hook path): p50 0.956 ms.

## Shared cores

Linux-7.0.0-38-generic-x86_64-with-glibc2.36; 4 CPUs; Python 3.11.2; Node v24.22.1; cc (Debian 12.2.0-14+deb12u1) 12.2.0; hookc 0.3.0; 200 runs per arm. Inputs: `benchmarks/gen.py` (fixed seed). Latency includes process spawn. Peak RSS: GNU time over 20 runs (floor about 1.1 MiB, its own size).

### Table 1: dispatch, no-match pre-tool shell guard (Claude Code payload)

| Hook | p50 ms | p95 ms | p99 ms | Peak RSS MiB | p50 / hookc p50 |
| --- | --- | --- | --- | --- | --- |
| python | 68.083 | 90.865 | 92.31 | None | 76.5 |
| node | 30.467 | 53.298 | 54.759 | None | 34.2 |
| bash | 28.806 | 50.177 | 50.78 | None | 32.4 |
| hookc+python | 0.89 | 0.985 | 1.038 | None | 1 |

### Table 2: compactor

| Log | Mode | Bytes in | Bytes out | Reduction % | Failure recall | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pytest | pytest | 133763 | 1356 | 98.99 | 9/9 | 2.436 | 2.66 |
| cargo | cargo | 81900 | 1191 | 98.55 | 11/11 | 1.967 | 2.111 |
| jest | jest | 101016 | 737 | 99.27 | 7/7 | 2.232 | 2.485 |
| make | make | 57794 | 1997 | 96.54 | 6/6 | 1.877 | 2.03 |
| git-diff | diff | 281507 | 1164 | 99.59 | 13/13 | 2.012 | 2.258 |
| 1mib-mixed | auto | 1123827 | 15845 | 98.59 | 99/99 | 15.956 | 16.68 |
| buried-suite | auto | 2212912 | 3144 | 99.86 | 12/12 | 3.366 | 5.741 |

### Table 3: prefix audit, one 20-request session logged four ways

| Trace | Invalidations | Cause | Reuse | Uncached x ideal | Cost x (Anthropic) | Cost x (OpenAI) | Cost x (Gemini) | p50 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| stable | 0 | none | 1 | 1.0 | 1 | 1 | 1 | 6.685 |
| timestamp-in-system | 19 | system-edit | 0.38 | 9.385 | 4.7039 | 4.2066 | 4.2066 | 6.608 |
| tool-reorder | 19 | tool-reorder | 0.0 | 14.525 | 6.9754 | 6.1733 | 6.1733 | 6.45 |
| instructions-prepended | 19 | history-edit | 0.619 | 6.163 | 3.2787 | 2.9726 | 2.9726 | 4.338 |

`prefix-audit --check` on an instruction file (the hook path): p50 0.668 ms.
