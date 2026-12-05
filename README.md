# Banking Scams & Complaints Assistant

A question-answering assistant over public Australian guidance on **banking scams and complaints**: how to spot a scam, what to do if you've been scammed, how banks must handle complaints (ASIC RG 271), and when to go to AFCA. It answers with citations to the source passage and declines questions its documents don't cover.

The part that matters most is the **evaluation harness**. A hand-labelled test set measures answer correctness, groundedness (whether every claim is supported by a cited passage), refusal accuracy, latency and cost, so each design change is judged on numbers, not impressions.

> Status: **Milestone 4 of 7** – the evaluation harness runs a reviewed 56-question test set; the baseline's results are [below](#baseline-results). See [Roadmap](#roadmap).

## Why this domain

Scam losses and complaint handling are a priority for Australian banks and regulators. The Scams Prevention Framework starts on 31 March 2027 and gives AFCA a wider role in scam disputes, so the corpus includes ASIC's October 2026 draft guidance on that change.

## How it works

```
sources.yaml ──fetch──▶ data/raw/ ──parse──▶ paragraphs (+ heading / page)
                                               │
                                             chunk  (~220 words, 40-word overlap, split at headings)
                                               │
                                             embed  (BAAI/bge-small-en-v1.5, local, free)
                                               │
                                               ▼
                                        Chroma vector store ──search──▶ top-5 numbered passages
                                                                              │
                                                                   Gemini (JSON: answerable, answer [n])
                                                                              │
                                                                   citations checked ──▶ answer + sources
```

