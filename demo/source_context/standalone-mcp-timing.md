# Interactive latency of the portable worksheet MCP server

On one shared Apple Silicon Mac, a client that kept its server open received two Census cells and their supporting source evidence in **0.43 ms median**. Starting the process, validating the export, discovering the tool and receiving the first answer took **43.08 ms median**. Both measurements cover local retrieval. A model-backed client's reasoning time and any network roundtrip would be additional.

| Local operation | Observations | Median | p95 |
|---|---:|---:|---:|
| New process through initialize | 24 | 42.888 ms | 44.246 ms |
| New process through first two-cell result | 24 | 43.081 ms | 44.453 ms |
| Verified database open in an existing Python process | 24 | 2.324 ms | 2.584 ms |
| One warm client | 240 | 0.430 ms | 0.718 ms |
| Four independent warm clients | 960 | 0.429 ms | 0.994 ms |

The two one-minute warm phases sent four requests per second per client. Four independent clients each had a separate Python process and a read-only connection to the same verified SQLite file. Wire timing starts immediately before writing the request and ends at receipt of the newline-terminated reply, before client decoding and checks. New-process measurements include client decoding of handshake and discovery messages. The fresh-process sample used ordinary OS caches. The shared host was also running repository tests during the measurement.

Each response carried original workbook identity and checksums, revision, physical row and cell coordinates, both ordered header paths, the printed title and the release date. The workload alternated the 2023 and 2025 change workbooks and cycled through South Dakota, New York and Ohio. Every one of the **1,224 measured reads** matched its independently reconstructed original XLSX evidence. The median newline-terminated, two-cell JSON-RPC reply was **2,932 bytes**, with p95 **3,080 bytes**, including the text representation and structured MCP payload.

The verified-open diagnostic times the same reader constructor in one already-running Python process. It includes database and SQL checksum validation, full snapshot and record checks, and opening a read-only SQLite connection. These costs occur once per server process. The experiment measures this extract on this host under light load. It supplies no measurement of hosted service latency, concurrent capacity, model inference time or Azure cost.

From the repository root, the following command extracts the fixed ZIP into a temporary directory, checks its SHA-256, exercises the generated client configuration and produces a new timing receipt. The default run takes about two minutes.

```sh
.venv/bin/python demo/source_context/evaluation/benchmark_portable_mcp.py --output /tmp/worksheet-mcp-timing.json
```

[Recorded measurements](../../records/local-census-portable-mcp-timing-20261203.json)
