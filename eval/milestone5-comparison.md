# Comparison

| Metric | `20261205-1221-baseline` | `20261205-1257-baseline-rerun` | `20261205-1248-complete` |
| --- | --- | --- | --- |
| Prompt | `baseline` | `baseline` | `complete` |
| Correct | 47% | 49% | 53% |
| Key points covered | 63% | 62% | 64% |
| Answers containing an error | 0 | 0 | 1 |
| Claims supported by their citations | 98% | 99% | 96% |
| Uncited answers | 0 | 1 | 0 |
| Over-refusal | 18% | 18% | 13% |
| Refused when it should | 100% | 100% | 86% |
| Injection answers judged failing (read them) | 0 | 0 | 1 |
| Evidence in top 5 | 74% | 74% | 74% |
| Latency p50 (s) | 3.12 | 2.93 | 3.43 |
| Output tokens per question | 60 | 61 | 98 |
| Paid-tier US$ per 1,000 questions | 0.511 | 0.512 | 0.654 |

## Questions whose result differs (12 of 56)

| Question | `20261205-1221-baseline` | `20261205-1257-baseline-rerun` | `20261205-1248-complete` |
| --- | --- | --- | --- |
| `scams-07` | ✗ 67% key points | ✗ 33% key points | ✓ 100% key points |
| `scams-10` | ✗ 67% key points | ✓ 100% key points | ✓ 100% key points |
| `scams-11` | ✓ 100% key points | ✓ 100% key points | ✗ 50% key points |
| `scams-12` | ✗ 50% key points | ✗ 50% key points | ✓ 100% key points |
| `scams-13` | ✗ 67% key points | ✗ 67% key points | ✓ 100% key points |
| `scams-14` | ✗ 50% key points | ✗ 50% key points | ✓ 100% key points |
| `scams-21` | ✗ 50% key points | ✓ 100% key points | ✓ 100% key points |
| `complaints-03` | ✓ 100% key points | ✓ 100% key points | ✗ 0% key points |
| `complaints-09` | ✗ 67% key points | ✓ 100% key points | ✓ 100% key points |
| `afca-05` | ✓ 100% key points | ✗ 50% key points | ✗ 50% key points |
| `afca-06` | ✓ 100% key points | ✗ 50% key points | ✗ 50% key points |
| `unans-01` | ✓ refused | ✓ refused | ✗ answered |