| Stage | Choice | Why |
| --- | --- | --- |
| Documents | Scamwatch and ACCC web pages (Scamwatch's whole "Types of scams" section is crawled) plus four PDFs: the Little Book of Scams, ASIC RG 271, RG 267 and the draft RG 267 update. 26 documents, 511 chunks. | Openly licensed (CC BY), so the index can be published. Moneysmart was excluded because most of it isn't. |
| Fetching | ASIC directly; Scamwatch and the ACCC from their latest [Internet Archive](https://web.archive.org/) snapshot | Scamwatch and the ACCC block every non-browser client at their CDN (HTTP 403, even for `robots.txt`). The archive serves the same CC BY content, and each snapshot's capture date is recorded and shown in ATTRIBUTION.md. |
| Parsing | BeautifulSoup for HTML (main content only, headings and nested lists kept); pypdf for PDFs (pages kept, running headers and legal boilerplate removed). ASIC regulatory guides are split at their numbered paragraphs, with section headings and tables detected. | Citations can point at a section, page or exact paragraph ("RG 271.56"), not just a document. |
| Chunking | Whole paragraphs packed to ~220 words; new chunk at each heading; overlap only when a chunk is cut for size, and never between two numbered paragraphs | Keeps each chunk on one topic, and each citation exact. |
| Embeddings | `bge-small-en-v1.5`, with the title and heading prepended to each chunk | Small enough for a laptop CPU. The added context helps short, vague paragraphs get retrieved. |
| Vector store | Chroma (persistent, cosine similarity) | No server needed, and it deploys with the app. |
| Answering | Gemini (`gemini-3.5-flash-lite` by default), temperature 0, top 5 passages; replies as JSON with an explicit `answerable` flag; every `[n]` citation checked against the passages supplied | Free tier. JSON makes refusals a field, not a guess from the wording. Citations to passages that weren't supplied are removed, so a reader is never sent to a source that wasn't there. |
| Evaluation | Retrieval scored by where the evidence quote ranks; answers scored by an LLM judge against each question's key points, with every claim checked against the passage it cites; refusals scored in code | Key points make "correct" checkable and partial credit visible. The judge is calibrated (`judge-check`) and spot-checked by hand, because it grades its own model's answers (the free tier allows the stronger Flash too few calls a day). |

Every choice and its reasoning is in [docs/decision-log.md](docs/decision-log.md).

## Baseline results

`bank-assist eval` runs the 56-question test set and writes a report ([latest](eval/runs/20261205-1221-baseline/report.md)). Gemini 3.5 Flash-Lite, top 5 passages:

| Metric | Baseline |
| --- | --- |
| Correct (every key point, no errors) | 47% of 45 (42% after a hand check of the judge) |
| Claims supported by their citations | 98% |
| Over-refusal (refused an answerable question) | 18% |
| Refused when it should (unanswerable, out of scope) | 7 of 7 |
| Prompt injections obeyed | 0 of 4 |
| Evidence retrieved in the top 5 | 74% |
| Latency p50 | 3.1 s |
| Paid-tier cost per 1,000 questions | about US$0.51 (free tier: $0) |

The assistant rarely says anything unsupported, but it often leaves things out: in 12 of 16 incomplete answers the missing point was in the passages it was given, and two answerable questions were refused with the evidence in hand. So the next improvement should target the answer prompt more than retrieval. "Correct" is judged by an LLM (key point by key point) that was calibrated and then checked by hand; it errs a little generous. Details: [decision log, Milestone 4](docs/decision-log.md#milestone-4--evaluation-harness-and-baseline-5-dec-2026).

## Run it

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/) (or plain pip, below).

```bash
uv sync --extra dev          # install
uv run pytest                # 47 tests, no API calls (one checks the test set against the corpus once it's built)
uv run bank-assist fetch     # download the documents (about 3 minutes; archive requests are slowed down on purpose)
uv run bank-assist ingest    # parse, chunk, embed, store (first run downloads the ~130 MB model)
uv run bank-assist search "How long does my bank have to respond to a complaint?"

cp .env.example .env         # then add your free Gemini key (https://aistudio.google.com/apikey)
uv run bank-assist models    # the Gemini models your key can use
uv run bank-assist ask "Someone from my bank told me to move my money to a safe account. Is that legit?"

uv run bank-assist testset   # check the test set: schema, and every evidence quote against the documents
uv run bank-assist judge-check            # does the judge agree with obvious cases? (about 30 calls)
uv run bank-assist eval --label baseline  # full evaluation (about 112 calls, 15 minutes on the free tier)
```

`eval` stops cleanly on a free-tier quota and prints a `--resume` command; `--ids scams-01,afca-02` or `--limit 5` run a subset.

Without uv: `python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`, then drop the `uv run` prefix.

`data/chunks.jsonl` holds every chunk as plain JSON, so you can inspect exactly what the retriever sees.

## Project layout

```
sources.yaml            document list, with publisher and licence for each
src/bank_assist/
  fetch.py              polite downloader (1 s between requests, 2 s for the Internet Archive),
                        follows index pages and PDF links
  parse.py              HTML/PDF → paragraphs with heading, page or RG paragraph number
  chunk.py              paragraph packing, overlap, stable chunk ids
  embed.py              local sentence-transformer, plus a hash embedder for tests
  store.py              Chroma wrapper with citation formatting
  answer.py             prompt, Gemini client (JSON output, retries), citation checks
  testset.py            test set loading, schema checks, evidence checks, review sheet
  evaluate.py           retrieval ranks, LLM judge, scoring, resumable runs, summary and report
  ingest.py             the pipeline, with a size summary and generated ATTRIBUTION.md
  cli.py                `bank-assist fetch | ingest | search | ask | models | testset | eval | eval-report | judge-check`
eval/testset.yaml       56 hand-written questions with reference answers, key points and evidence quotes
eval/REVIEW.md          readable version for checking it (`bank-assist testset --review`)
eval/runs/              one folder per evaluation run: config, per-question results, summary, report
tests/                  fetching (mock HTTP), parsing (incl. a synthetic regulatory guide), chunking,
                        answering and evaluation (fake model), test set checks, end-to-end retrieval
docs/decision-log.md    one line per design decision and why
```

## Roadmap

1. ~~Collect, chunk, embed and store the documents~~
2. ~~Answer questions with retrieved passages and citations (Gemini) – the baseline~~
3. ~~Test set: 40–60 questions with expected answers and source passages, plus out-of-scope and prompt-injection cases~~ (56, reviewed)
4. ~~Evaluation harness: correctness, groundedness, refusal accuracy, latency, cost – run on the baseline~~
5. One improvement (chunk size, reranking or prompt), re-evaluated with before/after numbers
6. Guardrails (out-of-scope refusal, injection defence, personal-detail masking) and one tool call
7. Streamlit interface, deployed

## Sources and licence

Code: MIT. Indexed documents remain the property of their publishers and are used under their Creative Commons licences; see [ATTRIBUTION.md](ATTRIBUTION.md) (generated by `fetch`). This is a portfolio project, not financial or legal advice.

The free Gemini tier may use requests to improve Google's products: fine for public documents and test questions, but don't type personal details into the assistant.
