# dejafix: retrieval quality and Meko self-learning

| Probes (held out) | hit@1 | hit@3 | MRR |
|---|---:|---:|---:|
| Before · as agents ask today | 62% | 100% | 0.81 |
| Before · as a plain question | 100% | 100% | 1.00 |
| After loop · as agents ask today | 62% | 100% | 0.81 |
| After loop · as a plain question | 100% | 100% | 1.00 |

| Datapack (Meko's replay of real agent searches) | Weak searches | Note added | Score up | Mean score gain | Band up | Reached high |
|---|---:|---:|---:|---:|---:|---:|
| dejafix-knowledge | 8 | 7 | 5 | +0.04 | 3 | 3 |
| dejafix-tickets | 8 | 3 | 3 | +0.19 | 3 | 3 |
