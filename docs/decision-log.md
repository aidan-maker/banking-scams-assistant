# Decision log

One line per decision: what was chosen, and why. Newest at the bottom of each section.

## Milestone 1 – documents, chunking, embedding, storage (27 Nov 2026)

- **Corpus: banking scams and complaints, not general banking.** A narrow topic makes it possible to write a test set that covers it properly, and scams are a live priority for banks (the Scams Prevention Framework starts 31 March 2027).
- **Only openly licensed sources (Scamwatch CC BY 3.0 AU, ACCC and ASIC CC BY 4.0).** The deployed index contains the text, so it has to be redistributable. Most Moneysmart content isn't openly licensed, so it was left out despite being relevant.
- **Raw downloads are not committed; `sources.yaml` is.** Anyone can rebuild the corpus, and the repo doesn't mirror publishers' files.
- **Scamwatch "Types of scams" is crawled from its index page rather than listed by hand.** New scam types get picked up automatically, and no URLs are guessed.
- **RG 271's PDF is found by following the link on its ASIC page.** ASIC PDF URLs contain random IDs that change when a guide is reissued; the landing page URL is stable.
- **HTML: keep only `<main>`, drop nav, header, footer and breadcrumbs.** Menu text in chunks pollutes retrieval, because every page shares it.
- **Each paragraph keeps its heading (HTML) or page number (PDF).** This allows citations like "RG 271, p. 14" and lets the embedder see context.
- **PDF running headers and footers are removed if they appear on at least half the pages.** Otherwise "REGULATORY GUIDE 271: Internal dispute resolution" lands in every chunk.
- **Chunks of ~220 words (~300 tokens), packed from whole paragraphs.** Large enough to hold a complete rule or step, small enough that one chunk is about one thing. This is a starting point; Milestone 5 tests alternatives against the evaluation set.
- **A new heading starts a new chunk, with no overlap; overlap of 40 words only when a chunk is cut for size.** Sections are natural topic boundaries; overlap only helps where text was split mid-topic.
- **Fragments under 25 words are merged, not stored alone.** A stray heading-only chunk matches many queries weakly and crowds out real answers.
- **Embedding model `BAAI/bge-small-en-v1.5`, run locally.** Strong retrieval quality for its size (33M parameters), runs on a laptop CPU, no API cost. Queries get the model's recommended search prefix.
- **The title and heading are prepended to each chunk before embedding, but not stored in the chunk text.** It helps short paragraphs like "Contact them straight away" get retrieved, without cluttering the passage shown to the user.
- **Chroma with cosine similarity, rebuilt from scratch on each ingest.** No server; a full rebuild of a few hundred chunks takes seconds and avoids stale chunks from older runs.
- **Tests use a hash-based embedder and generated fixture files.** They run offline in about a second, so they can run on every commit.
- **Scamwatch and ACCC pages are fetched from the Internet Archive (`via: archive` in sources.yaml).** Both sites sit behind CDN bot protection that returns 403 to every non-browser client, including for `robots.txt`. Pretending to be a browser would get around a control the publisher chose to put there, and saving pages by hand would mean nobody else could rebuild the corpus. The Archive serves the same openly licensed content.
- **Archived pages are fetched raw (the `id_` snapshot form), and cited by their original URL.** Raw snapshots have no Archive toolbar and keep the publisher's own links, so parsing and index-crawling work unchanged, and users are sent to the live page. The capture date and snapshot URL are kept in the manifest and shown in ATTRIBUTION.md, so it is clear how old each copy is (they ranged from April to November 2026 at first fetch).
- **The latest snapshot is used, not a fixed date.** The corpus stays current on each rebuild; the manifest's sha256 and capture dates record exactly which copy was indexed.
