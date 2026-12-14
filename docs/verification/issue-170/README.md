# Source-file prefetch verification

## Two-file latency

On 14 December 2026, the hosted client ran the same dataset search and two
sequential one-row CSV reads against retained price and industrial production
fixtures. Both runs used the default six-second file interval, a 50 ms mock
response delay and a fixed 15-second gap between search and the first read.
Each run started with empty caches, then repeated both reads. Timings are wall
clock milliseconds for one sample on Python 3.12.

| Profile | Search | First two reads | Repeat two reads | File requests |
| --- | ---: | ---: | ---: | ---: |
| Base `6a05d1b` | 52.1 | 6,053.5 | 1.1 | 2 |
| Prefetch with queue size 2 | 52.2 | 2.4 | 1.2 | 2 |

Both profiles returned identical snapshot hashes for both sources. The first
reads were served from warmed files in the prefetch run. The 15-second selection
gap is excluded from both timings. This measures the wait after callers select
files from search results. Actual benefit depends on when they ask for the file
and whether it is still cached.

With the same six-second download pacing and 15-second selection gap, one
live run per profile searched for `tüketici fiyat endeksi` and read the first
row of `DF_TUFE_SDMX_TT01+V1.0` and `DF_TUFE_SDMX_TT04+V1.0`.

| Live profile | Search | First two reads | Repeat two reads |
| --- | ---: | ---: | ---: |
| Prefetch disabled | 1,729 ms | 6,460 ms | 23 ms |
| Prefetch with queue size 2 | 1,823 ms | 32 ms | 14 ms |

The two profiles returned identical snapshot hashes for both datasets. The
enabled run recorded two prefetch hits and zero misses. The first attempt to
run this experiment timed out while connecting to the catalog.

To repeat the offline comparison:

```sh
PYTHONPATH=src python docs/verification/issue-170/benchmark.py 0
PYTHONPATH=src python docs/verification/issue-170/benchmark.py 2
```

## Upstream and cache checks

The offline tests use a fake clock to check both pacing intervals on the stdio
and hosted clients. The mock rejects requests inside either interval. The test
mixes a speculative download, a redirect, an HTTP retry and a foreground
download that overtakes queued work.

The tests also cover joining an in-flight public file by stable ID, preserving
verified source metadata after a download URL rotates, disconnect and shutdown
cancellation, byte-budget eviction, startup warming, and the disabled mode.
The hosted prefetch task runs in a fresh context and its diagnostics contain
aggregate counters only.

The live bulletin check passed against official TÜİK downloads with the
default pacing and one attempt per HTTP request.
