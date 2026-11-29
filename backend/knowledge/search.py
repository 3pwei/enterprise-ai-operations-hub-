"""Apply identity and metadata constraints before computing relevance or returning text."""

import logging
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, literal, or_, select
from sqlalchemy.orm import Session

from backend import demo
from backend.config import settings
from backend.knowledge.embedding import embed, normalize
from backend.knowledge.index import Department
from backend.knowledge.models import Chunk, Document, Lookup, SemanticEmbedding
from backend.knowledge.semantic import EmbeddingUnavailable, embed_texts
from backend.models import Audit, User
from backend.security import verify_capability

logger = logging.getLogger(__name__)
TOOL = "knowledge_search"
RESULT_LIMIT = 4
SOURCE = "knowledge.documents"
VERSION = re.compile(r"(?<![a-z0-9])v([1-9][0-9]{0,8})(?![a-z0-9])|第\s*([1-9][0-9]{0,8})\s*版", re.IGNORECASE)
PROCUREMENT_OVERVIEW = re.compile(
    r"(?:請問\s*|請說明\s*|介紹一下\s*)?(?:公司的?\s*)?"
    r"(?:採購|請購)(?:作業)?(?:的)?(?:步驟|流程)"
    r"(?:\s*(?:有(?:哪些|哪幾步)|是什[麼么]|是甚麼|怎麼走|怎麼做|如何進行))?(?:嗎|呢)?"
)
PROCUREMENT_SECTIONS = (
    ("purchase-sop", "採購作業步驟"),
    ("purchase-sop", "詢價"),
    ("purchase-sop", "三方比對"),
    ("approval-policy", "簽核門檻"),
)
# Require both a policy topic and the detail the document actually covers.
PARAPHRASES = {
    "請購資料": (
        r"買料|申請採購|申請購買|請購(?:單)?",
        r"(?:填寫|要填|須填|需填|得填|提供|準備)(?:哪些|什麼|甚麼|哪幾項)(?:基本)?(?:資料|資訊|欄位)",
    ),
    "簽核門檻": (
        r"財務(?:主管|長)",
        r"金額|多少|多貴|幾萬|幾元|幾塊",
        r"(?:需要|要|須|才|開始).{0,6}(?:簽字|簽名|簽核|加簽)",
    ),
    "循環盤點": (
        r"(?<![a-z0-9])[abc] [級類](?:料|物料|商品)",
        r"點貨|清點|核對庫存|數庫存",
        r"多久|每隔|多常|幾次",
    ),
    "不良品": (
        r"沒通過檢驗|驗貨沒過|檢查沒過|驗收沒過",
        r"怎麼處理|怎麼辦|如何處理|要放哪",
    ),
    "客訴": (r"客戶投訴|客人投訴", r"多久|幾小時|多少時間|何時", r"回應|回覆|回信|答覆"),
}
# Match permissions to both the existing synthetic identity and its current role.
DEMO_PERMISSIONS = {
    (1, "analyst"): ("shared", "operations", "quality"),
    (2, "manager"): ("shared", "procurement"),
}


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department: Department | None = None
    document_id: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]{1,59}$")
    version: int | None = Field(default=None, ge=1, le=999_999_999)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=2, max_length=1000)
    filters: Filters = Field(default_factory=Filters)

    @field_validator("message")
    @classmethod
    def trim_question(cls, message: str) -> str:
        if len(message.strip()) < 2:
            raise ValueError("Question is required")
        return message.strip()


