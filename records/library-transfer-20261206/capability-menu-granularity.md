# When did file-level and region-level menus actually differ?

The filewide menu lists every recognized action for that file on each hit. The regionwide menu lists only the actions supported at the specific hit. Every option in either menu has the same 480-token ceiling. Both models see the same initial evidence and can request exactly the same sources. All 24 questions remain in the primary comparison. Before any model saw this specific comparison, the input strings identified seven questions with different menus and 17 with identical menus.

| Menu inputs | Model | Filewide / regionwide supported | Filewide / regionwide errors | Filewide / regionwide original tokens | Filewide / regionwide menu tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| Different · 7 questions | Luna | 2 / 2 | 2 / 1 | 331.3 / 331.3 | 106 / 92 |
| Different · 7 questions | Sol | 2 / 2 | 1 / 1 | 381.7 / 361.4 | 106 / 92 |
| Identical · 17 questions | Luna | 5 / 7 | 2 / 1 | 525.9 / 560.6 | 94.9 / 94.9 |
| Identical · 17 questions | Sol | 10 / 11 | 0 / 0 | 649.9 / 642.5 | 94.9 / 94.9 |

In the different-input group, the regionwide runs had 1 paired wins, 1 losses and 12 ties. The difference was +0.00 points, with a file-clustered 95% interval of -21.43 to +21.43 points.

In the identical-input group, the regionwide runs had 4 paired wins, 1 losses and 29 ties. The difference was +8.82 points, with a file-clustered 95% interval of -2.94 to +23.53 points.

The price-only contrast is reported with the complete menu trial. On the 17 identical pairs of presentations, stochastic model responses and model-judgment variability can both cause different final supported-answer outcomes.

Exact prompt and choice comparisons · [Recorded primary menus](capability-menu-3-arms.md)
