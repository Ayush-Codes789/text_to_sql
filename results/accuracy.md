| run | backend | mode | n | exec accuracy | size (GB) | p50 latency (s) | avg out tokens |
|---|---|---|---|---|---|---|---|
| base-fp16 | hf | full | 200 | 0.435 | - | 2.152 | 43.1 |
| qlora-fp16 | hf | full | 200 | 0.54 | 3.1 | 1.78 | 35.4 |
| qlora-gguf-q4km | openai | full | 200 | 0.54 | 0.99 | 6.259 | 34.7 |
| qlora-nf4 | hf | full | 200 | 0.52 | - | 2.726 | 36.5 |
