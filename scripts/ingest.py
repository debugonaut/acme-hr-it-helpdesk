"""Load the HR/IT policy documents into the Chroma vector database.

Usage: python scripts/ingest.py [--reset]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.llm import build_embeddings  # noqa: E402
from app.rag import PolicyStore, load_policy_chunks  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest HR/IT policies into Chroma.")
    parser.add_argument("--reset", action="store_true", help="Re-embed and replace the collection even if it exists.")
    args = parser.parse_args()

    settings = get_settings()
    chunks = load_policy_chunks(settings.policies_dir)
    store = PolicyStore(settings.chroma_dir)

    if store.count() > 0 and not args.reset:
        print(f"Collection already has {store.count()} chunks. Use --reset to re-ingest.")
        return 0

    if not settings.llm_api_key:
        print("No API key is set. Add OPENAI_API_KEY or GEMINI_API_KEY to .env before ingesting.", file=sys.stderr)
        return 1

    added = store.ingest(chunks, build_embeddings(settings))
    sources = sorted({c.source for c in chunks})
    print(f"Ingested {added} chunks from {len(sources)} policy documents into {settings.chroma_dir}:")
    for src in sources:
        print(f"  - {src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
