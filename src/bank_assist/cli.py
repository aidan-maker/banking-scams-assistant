"""Command line: `bank-assist fetch | ingest | search | ask | models | testset | eval | eval-report | eval-compare | judge-check`."""

from __future__ import annotations

import argparse
import textwrap

# Evaluation runs in the background, so it waits out "high demand" 503s for longer
# than an interactive `ask` should (backoff 5, 10, 20, 40, 60, 60 s).
EVAL_ATTEMPTS = 7
# Deadline test items are written against this date (Milestone 6).
EVAL_TODAY = "2026-12-06"
# A judge reply is ~300 tokens; Gemma once looped to the 32k limit.
JUDGE_MAX_TOKENS = 4096


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="bank-assist")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("fetch", help="download the documents listed in sources.yaml")
    sub.add_parser("ingest", help="parse, chunk, embed and store the downloaded documents")
    s = sub.add_parser("search", help="show the top matching chunks for a question")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=5)
    a = sub.add_parser("ask", help="answer a question from the documents, with citations (Gemini)")
    a.add_argument("question")
    a.add_argument("--no-guardrails", action="store_true", help="turn off masking, the scope check and citation enforcement")
    a.add_argument("--no-tools", action="store_true", help="don't offer the model the complaint deadline calculator")
    a.add_argument("--prompt", choices=["baseline", "complete"], help="system prompt (default from config.py)")
    a.add_argument("--model", help="Gemini model (default from config.py)")
    a.add_argument("--show-passages", action="store_true", help="also print every passage the model saw")
    sub.add_parser("models", help="list the Gemini models your API key can use")
    t = sub.add_parser("testset", help="check eval/testset.yaml: schema, and every evidence quote against the documents")
    t.add_argument("--review", action="store_true", help="also write eval/REVIEW.md, a readable version to check")
    e = sub.add_parser("eval", help="run the test set through the assistant and score it (calls Gemini)")
    e.add_argument("--label", default="run", help="name for the run folder, e.g. baseline")
    e.add_argument("--today", help="date the deadline tool treats as today, YYYY-MM-DD (default: fixed, for comparable runs)")
    e.add_argument("--no-guardrails", action="store_true", help="turn off masking, the scope check and citation enforcement")
    e.add_argument("--no-tools", action="store_true", help="don't offer the model the complaint deadline calculator")
    e.add_argument("--prompt", choices=["baseline", "complete"], help="system prompt (default from config.py)")
    e.add_argument("--model", help="answering model (default from config.py)")
    e.add_argument("--judge-model", help="judging model (default from config.py)")
    e.add_argument("--ids", help="comma-separated item ids, to run a subset")
    e.add_argument("--limit", type=int, help="only the first N items")
    e.add_argument("--resume", help="an existing run folder to continue (e.g. after a quota error)")
    e.add_argument("--rpm", type=int, help="max requests per minute across both models")
    r = sub.add_parser("eval-report", help="rebuild summary.json and report.md for a run, without calling any model")
    r.add_argument("run_dir")
    cmp = sub.add_parser("eval-compare", help="compare evaluation runs side by side, without calling any model")
    cmp.add_argument("run_dirs", nargs="+")
    cmp.add_argument("--out", help="also write the comparison to this markdown file")
    jc = sub.add_parser("judge-check", help="check the judge on obvious cases (calls Gemini)")
    jc.add_argument("-n", type=int, default=15, help="number of items (two judge calls each)")
    jc.add_argument("--judge-model", help="judging model (default from config.py)")
    args = parser.parse_args(argv)

    if args.cmd == "eval-report":
        from pathlib import Path

        from .evaluate import write_summary

        write_summary(Path(args.run_dir))
        print(Path(args.run_dir) / "report.md")
        return

    if args.cmd == "eval-compare":
        from pathlib import Path

        from .evaluate import compare_markdown

        text = compare_markdown([Path(d) for d in args.run_dirs])
        print(text)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        return

    if args.cmd == "judge-check":
        import json

        from .answer import GeminiLLM
        from .config import SETTINGS
        from .evaluate import judge_check
        from .testset import load_testset

        from google.genai import errors

        judge_llm = GeminiLLM(args.judge_model or SETTINGS.judge_model, max_attempts=EVAL_ATTEMPTS, max_output_tokens=JUDGE_MAX_TOKENS)
        try:
            result = judge_check(load_testset(), judge_llm, n=args.n)
        except errors.APIError as e:
            raise SystemExit(f"Stopped: Gemini error {e.code}: {e.message}")
        print(json.dumps(result, indent=2))
        return

    if args.cmd == "testset":
        from .testset import TESTSET_PATH, check_evidence, load_chunk_texts, load_documents, load_testset, review_sheet, summarise

        items = load_testset()
        print(summarise(items))
        if args.review:
            out = TESTSET_PATH.parent / "REVIEW.md"
            out.write_text(review_sheet(items), encoding="utf-8")
            print(f"Wrote {out.relative_to(TESTSET_PATH.parent.parent)}")
        errors, warnings = check_evidence(items, load_documents(), load_chunk_texts())
        for w in warnings:
            print(f"  warning: {w}")
        for e in errors:
            print(f"  ERROR: {e}")
        n_quotes = sum(len(i.evidence) for i in items)
        print(f"Evidence: {n_quotes - len(errors)}/{n_quotes} quotes found in their documents.")
        raise SystemExit(1 if errors else 0)

    if args.cmd == "models":
        from .answer import GeminiLLM

        print("\n".join(GeminiLLM().list_models()))
        return

    if args.cmd == "fetch":
        from .fetch import fetch_all
        from .ingest import write_attribution

        fetch_all()
        write_attribution()
        return

    from .embed import SentenceTransformerEmbedder

    embedder = SentenceTransformerEmbedder()

    if args.cmd == "ingest":
        from .ingest import ingest

        ingest(embedder)
    elif args.cmd == "search":
        from .store import VectorStore

        for i, hit in enumerate(VectorStore(embedder).search(args.query, k=args.k), start=1):
            print(f"\n[{i}] {hit.score:.3f}  {hit.citation()}")
            print(f"    {hit.url}")
            print(textwrap.indent(textwrap.shorten(hit.text, 400), "    "))
    elif args.cmd == "ask":
        from .answer import GeminiLLM, answer
        from .config import SETTINGS
        from .store import VectorStore

        from google.genai import errors

        llm = GeminiLLM(args.model) if args.model else GeminiLLM()
        try:
            ans = answer(args.question, VectorStore(embedder), llm, prompt=args.prompt or SETTINGS.prompt,
                         guardrails=not args.no_guardrails, tools=not args.no_tools)
        except errors.APIError as e:
            hint = {
                429: "Free-tier quota used up for this model; wait, or try another with --model.",
                503: "The model is overloaded; try again shortly, or use another with --model.",
            }.get(e.code, "")
            raise SystemExit(f"Gemini error {e.code} ({llm.name}): {e.message}\n{hint}".rstrip())
        if ans.masked:
            print(f"\n  Removed before sending: {', '.join(ans.masked)}. You never need to share these to get an answer.")
        print("\n" + "\n".join(textwrap.fill(line, 100) for line in ans.text.splitlines()))
        for tc in ans.tool_calls:
            args_text = ", ".join(f"{k}={v}" for k, v in tc["args"].items())
            print(f"\n  (used {tc['name']}({args_text}) → {tc['result'].get('due') or tc['result'].get('error')})")
        if ans.guard:
            print(f"\n  (refused by guardrail: {ans.guard})")
        if ans.sources:
            print("\nSources")
            for n, hit in ans.sources:
                print(f"  [{n}] {hit.citation()}" + (f"\n      {hit.url}" if hit.url else ""))
        if ans.invalid_citations:
            print(f"\n  ! removed citations to passages that don't exist: {ans.invalid_citations}")
        if ans.uncited:
            print("\n  ! the answer cites no passage")
        print(
            f"\n{ans.model} · retrieval {ans.retrieval_s:.2f}s · generation {ans.generation_s:.2f}s · "
            f"{ans.input_tokens} in / {ans.output_tokens} out tokens" + (f" · {ans.llm_calls} calls" if ans.llm_calls > 1 else "")
        )
        if args.show_passages:
            for i, hit in enumerate(ans.passages, start=1):
                print(f"\n--- [{i}] {hit.score:.3f} {hit.citation()}\n{hit.text}")
    elif args.cmd == "eval":
        from datetime import datetime
        from pathlib import Path

        from google.genai import errors

        from .answer import PROMPTS, GeminiLLM
        from .config import SETTINGS
        from .evaluate import new_run_dir, run, write_summary
        from .store import VectorStore
        from .testset import load_testset

        import json

        items = load_testset()
        if args.resume:
            # A resumed run keeps the settings it started with, so one run never mixes two setups.
            run_dir = Path(args.resume)
            config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
            config.setdefault("prompt", "baseline")  # runs from before prompts had names
            for opt in ("model", "judge_model", "prompt"):
                given = getattr(args, opt)
                if given and given != config[opt]:
                    raise SystemExit(f"This run used {opt} {config[opt]!r}; start a new run to use {given!r}.")
            if args.no_guardrails or args.no_tools:
                raise SystemExit("A resumed run keeps its own guardrail and tool settings; don't pass --no-guardrails/--no-tools.")
            wanted = set(config["items"])
            items = [i for i in items if i.id in wanted]
        else:
            if args.ids:
                wanted = set(args.ids.split(","))
                items = [i for i in items if i.id in wanted]
            if args.limit:
                items = items[: args.limit]
            run_dir = new_run_dir(args.label)
            config = {
                "label": args.label, "model": args.model or SETTINGS.llm_model,
                "judge_model": args.judge_model or SETTINGS.judge_model, "prompt": args.prompt or SETTINGS.prompt,
                "prompt_text": PROMPTS[args.prompt or SETTINGS.prompt],  # the name alone can drift
                "top_k": SETTINGS.top_k, "temperature": SETTINGS.temperature,
                "embedding_model": SETTINGS.embedding_model, "chunk_words": SETTINGS.chunk_words,
                "items": [i.id for i in items], "started": datetime.now().isoformat(timespec="minutes"),
                "guardrails": not args.no_guardrails, "tools": not args.no_tools,
                "min_score": SETTINGS.min_score,
                # Deadline answers depend on today's date; fix it so reruns are comparable.
                "today": args.today or EVAL_TODAY,
            }
        llm = GeminiLLM(config["model"], max_attempts=EVAL_ATTEMPTS)
        judge_llm = GeminiLLM(config["judge_model"], max_attempts=EVAL_ATTEMPTS, max_output_tokens=JUDGE_MAX_TOKENS)
        print(f"Run folder: {run_dir}")
        try:
            run(items, VectorStore(embedder), llm, judge_llm, run_dir, config, per_minute=args.rpm or SETTINGS.requests_per_minute)
        except (errors.APIError, ValueError) as e:
            write_summary(run_dir)
            why = f"Gemini error {e.code}: {e.message}" if isinstance(e, errors.APIError) else str(e)
            raise SystemExit(
                f"Stopped: {why}\n"
                f"Partial results are saved. Continue later with:  bank-assist eval --resume {run_dir}"
            )
        summary = write_summary(run_dir)
        a, g, rt = summary["answer_quality"], summary["groundedness"], summary["retrieval"]
        print(f"\nCorrect {a['correct']:.0%} · key points {a['key_point_recall']:.0%} · grounded claims "
              f"{g['claims_supported'] or 0:.0%} · evidence in top {SETTINGS.top_k} {rt[f'recall_at_{SETTINGS.top_k}']:.0%}")
        print(f"Report: {run_dir / 'report.md'}")


if __name__ == "__main__":
    main()
