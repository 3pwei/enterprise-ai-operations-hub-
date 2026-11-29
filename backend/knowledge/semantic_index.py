"""Build semantic vectors from the current database without blocking legacy readers."""

import argparse
from datetime import UTC, datetime

from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.config import Settings, settings
from backend.db import engine
from backend.knowledge.models import Chunk, Document, SemanticEmbedding
from backend.knowledge.semantic import EmbeddingUnavailable, embed_texts

BATCH_SIZE = 32


def rebuild(bind: Engine, config: Settings) -> int:
    corpus = (
        select(Chunk.document_id, Chunk.paragraph, Document.checksum,
               Document.title, Chunk.section, Chunk.excerpt)
        .join(Document, Document.id == Chunk.document_id)
        .order_by(Chunk.document_id, Chunk.paragraph)
    )
    if config.public_demo_mode:
        today = datetime.now(UTC).date()
        corpus = corpus.where(
            Document.department == "shared", Document.role == "all",
            or_(Document.expires_on.is_(None), Document.expires_on > today),
        )
    with Session(bind) as db:
        snapshot = db.execute(corpus).all()
    if not snapshot:
        raise ValueError("Publish the knowledge corpus before rebuilding the semantic index")

    vectors = []
    for start in range(0, len(snapshot), BATCH_SIZE):
        batch = snapshot[start:start + BATCH_SIZE]
        vectors.extend(embed_texts(
            [f"{row.title}\n{row.section}\n{row.excerpt}" for row in batch], config,
        ))

    postgres = bind.dialect.name == "postgresql"
    with Session(bind) as db, db.begin():
        # Publication writes Document before replacing its chunks. Keep the check and write
        # atomic with publication while leaving plain SELECTs available.
        db.execute(text("LOCK TABLE knowledge_documents IN SHARE MODE" if postgres
                        else "BEGIN IMMEDIATE"))
        if db.execute(corpus).all() != snapshot:
            raise ValueError("Knowledge corpus changed during indexing. Retry the rebuild.")

        insert = (postgres_insert if postgres else sqlite_insert)(SemanticEmbedding)
        db.execute(insert.on_conflict_do_update(
            index_elements=["document_id", "paragraph", "model", "dimensions"],
            set_={"embedding": insert.excluded.embedding},
        ), [
            {"document_id": row.document_id, "paragraph": row.paragraph,
             "model": config.knowledge_embedding_model,
             "dimensions": config.knowledge_embedding_dimensions, "embedding": embedding}
            for row, embedding in zip(snapshot, vectors, strict=True)
        ])
    return len(snapshot)


def main() -> None:
    command = argparse.ArgumentParser(description="Rebuild embeddings for the current knowledge corpus")
    command.parse_args()
    config = settings()
    try:
        count = rebuild(engine(), config)
    except (EmbeddingUnavailable, ValueError) as exc:
        command.exit(1, f"{exc}\n")
    print(f"{count} passages indexed ({config.knowledge_embedding_model}, "
          f"{config.knowledge_embedding_dimensions} dimensions)")


if __name__ == "__main__":
    main()
