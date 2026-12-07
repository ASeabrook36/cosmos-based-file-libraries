# How native Codex reads MCP result fields

Thirty-six fresh sessions on Codex CLI 0.173.0-alpha.4.1 read one of three original source packets, then echoed its source-derived 128-bit proof. Each combination of model tier, packet size and encoding had two attempts. The stronger tier read every proof. The smaller tier reported UNAVAILABLE once, when the largest result was sent as text alone. Its tool event contained the complete proof on that attempt. The 12 structured-only attempts used an empty content array and all returned the exact proof. [Prespecified protocol](native-transport-protocol.md) · All 36 trial receipts and public tool events

| Result fields | Exact proof reads across tiers | Server reply bytes per six matched sessions | Native MCP event bytes per six matched sessions | Strong / smaller median session seconds |
| --- | ---: | ---: | ---: | ---: |
| Text plus structuredContent | 12/12 | 44,214 | 44,976 | 40.9 / 34.0 |
| Text only | 11/12 | 23,560 | 24,472 | 35.4 / 45.6 |
| structuredContent plus empty content array | 12/12 | 21,044 | 21,806 | 34.8 / 20.7 |

Using structuredContent alone reduced actual server reply bytes by 52.4% for these packets. Total provider input tokens across six stronger-tier sessions were 168,757 with both fields, 161,519 with text, and 161,049 with structuredContent. The smaller tier used 176,378, 203,063 and 180,630 respectively. Actual model input includes the surrounding native session and provider caching. Six trials per tier/interface and concurrent provider load leave substantial uncertainty about wall time and model token cost. This measures transport delivery for one client version. Full token, cache and timing receipts

Rebuild the original source packets, actual stdio reply lines and the published native tool events offline from the repository root.

~~~sh
.venv/bin/python demo/source_context/evaluation/run_native_transport.py replay \
  --work /tmp/fli-transport-replay --output records/local-native-mcp-transport-20261203.json
~~~
