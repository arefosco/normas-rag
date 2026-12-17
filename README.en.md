# Normas RAG: technical-standards search for AI agents

[![CI](https://github.com/arefosco/normas-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/arefosco/normas-rag/actions/workflows/ci.yml)

[🇧🇷 Português](README.md) · 🇺🇸 English

```text
$ ./normas.py buscar "largura saída de emergência"
### NPT 012, item 6.1.6 (p. 7)
NPT 012 > 6 SAÍDAS (NORMAIS E DE EMERGÊNCIA) > 6.1 Generalidades
6.1.6 As circulações não podem sofrer estreitamento em sua «largura», no sentido da «saída» do recinto, ...
```

## Business problem

At an engineering firm, every project must cite the **exact clause** of technical standards (Brazilian ABNT NBR, fire-department codes, laws and manuals), spread across hundreds of PDFs. Manual lookup is slow, and an LLM on its own makes up clauses. This tool gives AI agents (and people) a search that returns **standard, clause, page and verbatim text**, so every citation can be checked.

## Data and license

- **The document collection is not included.** ABNT and similar standards are copyrighted. The repository ships code only; each user points `NORMAS_RAIZ` at their own PDF collection.
- The local index behind the numbers below covers **280 documents** and **31,979 chunks**.
- Code released under the [MIT license](LICENSE).

## Approach

1. **Ingestion** (`normas.py ingest`): reads PDFs with PyMuPDF, infers standard, year and discipline from file and folder names, and **chunks by numbered clause** (6.1.6, Art. 12...) instead of fixed-size blocks, so each hit is a citable unit. Ingestion is incremental: only new or changed files are reprocessed (by SHA-1 hash).
2. **Index:** SQLite FTS5 with accent folding, plus filters for discipline, scope and validity (revoked standards are hidden by default).
3. **Editable catalog** (`catalogo.yaml`, generated): manual metadata fixes (standard, year, validity, "superseded by") apply on the next ingestion.
4. **MCP server** (`normas.py serve`): exposes `buscar_norma` (search) and `ler_item` (read clause) so LLM agents such as Claude can query and cite standards while they work.
5. **Evaluation** (`normas.py eval`): measures top-5 hit rate (hit@5) on questions with known correct standard and clause (`perguntas.yaml`).
6. **Collection hygiene** (`acervo.py`): normalizes file names and finds exact and near duplicates. It writes a CSV plan first and supports undo.

## Results

| Metric | Value |
|---|---|
| Indexed documents | 280 |
| Indexed chunks (clauses) | 31,979 |
| hit@5 on the evaluation set | **8/8 (100%)** |
| Chunking and metadata-inference self-test | ok |

> The evaluation set is still small (8 questions). See the limitations.

## How to run

Requirements: Python 3.11+ and [uv](https://docs.astral.sh/uv/). `uv` installs the dependencies declared in each script's header.

```bash
export NORMAS_RAIZ="/path/to/standards/folder"   # required for ingest and acervo.py
./normas.py teste                                 # self-test (no collection needed)
./normas.py ingest                                # builds normas.db and catalogo.yaml
./normas.py buscar "critério de nega para estacas" -d estrutural
./normas.py item "NBR 6122" 9.2.2.1 --ano 2010
./normas.py eval                                  # hit@5 on perguntas.yaml
./normas.py serve                                 # MCP server (stdio)
```

To use the index from an MCP client (for example, Claude Code):

```json
{ "mcpServers": { "normas": { "command": "/path/normas-rag/normas.py", "args": ["serve"] } } }
```

Tested in December 2026: `teste`, `buscar`, `eval`, and the error message from `ingest` without `NORMAS_RAIZ`.

## Docker (MCP server in a container)

The image (multi-stage, `python:3.12-slim`, non-root user, no secrets) holds only code and dependencies. **The index is not baked in:** mount the folder containing `normas.db` at `/data`.

```bash
docker build -t normas-rag .

# MCP server (stdio) using an existing index at ./dados/normas.db
docker run -i --rm -v "$PWD/dados:/data:ro" normas-rag serve

# build or update the index from the PDFs (read-only collection at /acervo)
docker run --rm -v "/path/to/standards:/acervo:ro" -v "$PWD/dados:/data" \
  -e NORMAS_RAIZ=/acervo normas-rag ingest
```

Tested on 2026-12-17 on Windows 11 (Docker Desktop 29.10, WSL2) with the real collection: 283 files, 263 PDFs indexed (21 via OCR), 3 scanned PDFs with no usable text (`ocr_pendente`), 17 non-PDF files skipped, 27,637 chunks, and hit@5 of 8/8 on `perguntas.yaml`. The MCP server answered `initialize`, `tools/list` and `ler_item` over stdio.

MCP client pointing to the container:

```json
{ "mcpServers": { "normas": { "command": "docker",
  "args": ["run", "-i", "--rm", "-v", "/path/dados:/data:ro", "normas-rag", "serve"] } } }
```

## Development

`pyproject.toml` and `uv.lock` pin the dependencies used in CI (the same as the script headers, plus `pytest` and `ruff`).

```bash
make setup      # uv sync --group dev
make lint       # ruff check + ruff format --check
make test       # pytest: self-tests, ingest, search, clause lookup, no-result case and eval
make eval-ci    # ingest + eval on a synthetic collection, as in CI
make docker-build docker-test
```

Tests do not use the real collection. `tests/fixtures/` holds 3 **fictitious** documents (a "standard" in two editions and a "law"), turned into PDFs at test time. CI (GitHub Actions) runs lint, formatting, tests and the evaluation on this synthetic set, then builds the Docker image and runs a smoke test. That synthetic hit@5 only proves the pipeline works and **does not measure** search quality on the real collection.

Environment variables: `NORMAS_RAIZ` (PDF folder), `NORMAS_DB` (index), `NORMAS_CATALOGO` (catalog), `NORMAS_PERGUNTAS` (evaluation set).

## Limitations

- **The evaluation set is small:** only 8 questions, generated from clause titles. The goal is 50 to 100 real project questions. The 100% figure should not be read as general accuracy.
- **Search is lexical only (FTS5),** with no embeddings: synonyms and loose paraphrases may be missed.
- Scanned PDFs: `ingest` runs OCR automatically with OCRmyPDF + Tesseract (por+eng) when `ocrmypdf` is installed. The Docker image ships both; outside it, install them separately. OCR copies are cached in `NORMAS_OCR` (`/data/ocr` in the container). Quality depends on the scan.
- Metadata inference relies on reasonably consistent file names (`acervo.py` helps with that).

## Next steps

- Grow `perguntas.yaml` with real questions and also report MRR.
- Hybrid search (FTS5 + embeddings) with reranking.
