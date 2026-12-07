# Native answer outcomes and usage

Snapshot recorded at 2026-12-07T01:45:20+00:00.

Fully supported means the answer is correct on each fact and cites visible source evidence for it. Counts are published by complete verified panel and reader. Full tokens include the provider's entire native input and output, including cached input. Wall time includes shared host and service load.

| Stage | Model | Arm | Supported/all | Mean full tokens | Mean source tokens | Total input | Total cached input | Total output | Median elapsed seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| current-size-u1 | luna | current425Near | 20/29 | 12363.3 | 898.9 | 355857 | 277888 | 2679 | 80.4 |
| current-size-u1 | luna | current500Near | 12/29 | 12360.2 | 898.8 | 355816 | 283520 | 2631 | 82.14 |
| current-size-u1 | sol | current500Near | 19/29 | 14457.4 | 898.8 | 415266 | 324096 | 3998 | 78.69 |
| current-size-u1 | sol | current425Near | 21/29 | 14441 | 898.9 | 415307 | 321280 | 3482 | 69.72 |
| current-size-u2 | sol | current500Near | 28/35 | 14453.2 | 899.4 | 501157 | 407936 | 4705 | 80.53 |
| current-size-u2 | sol | current425Near | 29/35 | 14449.7 | 899.6 | 501139 | 410752 | 4601 | 84.15 |
| current-size-u2 | luna | current500Near | 22/35 | 12369.9 | 899.4 | 429407 | 330752 | 3539 | 82.33 |
| current-size-u2 | luna | current425Near | 24/35 | 12360.3 | 899.6 | 429389 | 333696 | 3222 | 90.45 |

## Pending

| Stage | Status | New answer receipts by model |
| --- | --- | --- |
| current-v1-primary | not fully scored | {'luna': 59, 'sol': 58} |
| current-v1-unscoped | not fully scored | {'luna': 55, 'sol': 60} |
| current-size-scope-b | not fully scored | {'luna': 10, 'sol': 2} |
| current-size-scope-c | not fully scored | {} |
