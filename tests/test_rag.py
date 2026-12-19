import hashlib
import math
import re

from app.rag import PolicyStore, load_policy_chunks, split_markdown


class FakeEmbeddings:
    """Deterministic bag-of-words embeddings so the test needs no API key."""

    dims = 128

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dims
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            idx = int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dims
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts):
        return [self._embed(t) for t in texts]

    def embed_query(self, text):
        return self._embed(text)


def test_split_markdown_creates_section_chunks():
    md = "# Test Policy\n\nOwner: HR\n\n## First Section\n\nSome text.\n\n## Second Section\n\nMore text."
    chunks = split_markdown("test_policy.md", md)
    sections = [c.section for c in chunks]
    assert sections == ["First Section", "Second Section"]
    assert all(c.source == "test_policy.md" for c in chunks)
    assert all(c.title == "Test Policy" for c in chunks)
    assert len({c.id for c in chunks}) == len(chunks)


def test_all_policies_load_with_expected_sources():
    chunks = load_policy_chunks("policies")
    sources = {c.source for c in chunks}
    assert {
        "leave_policy.md",
        "remote_work_policy.md",
        "it_security_policy.md",
        "it_equipment_policy.md",
        "expense_policy.md",
        "benefits_policy.md",
        "it_support_policy.md",
        "onboarding_policy.md",
    } <= sources
    assert len(chunks) >= 40
    assert len({c.id for c in chunks}) == len(chunks)


def test_store_ingest_and_search_returns_sources(tmp_path):
    store = PolicyStore(tmp_path / "chroma")
    chunks = load_policy_chunks("policies")
    added = store.ingest(chunks, FakeEmbeddings())
    assert added == len(chunks)
    assert store.count() == added

    passages = store.search(
        "meal limit during business travel hotel reimbursement",
        FakeEmbeddings(),
        k=4,
        min_similarity=0.0,
    )
    assert passages
    assert passages[0].source == "expense_policy.md"
    assert passages[0].citation() == "expense_policy.md - Meals During Business Travel"
    assert all(p.similarity > 0 for p in passages)


def test_high_similarity_threshold_returns_nothing_for_missing_policy(tmp_path):
    store = PolicyStore(tmp_path / "chroma")
    store.ingest(load_policy_chunks("policies"), FakeEmbeddings())
    passages = store.search("dress code", FakeEmbeddings(), k=4, min_similarity=0.95)
    assert passages == []
