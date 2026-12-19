"""Policy RAG: ingest HR/IT policy markdown into Chroma and search it with sources."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import chromadb

COLLECTION_NAME = "acme_policies"
MAX_CHUNK_CHARS = 1100


@dataclass
class Chunk:
    id: str
    text: str
    source: str
    title: str
    section: str


@dataclass
class RetrievedPassage:
    text: str
    source: str
    title: str
    section: str
    similarity: float

    def citation(self) -> str:
        return f"{self.source} - {self.section}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def _split_long(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split a long section on paragraph boundaries so each piece is <= limit chars."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if current and len(current) + len(para) + 2 > limit:
            parts.append(current.strip())
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        parts.append(current.strip())
    return parts


def split_markdown(source: str, text: str) -> list[Chunk]:
    """Split a policy document into section chunks (one per `##` heading)."""
    lines = text.splitlines()
    title = Path(source).stem.replace("_", " ").title()
    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            break

    sections: list[tuple[str, str]] = []
    current_heading = "Overview"
    current_lines: list[str] = []
    intro_lines: list[str] = []
    in_section = False
    for line in lines:
        if line.startswith("## "):
            if in_section:
                sections.append((current_heading, "\n".join(current_lines).strip()))
            elif intro_lines:
                sections.append(("Overview", "\n".join(intro_lines).strip()))
            current_heading = line[3:].strip()
            current_lines = []
            in_section = True
        elif in_section:
            current_lines.append(line)
        else:
            intro_lines.append(line)
    if in_section:
        sections.append((current_heading, "\n".join(current_lines).strip()))

    chunks: list[Chunk] = []
    for heading, body in sections:
        # Skip the intro block if it only holds the title/owner lines.
        body = body.strip()
        if heading == "Overview" and len(body) < 40:
            continue
        section_text = f"## {heading}\n{body}" if body else f"## {heading}"
        for i, piece in enumerate(_split_long(f"{title}\n\n{section_text}")):
            chunks.append(
                Chunk(
                    id=f"{_slug(Path(source).stem)}::{_slug(heading)}::{i}",
                    text=piece,
                    source=source,
                    title=title,
                    section=heading,
                )
            )
    return chunks


def load_policy_chunks(policies_dir: str | Path) -> list[Chunk]:
    directory = Path(policies_dir)
    chunks: list[Chunk] = []
    for path in sorted(directory.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        chunks.extend(split_markdown(path.name, text))
    return chunks


class PolicyStore:
    """Thin wrapper around a persistent Chroma collection with cosine similarity."""

    def __init__(self, persist_dir: str | Path, collection_name: str = COLLECTION_NAME):
        self.persist_dir = str(persist_dir)
        self.collection_name = collection_name
        self._client = chromadb.PersistentClient(path=self.persist_dir)
        self._collection = self._client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"}
        )

    def count(self) -> int:
        return int(self._collection.count())

    def reset(self) -> None:
        try:
            self._client.delete_collection(self.collection_name)
        except Exception:  # collection may not exist yet
            pass
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name, metadata={"hnsw:space": "cosine"}
        )

    def ingest(self, chunks: Iterable[Chunk], embeddings: Any) -> int:
        chunks = list(chunks)
        self.reset()
        if not chunks:
            return 0
        vectors = embeddings.embed_documents([c.text for c in chunks])
        self._collection.add(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            embeddings=[list(map(float, v)) for v in vectors],
            metadatas=[{"source": c.source, "title": c.title, "section": c.section} for c in chunks],
        )
        return len(chunks)

    def search(
        self,
        query: str,
        embeddings: Any,
        k: int = 4,
        min_similarity: float = 0.25,
    ) -> list[RetrievedPassage]:
        total = self.count()
        if total == 0:
            return []
        vector = embeddings.embed_query(query)
        result = self._collection.query(
            query_embeddings=[list(map(float, vector))],
            n_results=min(k, total),
            include=["documents", "metadatas", "distances"],
        )
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        dists = (result.get("distances") or [[]])[0]
        passages: list[RetrievedPassage] = []
        for doc, meta, dist in zip(docs, metas, dists):
            similarity = 1.0 - float(dist)  # cosine distance -> similarity
            if similarity < min_similarity:
                continue
            passages.append(
                RetrievedPassage(
                    text=doc,
                    source=meta.get("source", "unknown"),
                    title=meta.get("title", ""),
                    section=meta.get("section", ""),
                    similarity=similarity,
                )
            )
        return passages


def ensure_ingested(settings: Any, embeddings: Any, store: PolicyStore | None = None) -> tuple[PolicyStore, int]:
    """Load the policies into Chroma if the collection is empty."""
    store = store or PolicyStore(settings.chroma_dir)
    if store.count() == 0:
        added = store.ingest(load_policy_chunks(settings.policies_dir), embeddings)
        return store, added
    return store, 0
