"""Command line: `bank-assist fetch | ingest | search "question"`."""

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
    args = parser.parse_args(argv)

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


if __name__ == "__main__":
    main()
