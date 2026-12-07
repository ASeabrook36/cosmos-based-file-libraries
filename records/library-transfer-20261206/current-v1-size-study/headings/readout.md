# Indexed source heading with the same 425-token chunks

Every variant returns identical original source whenever its ranking agrees. Each searchable document produces the same vector rows under every treatment. The primary comparison keeps the filename and title and drops only the carried heading at indexing. Search still returns the original heading if visible.

| Panel | Scorable | All | Actual | File/title + body | Body only | Rotated heading | File/title only |
| --- | --- | --- | --- | --- | --- | --- | --- |
| All six | 205 | 230 | 147 | 140 | 137 | 140 | 65 |
| Standalone | 63 | 64 | 42 | 37 | 36 | 39 | 13 |
| Primary | 36 | 36 | 25 | 25 | 24 | 24 | 12 |
| Authored-unscoped | 34 | 34 | 27 | 26 | 26 | 27 | 8 |
| Published-C | 36 | 48 | 25 | 23 | 22 | 22 | 16 |
| U1 | 28 | 29 | 19 | 17 | 15 | 18 | 6 |
| U2 | 35 | 35 | 23 | 20 | 21 | 21 | 7 |
| Published-B | 36 | 48 | 28 | 29 | 29 | 28 | 16 |

## Primary paired comparison

| Panel | Actual wins | Actual losses | Net pp | 95% source-cluster interval | Same first / all | Same packet / all |
| --- | --- | --- | --- | --- | --- | --- |
| All six | 9 | 2 | 3.41 | [0.42, 7.11] | 202/230 | 145/230 |
| Standalone | 5 | 0 | 7.94 | [1.61, 15.25] | 57/64 | 46/64 |
| Primary | 0 | 0 | 0 | [0.0, 0.0] | 31/36 | 18/36 |
| Authored-unscoped | 1 | 0 | 2.94 | [0.0, 8.82] | 30/34 | 22/34 |
| Published-C | 3 | 1 | 5.56 | [-5.88, 20.0] | 41/48 | 29/48 |
| U1 | 2 | 0 | 7.14 | [0.0, 18.52] | 26/29 | 21/29 |
| U2 | 3 | 0 | 8.57 | [0.0, 18.75] | 31/35 | 25/35 |
| Published-B | 0 | 1 | -2.78 | [-8.57, 0.0] | 43/48 | 30/48 |

## Ingestion reach

| Panel | Files | Chunks | Carried heading | Repeated original heading | Heading differs from title | Rotated heading changed |
| --- | --- | --- | --- | --- | --- | --- |
| Primary | 12 | 255 | 255 | 67 | 251 | 255 |
| Authored-unscoped | 30 | 322 | 322 | 174 | 153 | 154 |
| Published-C | 24 | 338 | 338 | 182 | 180 | 182 |
| U1 | 72 | 916 | 916 | 483 | 489 | 491 |
| U2 | 71 | 943 | 943 | 573 | 411 | 415 |
| Published-B | 24 | 303 | 303 | 158 | 154 | 154 |

The rotated-heading diagnostic substitutes another original section name from the same file wherever one exists. The file/title-only diagnostic removes every chunk body from indexing, keeping every vector row and the unchanged display. These are source-exposure outcomes on previously used panels.
