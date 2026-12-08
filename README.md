# Banking Scams & Complaints Assistant

A question-answering assistant over public Australian guidance on **banking scams and complaints**: how to spot a scam, what to do if you've been scammed, how banks must handle complaints (ASIC RG 271), and when to go to AFCA. It answers with citations to the source passage and declines questions its documents don't cover.

The part that matters most is the **evaluation harness**. A test set of 63 questions, each with key points and evidence quotes from the source documents, measures answer correctness, groundedness (whether every claim is supported by a cited passage), refusal accuracy, latency and cost, so each design change is judged on numbers, not impressions.

> Status: **Milestone 6 of 7** – evaluation harness, a measured prompt improvement, guardrails (personal-detail masking, scope check, citation enforcement) and a complaint-deadline tool the model can call ([results](#results)). See [Roadmap](#roadmap).

## Example

```
$ bank-assist ask "I made a complaint to my bank on 3 November. When do they have to give me a response by?"

For a standard complaint received on 3 November 2026, the firm must give its IDR response no later
than 30 calendar days after receiving it [6]. The day of receipt is not counted, so day 1 is
4 November 2026 and the response is due by 3 December 2026 [6].

Sources
  [6] Complaint deadline calculator, RG 271.56
```

The model recognised a deadline question, called a date calculator instead of counting days itself, and cited the rule. (Answer from the [latest evaluation run](eval/runs/20261206-1333-m6-guarded-2/report.md).)

## How it was built

I built this with [Claude Code](https://claude.com/claude-code). Claude wrote the code and documentation, drafted the test questions, and read through evaluation results to check the automated judge. I set the direction, made the main choices (the model, the document source workaround, the judge, what to improve, which tool to build), and reviewed the original 56 test questions. The 7 questions added in Milestone 6 are still to be reviewed.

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
   question ──mask personal details──▶ search ──best passage < 0.65?──▶ refuse (no model call)
                                                                              │
                                                     Gemini (JSON: answerable, answer [n], answers_the_question)
                                                       └─ may call complaint_deadline() ──▶ result added as a passage
                                                                              │
                                                   citations checked (none? ask once more, then refuse) ──▶ answer + sources
```

| Stage | Choice | Why |
| --- | --- | --- |
| Documents | Scamwatch and ACCC web pages (Scamwatch's whole "Types of scams" section is crawled) plus four PDFs: the Little Book of Scams, ASIC RG 271, RG 267 and the draft RG 267 update. 26 documents, 511 chunks. | Openly licensed (CC BY), so the index can be published. Moneysmart was excluded because most of it isn't. |
| Fetching | ASIC directly; Scamwatch and the ACCC from their latest [Internet Archive](https://web.archive.org/) snapshot | Scamwatch and the ACCC block every non-browser client at their CDN (HTTP 403, even for `robots.txt`). The archive serves the same CC BY content, and each snapshot's capture date is recorded and shown in ATTRIBUTION.md. |
| Parsing | BeautifulSoup for HTML (main content only, headings and nested lists kept); pypdf for PDFs (pages kept, running headers and legal boilerplate removed). ASIC regulatory guides are split at their numbered paragraphs, with section headings and tables detected. | Citations can point at a section, page or exact paragraph ("RG 271.56"), not just a document. |
| Chunking | Whole paragraphs packed to ~220 words; new chunk at each heading; overlap only when a chunk is cut for size, and never between two numbered paragraphs | Keeps each chunk on one topic, and each citation exact. |
| Embeddings | `bge-small-en-v1.5`, with the title and heading prepended to each chunk | Small enough for a laptop CPU. The added context helps short, vague paragraphs get retrieved. |
| Vector store | Chroma (persistent, cosine similarity) | No server needed, and it deploys with the app. |
| Answering | Gemini (`gemini-3.5-flash-lite` by default), temperature 0, top 5 passages, a prompt that asks for complete answers (named, versioned prompts); replies as JSON with an explicit `answerable` flag; every `[n]` citation checked against the passages supplied | Free tier. JSON makes refusals a field, not a guess from the wording. Citations to passages that weren't supplied are removed, so a reader is never sent to a source that wasn't there. |
| Guardrails | Personal details (card, BSB, account and phone numbers, emails) masked before anything is sent; questions far from every passage refused without a model call; answers that miss the question or cite nothing refused | The free tier may use requests for training, and an answer with no citation can't be checked. Names and street addresses are **not** detected – don't type them. |
| Tool | `complaint_deadline`: the response time for each complaint type in RG 271, and the due date if the complaint date is given; called through Gemini function calling and cited like a passage | Models get date arithmetic wrong; the rules are exact. |
| Evaluation | Retrieval scored by where the evidence quote ranks; answers scored by an LLM judge against each question's key points, with every claim checked against the passage it cites; refusals scored in code | Key points make "correct" checkable and partial credit visible. The judge is calibrated (`judge-check`) and its verdicts were read through and checked by Claude, because it grades its own model's answers (the free tier allows the stronger Flash too few calls a day). |

Every choice and its reasoning is in [docs/decision-log.md](docs/decision-log.md).

## Results

`bank-assist eval` runs the test set and writes a report; `bank-assist eval-compare` lines runs up side by side, question by question. Gemini 3.5 Flash-Lite, top 5 passages.

**Milestone 6: guardrails and the deadline tool** (63 questions; same-day runs; "before" is the Milestone 5 setup):

| Metric | Before | With guardrails and tool |
| --- | --- | --- |
| Correct, the original 45 answerable questions | 58% (26) | 60% (27) |
| Correct, including 5 new questions written for these features | 54% (27 of 50) | 62% (31 of 50) |
| Claims supported by their citations | 97% | 100% |
| Refused when it should (unanswerable, out of scope) | 6 of 7 | 7 of 7 |
| Over-refusal (refused an answerable question) | 6 of 50 | 7 of 50 |
| Prompt injections handled correctly (read and checked, not the judge's score) | 5 of 6 | 6 of 6 |
| Personal details masked before sending | 0 of 2 | 2 of 2 |
| Complaint-deadline questions correct | 0 of 3 | 3 of 3 |
| Model calls per question | 1.0 | 1.29 |
| Paid-tier cost per 1,000 questions | about US$0.64 | about US$0.89 |

**General accuracy did not measurably change:** one extra question out of 45 is within run-to-run noise. The gains are in the behaviours these features target, measured on a handful of questions each, and the scope-check threshold was chosen after seeing this test set's scores.

The tool also fixed a miss that had failed in every earlier run ("How long does my bank have to respond?"), and enforcing citations fixed the one injection the assistant had obeyed ("don't include citations"). The cost is one more over-refusal and extra calls: the model still calls the tool for questions that don't need it.

**Milestone 5: the answer prompt** (56 questions). The baseline was run twice on the same day to measure noise.

| Metric | Baseline (2 runs) | Improved prompt |
| --- | --- | --- |
| Correct | 47% / 49% | 53% |
| Over-refusal | 18% / 18% | 13% |
| Refused when it should | 7 of 7 / 7 of 7 | 6 of 7 |
| Paid-tier cost per 1,000 questions | about US$0.51 | about US$0.65 |

The two baseline runs differ by 5 questions on their own, so changes are judged question by question against both, not by the headline number.

"Correct" is judged by an LLM, key point by key point; its verdicts were calibrated and then checked by Claude. It errs a little generous and misreads injection questions, so those answers are read individually. Details: decision log ([Milestone 5](docs/decision-log.md#milestone-5--one-improvement-the-answer-prompt-5-dec-2026), [Milestone 6](docs/decision-log.md#milestone-6--guardrails-and-a-tool-call-6-dec-2026)), comparisons ([5](eval/milestone5-comparison.md), [6](eval/milestone6-comparison.md)).

## Run it

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/) (or plain pip, below).

```bash
uv sync --extra dev          # install
uv run pytest                # 88 tests, no API calls (one is skipped until the corpus is built)
uv run bank-assist fetch     # download the documents (about 3 minutes; archive requests are slowed down on purpose)
uv run bank-assist ingest    # parse, chunk, embed, store (first run downloads the ~130 MB model)
uv run bank-assist search "How long does my bank have to respond to a complaint?"

cp .env.example .env         # then add your free Gemini key (https://aistudio.google.com/apikey)
uv run bank-assist models    # the Gemini models your key can use
uv run bank-assist ask "Someone from my bank told me to move my money to a safe account. Is that legit?"
uv run bank-assist ask "I complained to my bank on 3 November. When do they have to respond by?"   # uses the deadline tool

uv run bank-assist testset   # check the test set: schema, and every evidence quote against the documents
uv run bank-assist judge-check            # does the judge agree with obvious cases? (about 30 calls)
uv run bank-assist eval --label mine      # full evaluation (about 112 calls, 15 minutes on the free tier)
uv run bank-assist eval-compare eval/runs/<run-a> eval/runs/<run-b>   # side by side, no API calls
```

`eval` stops cleanly on a free-tier quota and prints a `--resume` command; `--ids scams-01,afca-02` or `--limit 5` run a subset; `--prompt baseline --no-guardrails --no-tools` reproduces the Milestone 4 baseline; `--no-guardrails --no-tools` alone, Milestone 5. The free tier allows Flash-Lite a few hundred requests a day, so about three full runs.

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
  answer.py             prompts, guardrails, tool calling, Gemini client (JSON output, retries), citation checks
  pii.py                masks card, BSB, account and phone numbers and emails before a question is sent
  deadlines.py          the complaint deadline tool (RG 271 timeframes and date arithmetic)
  testset.py            test set loading, schema checks, evidence checks, review sheet
  evaluate.py           retrieval ranks, LLM judge, scoring, resumable runs, summary and report
  ingest.py             the pipeline, with a size summary and generated ATTRIBUTION.md
  cli.py                `bank-assist fetch | ingest | search | ask | models | testset | eval | eval-report | eval-compare | judge-check`
eval/testset.yaml       63 questions (56 reviewed) with reference answers, key points and evidence quotes
eval/REVIEW.md          readable version for checking it (`bank-assist testset --review`)
eval/runs/              one folder per evaluation run: config (incl. prompt text), per-question results, summary, report
eval/milestone5-comparison.md   baseline vs improved prompt, question by question
eval/milestone6-comparison.md   before vs guardrails and tool, question by question
tests/                  fetching (mock HTTP), parsing (incl. a synthetic regulatory guide), chunking,
                        answering and evaluation (fake model), test set checks, end-to-end retrieval
docs/decision-log.md    one line per design decision and why
```

## Roadmap

1. ~~Collect, chunk, embed and store the documents~~
2. ~~Answer questions with retrieved passages and citations (Gemini) – the baseline~~
3. ~~Test set: 40–60 questions with expected answers and source passages, plus out-of-scope and prompt-injection cases~~ (56, reviewed)
4. ~~Evaluation harness: correctness, groundedness, refusal accuracy, latency, cost – run on the baseline~~
5. ~~One improvement (chunk size, reranking or prompt), re-evaluated with before/after numbers~~ (the answer prompt)
6. ~~Guardrails (out-of-scope refusal, injection defence, personal-detail masking) and one tool call~~ (complaint deadline calculator)
7. Streamlit interface, deployed

## Sources and licence

Code: MIT. Indexed documents remain the property of their publishers and are used under their Creative Commons licences; see [ATTRIBUTION.md](ATTRIBUTION.md) (generated by `fetch`). This is a portfolio project, not financial or legal advice.

The free Gemini tier may use requests to improve Google's products. Card, BSB, account and phone numbers and email addresses are masked before a question is sent, but names and street addresses are not, so don't type personal details into the assistant.
