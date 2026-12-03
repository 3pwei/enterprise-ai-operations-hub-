"""Compare held-out Traditional Chinese retrieval against the same isolated corpus."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.orm import Session

from backend.config import settings
from backend.db import engine
from backend.knowledge.search import Question, search
from backend.knowledge.semantic import EmbeddingUnavailable
from backend.knowledge.semantic_index import rebuild
from backend.models import User
from backend.seed import initialize

CASES = Path(__file__).resolve().parents[1] / "tests/fixtures/hybrid_knowledge_cases.json"


def evaluate(cases, *, hybrid: bool) -> dict:
    os.environ["KNOWLEDGE_SEMANTIC_ENABLED"] = str(hybrid)
    settings.cache_clear()
    details = []
    with Session(engine()) as db:
        for case in cases:
            user = db.get_one(User, {"analyst": 1, "manager": 2}[case["role"]])
            question = Question(message=case["message"], filters=case.get("filters", {}))
            citations, strategy = search(db, user, question)
            if hybrid and case["expected"] and not strategy.startswith("hybrid+"):
                raise RuntimeError(f"{case['id']}: semantic retrieval fell back to {strategy}")
            expected = set(case["expected"])
            actual = [citation.reference for citation in citations]
            details.append({
                "id": case["id"], "expected": case["expected"], "returned": actual,
                "strategy": strategy, "correct": len(expected.intersection(actual)),
            })

    positive = [row for row in details if row["expected"]]
    negative = [row for row in details if not row["expected"]]
    return {
        "top1_hit": [sum(bool(row["returned"] and row["returned"][0] in row["expected"])
                         for row in positive), len(positive)],
        "complete_evidence_at4": [sum(row["correct"] == len(row["expected"])
                                      for row in positive), len(positive)],
        "paragraph_recall_at4": [sum(row["correct"] for row in positive),
                                 sum(len(row["expected"]) for row in positive)],
        "citation_precision_at4": [sum(row["correct"] for row in details),
                                    sum(len(row["returned"]) for row in details)],
        "correct_abstentions": [sum(not row["returned"] for row in negative), len(negative)],
        "cases": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-only", action="store_true")
    parser.add_argument("--cases", type=Path, default=CASES, help="Override the retrieval fixture.")
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    with TemporaryDirectory() as directory:
        os.environ["DATABASE_URL"] = f"sqlite:///{directory}/held-out.db"
        os.environ["PUBLIC_DEMO_MODE"] = "false"
        settings.cache_clear()
        initialize()
        try:
            result = {"baseline": evaluate(cases, hybrid=False)}
            if not args.baseline_only:
                config = settings()
                rebuild(engine(), config)
                result["model"] = config.knowledge_embedding_model
                result["dimensions"] = config.knowledge_embedding_dimensions
                result["min_similarity"] = config.knowledge_semantic_min_similarity
                result["hybrid"] = evaluate(cases, hybrid=True)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except (EmbeddingUnavailable, RuntimeError) as exc:
            parser.exit(1, f"Evaluation did not complete: {exc}\n")
        finally:
            engine().dispose()


if __name__ == "__main__":
    main()
