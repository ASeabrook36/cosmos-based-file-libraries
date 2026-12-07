# Local new-index and cache-replay time

Each corpus contributes two independently selected files. Each index starts with an empty local embedding cache and is rebuilt from an immediately populated cache. The 85-token crop locator is included in every arm. Operating-system and model weights were warm. File parsing and preparing candidate boundaries are shared and excluded. Times include index construction, its checksummed serialization, and concurrent workstation load.

| Family | Index | Vectors | Cold seconds for two files | Warm seconds for two files | Unique strings embedded cold |
| --- | --- | --- | --- | --- | --- |
| squad | paragraph | 233 | 21.737 | 0.009 | 233 |
| squad | shifted | 233 | 26.872 | 0.008 | 233 |
| squad | bundle | 226 | 18.701 | 0.011 | 226 |
| squad | flat85 | 154 | 10.534 | 0.004 | 154 |
| squad | flat190 | 224 | 18.663 | 0.008 | 224 |
| squad | flat425 | 186 | 19.16 | 0.007 | 186 |
| qasper | paragraph | 299 | 24.621 | 0.008 | 299 |
| qasper | shifted | 299 | 28.021 | 0.007 | 299 |
| qasper | bundle | 229 | 22.703 | 0.008 | 229 |
| qasper | flat85 | 158 | 13.65 | 0.005 | 158 |
| qasper | flat190 | 230 | 24.21 | 0.008 | 230 |
| qasper | flat425 | 190 | 23.978 | 0.006 | 190 |
| qmsum | paragraph | 2684 | 125.111 | 0.072 | 2270 |
| qmsum | shifted | 2684 | 100.911 | 0.061 | 2680 |
| qmsum | bundle | 920 | 141.044 | 0.03 | 920 |
| qmsum | flat85 | 629 | 54.97 | 0.013 | 629 |
| qmsum | flat190 | 913 | 100.903 | 0.029 | 913 |
| qmsum | flat425 | 756 | 138.866 | 0.02 | 756 |

The two nearby strategies reuse their corresponding passage index. The separately measured 88-file index-size and service operations report covers the full sample.