class Citation(BaseModel):
    document_id: str
    title: str
    version: int
    department: Department
    updated_at: datetime
    section: str
    paragraph: str
    excerpt: str

    @field_validator("updated_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)

    @property
    def reference(self) -> str:
        return f"{self.document_id}@{self.version}#{self.paragraph}"


def scope(db: Session, user: User) -> tuple[tuple[str, ...], tuple[str, ...]]:
    workspace_id = demo.workspace_id(db, user)
    if settings().public_demo_mode:
        workspace = db.get(demo.DemoWorkspace, workspace_id) if workspace_id else None
        if (
            not workspace or workspace.created_at.replace(tzinfo=UTC) < datetime.now(UTC) - timedelta(seconds=demo.MAX_AGE)
            or user.role not in ("analyst", "manager")
        ):
            raise PermissionError("Active simulation session required")
        return ("shared",), ("all",)
    if workspace_id is not None or (user.id, user.role) not in DEMO_PERMISSIONS:
        raise PermissionError("Knowledge access unavailable for this identity")
    return DEMO_PERMISSIONS[user.id, user.role], ("all", user.role)


def keyword_weight(query: str, keywords: list[str]) -> float:
    lengths = [
        len(term) for term in keywords
        if re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", query)
    ]
    return min(1.0, max(lengths, default=0) / 8)


def search(db: Session, user: User, question: Question) -> tuple[list[Citation], str]:
    departments, roles = scope(db, user)
    vector = db.get_bind().dialect.name == "postgresql"
    strategy = "keyword+pgvector" if vector else "keyword+sqlite-vector"
    today = datetime.now(UTC).date()
    filters = question.filters
    versions = {int(first or second) for first, second in VERSION.findall(question.message)}
    if filters.version is not None:
        versions.add(filters.version)
    query = normalize(question.message)
    paraphrases = {
        keyword for keyword, patterns in PARAPHRASES.items()
        if all(re.search(pattern, query) for pattern in patterns)
    }
    query_embedding = embed(query)
    if len(versions) > 1 or not any(query_embedding):
        return [], strategy

    eligible = select(
        Document.id.label("document_id"), Document.title, Document.version,
        Document.department, Document.updated_at, Chunk.paragraph, Chunk.section,
        Chunk.excerpt, Chunk.keywords, Chunk.embedding,
    ).join(Chunk, Chunk.document_id == Document.id).where(
        Document.department.in_(departments), Document.role.in_(roles),
        or_(Document.expires_on.is_(None), Document.expires_on > today),
    )
    if filters.department is not None:
        eligible = eligible.where(Document.department == filters.department)
    if filters.document_id is not None:
        eligible = eligible.where(Document.id == filters.document_id)
    if versions:
        eligible = eligible.where(Document.version == versions.pop())

    scoped = eligible.cte("eligible_passages")
    if vector:
        scoped = scoped.prefix_with("MATERIALIZED", dialect="postgresql")
    similarity = (
        1 - scoped.c.embedding.cosine_distance(query_embedding) if vector else literal(0.0)
    )
    statement = select(scoped, similarity.label("similarity"))
    config = settings()
    semantic_query = None
    if config.knowledge_semantic_enabled and not config.public_demo_mode:
        indexed = scoped.outerjoin(SemanticEmbedding, and_(
            SemanticEmbedding.document_id == scoped.c.document_id,
            SemanticEmbedding.paragraph == scoped.c.paragraph,
            SemanticEmbedding.model == config.knowledge_embedding_model,
            SemanticEmbedding.dimensions == config.knowledge_embedding_dimensions,
        ))
        missing = select(1).select_from(indexed).where(SemanticEmbedding.document_id.is_(None))
        if db.scalar(select(select(1).select_from(scoped).exists() & ~missing.exists())):
            try:
                semantic_query, = embed_texts([question.message], config, query=True)
            except EmbeddingUnavailable as exc:
                logger.warning("Semantic knowledge retrieval fell back: %s", exc)
            else:
                semantic_value = (
                    1 - SemanticEmbedding.embedding.cosine_distance(semantic_query)
                    if vector else SemanticEmbedding.embedding
                )
                statement = statement.select_from(indexed).add_columns(
                    semantic_value.label("semantic_value"),
                )

    passages = db.execute(statement.order_by(scoped.c.paragraph)).mappings().all()
    overview_query = normalize(VERSION.sub(" ", question.message))
    if PROCUREMENT_OVERVIEW.fullmatch(overview_query):
        lexical = []
        for document_id, keyword in PROCUREMENT_SECTIONS:
            passage = next((row for row in passages
                            if row["document_id"] == document_id and keyword in row["keywords"]), None)
            if passage is not None:
                lexical.append(Citation.model_validate(passage))
    else:
        ranked: list[tuple[float, Citation]] = []
        paraphrase_matches: list[tuple[float, Citation]] = []
        for row in passages:
            exact = keyword_weight(query, row["keywords"])
            alternate = min(1.0, max(map(len, paraphrases.intersection(row["keywords"])), default=0) / 8)
            if not (exact or alternate):
                continue
            cosine = row["similarity"] if vector else sum(
                left * right for left, right in zip(query_embedding, row["embedding"], strict=True)
            )
            citation = Citation.model_validate(row)
            score = 0.65 * (exact or alternate) + 0.35 * max(0.0, min(1.0, cosine or 0.0))
            (ranked if exact else paraphrase_matches).append((score, citation))
        ranked = ranked or paraphrase_matches
        ranked.sort(key=lambda item: (-item[0], item[1].reference))
        lexical = [citation for _, citation in ranked[:RESULT_LIMIT]]

    # A publication may invalidate vectors while the provider handles the query.
    # The outer join checks coverage again in the snapshot used for final retrieval.
    if semantic_query is None or any(row["semantic_value"] is None for row in passages):
        return lexical, strategy

    semantic: list[tuple[float, Citation]] = []
    for row in passages:
        value = row["semantic_value"]
        cosine = value if vector else sum(
            left * right for left, right in zip(semantic_query, value, strict=True)
        )
        if cosine >= config.knowledge_semantic_min_similarity:
            semantic.append((cosine, Citation.model_validate(row)))
    semantic.sort(key=lambda item: (-item[0], item[1].reference))
    return fuse(lexical, [citation for _, citation in semantic[:RESULT_LIMIT]]), (
        "hybrid+pgvector" if vector else "hybrid+sqlite-vector"
    )


def fuse(lexical: list[Citation], semantic: list[Citation]) -> list[Citation]:
    """Reciprocal rank fusion keeps each lane's scores on a comparable scale."""
    citations: dict[str, Citation] = {}
    scores: dict[str, float] = {}
    for candidates in (lexical, semantic):
        for rank, citation in enumerate(candidates, 1):
            ref = citation.reference
            citations[ref] = citation
            scores[ref] = scores.get(ref, 0.0) + 1 / (10 + rank)
    # Python's stable sort keeps the lexical candidate first on equal scores.
    return sorted(citations.values(), key=lambda citation: -scores[citation.reference])[:RESULT_LIMIT]


def invoke(db: Session, capability: str, question: Question, request_id: UUID) -> dict:
    actor = 0
    outcome = "denied"
    citations: list[Citation] = []
    try:
        user = verify_capability(db, capability)
        actor = user.id
        citations, strategy = search(db, user, question)
        outcome = "matched" if citations else "no_evidence"
    except PermissionError:
        raise
    except Exception:
        outcome = "error"
        db.rollback()
        raise
    finally:
        db.add(Audit(actor_id=actor, tool=TOOL, outcome=outcome))
        db.add(Lookup(request_id=str(request_id), actor_id=actor, outcome=outcome,
                      filters=question.filters.model_dump(exclude_none=True),
                      references=[citation.reference for citation in citations]))
        db.commit()
    return {"source": SOURCE, "data": {
        "strategy": strategy, "citations": [citation.model_dump(mode="json") for citation in citations],
    }}
