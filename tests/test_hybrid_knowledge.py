import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import httpx2
import pytest
from openai import OpenAI
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from backend.config import settings
from backend.db import Base
from backend.knowledge import semantic, semantic_index
from backend.knowledge.index import DocumentSpec, load_corpus, publish
from backend.knowledge.models import SemanticEmbedding
from backend.knowledge.search import Question, search
from backend.models import User

VECTORS = {
    "請購前置檢查": [0.0, 1.0, 0.0],
    "供應商詢價": [1.0, 0.0, 0.0],
    "黑名單解除": [1.0, 0.0, 0.0],
    "緊急豁免": [1.0, 0.0, 0.0],
}
QUESTION = "如果這個零件就原廠有賣，還得再找兩家公司嗎？"


@pytest.fixture(params=["sqlite", "postgresql"])
def database(request, tmp_path):
    if request.param == "sqlite":
        db_engine = create_engine(f"sqlite:///{tmp_path / 'hybrid.db'}")

        @event.listens_for(db_engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(db_engine)
        yield db_engine
        db_engine.dispose()
        return

    url = os.getenv("TEST_PGVECTOR_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_PGVECTOR_DATABASE_URL to run the pgvector integration test")
    admin = create_engine(url)
    schema = "hybrid_" + uuid4().hex
    with admin.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    db_engine = create_engine(
        url, connect_args={"options": f"-c search_path={schema},public"}, poolclass=NullPool,
    )
    try:
        # Force creation in the test schema even if the database already has public tables.
        Base.metadata.create_all(db_engine, checkfirst=False)
        yield db_engine
    finally:
        db_engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def service(database, monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_SEMANTIC_ENABLED", "true")
    monkeypatch.setenv("KNOWLEDGE_EMBEDDING_API_KEY", "embedding-test")
    monkeypatch.setenv("KNOWLEDGE_EMBEDDING_DIMENSIONS", "3")
    monkeypatch.setenv("KNOWLEDGE_EMBEDDING_TIMEOUT", "0.2")
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "false")
    settings.cache_clear()

    class Provider:
        def __init__(self):
            self.calls = []
            self.fail = False

        def handle(self, request):
            payload = json.loads(request.content)
            self.calls.append(payload)
            assert request.url.path == "/v1/embeddings"
            assert payload["model"] == settings().knowledge_embedding_model
            assert payload["dimensions"] == 3
            assert request.extensions["timeout"]["read"] == 0.2
            if self.fail:
                raise httpx2.ReadTimeout("simulated provider deadline", request=request)
            data = []
            for index, value in enumerate(payload["input"]):
                if value in (QUESTION, "三家", "三家、填寫欄位"):
                    vector = [1.0, 0.0, 0.0]
                else:
                    vector = next((v for heading, v in VECTORS.items() if heading in value),
                                  [0.0, 0.0, 1.0])
                data.append({"index": index, "embedding": vector, "object": "embedding"})
            # Provider order is independent of the input-to-vector mapping.
            return httpx2.Response(200, json={
                "data": data[::-1], "model": payload["model"], "object": "list",
                "usage": {"prompt_tokens": 0, "total_tokens": 0},
            })

    provider = Provider()

    def client(**kwargs):
        return OpenAI(**kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(provider.handle)))

    monkeypatch.setattr(semantic, "OpenAI", client)
    with Session(database) as db, db.begin():
        load_corpus(db)
        db.add_all([User(id=1, name="Analyst", role="analyst", active=True),
                    User(id=2, name="Manager", role="manager", active=True)])
    yield provider
    settings.cache_clear()


def retrieve(database, message=QUESTION, actor_id=1, **filters):
    with Session(database) as db:
        citations, strategy = search(
            db, db.get_one(User, actor_id), Question(message=message, filters=filters),
        )
        return [c.reference for c in citations], strategy


def test_hybrid_index_filtering_fusion_and_timeout(database, service, monkeypatch):
    dialect = "pgvector" if database.dialect.name == "postgresql" else "sqlite-vector"
    legacy = "keyword+" + dialect
    hybrid = "hybrid+" + dialect
    assert retrieve(database) == ([], legacy)
    assert service.calls == []
    count = semantic_index.rebuild(database, settings())
    assert count > 0
    assert semantic_index.rebuild(database, settings()) == count

    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(SemanticEmbedding)) == count
        assert db.execute(select(
            SemanticEmbedding.model, SemanticEmbedding.dimensions,
        ).distinct()).one() == ("text-embedding-3-small", 3)

    assert retrieve(database) == (["purchase-sop@2#2.1"], hybrid)
    assert retrieve(database, "三家") == (["purchase-sop@2#2.1"], hybrid)
    assert retrieve(database, "三家、填寫欄位")[0] == [
        "purchase-sop@2#2.1", "purchase-sop@2#1.1",
    ]
    calls = len(service.calls)
    assert retrieve(database, document_id="supplier-exception") == ([], legacy)
    assert retrieve(database, actor_id=2, document_id="archive-approval") == ([], legacy)
    assert retrieve(database, document_id="purchase-sop", version=1) == ([], legacy)
    assert retrieve(database, "這筆用 v1 還是 v2？", version=2) == ([], legacy)
    assert len(service.calls) == calls

    service.fail = True
    assert retrieve(database, "三家") == (["purchase-sop@2#2.1"], legacy)
    assert len(service.calls) == calls + 1
    with pytest.raises(semantic.EmbeddingUnavailable, match="APITimeoutError"):
        semantic_index.rebuild(database, settings())
    service.fail = False
    assert retrieve(database) == (["purchase-sop@2#2.1"], hybrid)

    monkeypatch.setenv("KNOWLEDGE_EMBEDDING_MODEL", "text-embedding-3-large")
    settings.cache_clear()
    assert retrieve(database) == ([], legacy)
    monkeypatch.setenv("KNOWLEDGE_EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.setenv("KNOWLEDGE_SEMANTIC_ENABLED", "false")
    settings.cache_clear()
    assert retrieve(database) == ([], legacy)


def test_publish_during_embedding_preserves_legacy_and_invalidates_old_vectors(
    database, service, monkeypatch,
):
    config = settings()
    semantic_index.rebuild(database, config)
    original = semantic_index.embed_texts

    def embed_while_publishing(texts, config):
        assert retrieve(database) == (
            ["purchase-sop@2#2.1"],
            "hybrid+pgvector" if database.dialect.name == "postgresql" else "hybrid+sqlite-vector",
        )
        spec = DocumentSpec(
            id="purchase-sop", title="採購作業 SOP", version=3, department="shared",
            role="all", updated_at=datetime.now(UTC),
        )
        with Session(database) as db, db.begin():
            publish(db, spec, "## 供應商詢價\n關鍵詞：三家\n新版採購流程。")
        return original(texts, config)

    monkeypatch.setattr(semantic_index, "embed_texts", embed_while_publishing)
    with pytest.raises(ValueError, match="corpus changed"):
        semantic_index.rebuild(database, config)
    citations, strategy = retrieve(database, "三家")
    assert citations == ["purchase-sop@3#1.1"]
    assert strategy.startswith("keyword+")
