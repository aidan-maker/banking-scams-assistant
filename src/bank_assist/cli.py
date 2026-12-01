"""Command line: `bank-assist fetch | ingest | search "question" | ask "question" | models`."""

from __future__ import annotations

import argparse
import textwrap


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
    a.add_argument("--model", help="Gemini model (default from config.py)")
    a.add_argument("--show-passages", action="store_true", help="also print every passage the model saw")
    sub.add_parser("models", help="list the Gemini models your API key can use")
    args = parser.parse_args(argv)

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
        from .store import VectorStore

        from google.genai import errors

        llm = GeminiLLM(args.model) if args.model else GeminiLLM()
        try:
            ans = answer(args.question, VectorStore(embedder), llm)
        except errors.APIError as e:
            hint = {
                429: "Free-tier quota used up for this model; wait, or try another with --model.",
                503: "The model is overloaded; try again shortly, or use another with --model.",
            }.get(e.code, "")
            raise SystemExit(f"Gemini error {e.code} ({llm.name}): {e.message}\n{hint}".rstrip())
        print("\n" + "\n".join(textwrap.fill(line, 100) for line in ans.text.splitlines()))
        if ans.sources:
            print("\nSources")
            for n, hit in ans.sources:
                print(f"  [{n}] {hit.citation()}\n      {hit.url}")
        if ans.invalid_citations:
            print(f"\n  ! removed citations to passages that don't exist: {ans.invalid_citations}")
        if ans.uncited:
            print("\n  ! the answer cites no passage")
        print(
            f"\n{ans.model} · retrieval {ans.retrieval_s:.2f}s · generation {ans.generation_s:.2f}s · "
            f"{ans.input_tokens} in / {ans.output_tokens} out tokens"
        )
        if args.show_passages:
            for i, hit in enumerate(ans.passages, start=1):
                print(f"\n--- [{i}] {hit.score:.3f} {hit.citation()}\n{hit.text}")


if __name__ == "__main__":
    main()
