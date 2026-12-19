"""VectorStore protocol with LocalVectorStore and Postgres+pgvector PgVectorStore implementations."""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol

from rcm.models import PolicyChunk, RetrievedPolicy
from rcm.rag.embeddings import Embedder, cosine_similarity, token_overlap_score


class VectorStore(Protocol):
    def upsert(self, chunks: list[PolicyChunk]) -> int: ...

    def search(
        self,
        query: str,
        tags: list[str] | None = None,
        top_k: int = 3,
    ) -> list[RetrievedPolicy]: ...

    def count(self) -> int: ...


def _hybrid_score(query: str, q_vec: list[float], chunk: PolicyChunk, tags: list[str] | None) -> float:
    vec_sim = cosine_similarity(q_vec, chunk.embedding)
    lex_sim = token_overlap_score(query, f"{chunk.title} {chunk.heading} {chunk.content}")
    tag_boost = 0.12 if (tags and any(t in chunk.domain_tags for t in tags)) else 0.0
    return float(max(0.0, min(1.0, 0.50 * vec_sim + 0.45 * lex_sim + tag_boost)))


class LocalVectorStore:
    def __init__(self, embedder: Embedder) -> None:
        self.embedder = embedder
        self._chunks: dict[str, PolicyChunk] = {}

    def upsert(self, chunks: list[PolicyChunk]) -> int:
        for chunk in chunks:
            if not chunk.embedding:
                chunk = chunk.model_copy(
                    update={"embedding": self.embedder.embed(f"{chunk.title} {chunk.heading} {chunk.content}")}
                )
            self._chunks[chunk.chunk_id] = chunk
        return len(chunks)

    def search(
        self,
        query: str,
        tags: list[str] | None = None,
        top_k: int = 3,
    ) -> list[RetrievedPolicy]:
        q_vec = self.embedder.embed(query)
        scored = [
            RetrievedPolicy(chunk=c, similarity=_hybrid_score(query, q_vec, c, tags))
            for c in self._chunks.values()
        ]
        scored.sort(key=lambda r: r.similarity, reverse=True)
        return scored[:top_k]

    def count(self) -> int:
        return len(self._chunks)


class PgVectorStore:
    """PostgreSQL + pgvector policy repository used in Docker Compose and AWS Aurora."""

    def __init__(self, database_url: str, embedder: Embedder, dim: int = 384) -> None:
        from pgvector.sqlalchemy import Vector
        from sqlalchemy import ARRAY, Column, Date, String, Text, create_engine, text
        from sqlalchemy.orm import declarative_base, sessionmaker

        self.embedder = embedder
        self.dim = dim
        self.engine = create_engine(database_url, pool_pre_ping=True)
        Base = declarative_base()

        class PolicyChunkRow(Base):  # type: ignore[valid-type, misc]
            __tablename__ = "rcm_policy_chunks"
            chunk_id = Column(String(128), primary_key=True)
            policy_id = Column(String(64), nullable=False, index=True)
            title = Column(String(256), nullable=False)
            section = Column(String(64), nullable=False)
            heading = Column(String(256), nullable=False, default="")
            owner = Column(String(128), nullable=False)
            version = Column(String(32), nullable=False)
            review_date = Column(Date, nullable=False)
            domain_tags: Any = Column(ARRAY(String), nullable=False)
            content = Column(Text, nullable=False)
            embedding = Column(Vector(dim), nullable=False)

        with self.engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(self.engine)
        self._row_cls: Any = PolicyChunkRow
        self._session_factory = sessionmaker(bind=self.engine)

    def upsert(self, chunks: list[PolicyChunk]) -> int:
        with self._session_factory() as session:
            for c in chunks:
                emb = c.embedding or self.embedder.embed(f"{c.title} {c.heading} {c.content}")
                session.merge(
                    self._row_cls(
                        chunk_id=c.chunk_id,
                        policy_id=c.policy_id,
                        title=c.title,
                        section=c.section,
                        heading=c.heading,
                        owner=c.owner,
                        version=c.version,
                        review_date=c.review_date,
                        domain_tags=c.domain_tags,
                        content=c.content,
                        embedding=emb,
                    )
                )
            session.commit()
        return len(chunks)

    def search(
        self,
        query: str,
        tags: list[str] | None = None,
        top_k: int = 3,
    ) -> list[RetrievedPolicy]:
        q_vec = self.embedder.embed(query)
        with self._session_factory() as session:
            rows = (
                session.query(self._row_cls)
                .order_by(self._row_cls.embedding.cosine_distance(q_vec))
                .limit(max(top_k * 4, 12))
                .all()
            )
            scored: list[RetrievedPolicy] = []
            for r in rows:
                chunk = PolicyChunk(
                    chunk_id=str(r.chunk_id),
                    policy_id=str(r.policy_id),
                    title=str(r.title),
                    section=str(r.section),
                    heading=str(r.heading),
                    owner=str(r.owner),
                    version=str(r.version),
                    review_date=r.review_date if isinstance(r.review_date, date) else date.fromisoformat(str(r.review_date)),
                    domain_tags=list(r.domain_tags),
                    content=str(r.content),
                    embedding=[float(x) for x in r.embedding],
                )
                scored.append(RetrievedPolicy(chunk=chunk, similarity=_hybrid_score(query, q_vec, chunk, tags)))
        scored.sort(key=lambda r: r.similarity, reverse=True)
        return scored[:top_k]

    def count(self) -> int:
        with self._session_factory() as session:
            return int(session.query(self._row_cls).count())
