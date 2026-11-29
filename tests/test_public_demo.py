from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.api import app
from backend.config import settings
from backend.db import engine
from backend.models import DemoWorkspace, PurchaseOrder


def make_client():
    return TestClient(app, base_url="https://demo.example.test")


def test_independent_visitors_and_role_simulation(configured, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    settings.cache_clear()
    with make_client() as first, make_client() as second:
        assert first.post("/api/demo/session").status_code == 200
        assert second.post("/api/demo/session").status_code == 200
        assert first.get("/api/products").json()[1]["inventory"] == 4
        assert second.get("/api/products").json()[1]["inventory"] == 4
        assert first.put("/api/products/P-300", json={"name": "test", "inventory": 10,
            "reorder_point": 20}).status_code == 403
        assert first.post("/api/demo/role", json={"role": "manager"}).status_code == 200
        assert first.put("/api/products/P-300", json={"name": "test", "inventory": 10,
            "reorder_point": 20}).status_code == 200
        assert first.get("/api/products").json()[1]["inventory"] == 10
        assert second.get("/api/products").json()[1]["inventory"] == 4
        assert first.get("/api/catalog/changes").json()[0]["target"] == "P-300"
        assert second.get("/api/catalog/changes").json() == []
        first_rule = first.get("/api/rules").json()["active"]["id"]
        assert first.post("/api/rules", json={"formula": "safety_stock", "safety_stock": 5,
                                            "expected_rule_id": first_rule}).status_code == 201
        assert second.get("/api/rules").json()["active"]["formula"] == "standard"
        assert first.post("/api/workflows", json={"message": "請評估採購 P-300"}).json()["quantity"] == 15
        assert second.get("/api/workflows").json() == []
        assert first.get("/api/dashboard").status_code == 403
        assert first.post("/api/chat", json={"message": "簽核 1"}).status_code == 403
        assert first.get("/api/products", headers={"Authorization": "Bearer example-manager-token-at-least-24-characters"}).status_code == 200
        with make_client() as anonymous:
            assert anonymous.get("/api/products", headers={"Authorization": "Bearer example-manager-token-at-least-24-characters"}).status_code == 401


def test_cross_session_submission_and_approval_are_blocked(configured, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    settings.cache_clear()
    with make_client() as first, make_client() as second:
        first.post("/api/demo/session")
        second.post("/api/demo/session")
        flow = first.post("/api/workflows", json={"message": "請評估採購 P-300"}).json()
        assert flow["quantity"] == 16
        assert first.post(f"/api/workflows/{flow['id']}/submit").status_code == 403
        second.post("/api/demo/role", json={"role": "manager"})
        assert second.get(f"/api/workflows/{flow['id']}").status_code == 404
        assert second.post(f"/api/workflows/{flow['id']}/submit").status_code == 404
        first.post("/api/demo/role", json={"role": "manager"})
        submitted = first.post(f"/api/workflows/{flow['id']}/submit")
        assert submitted.status_code == 200, submitted.text
        assert first.get(f"/api/workflows/{flow['id']}/approval").json()["data"]["status"] == "pending"
        assert second.get(f"/api/workflows/{flow['id']}/approval").status_code == 404
        with Session(engine()) as db:
            assert db.scalar(select(func.count()).select_from(PurchaseOrder)) == 5


def test_expired_workspace_removed_on_new_session(configured, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    settings.cache_clear()
    with make_client() as visitor:
        visitor.post("/api/demo/session")
        with Session(engine()) as db:
            old = db.scalar(select(DemoWorkspace))
            old.created_at = datetime.now(UTC) - timedelta(days=2)
            db.commit()
        assert visitor.post("/api/demo/session").status_code == 200
        with Session(engine()) as db:
            assert db.scalar(select(func.count()).select_from(DemoWorkspace)) == 1


def test_public_cookie_can_be_scoped_to_operations_path(configured, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
    monkeypatch.setenv("DEMO_COOKIE_PATH", "/operations/")
    settings.cache_clear()
    with make_client() as visitor:
        response = visitor.post("/api/demo/session")
        assert response.status_code == 200
        cookie = response.headers["set-cookie"]
        assert "Path=/operations/" in cookie
        assert "Secure" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=strict" in cookie
        assert "Max-Age=86400" in cookie


def test_public_semantic_lookup_via_mcp(configured, monkeypatch):
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    from backend.knowledge.semantic_index import rebuild

    question = "如果這個零件就原廠有賣，還得再找兩家公司嗎？"
    unrelated = "公司尾牙要去哪家餐廳？"
    requests = []

    class Embeddings(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(payload["input"])
            if payload["input"] == ["逾時測試 三家"]:
                self.send_error(503)
                return
            data = [
                {"index": index, "object": "embedding",
                 "embedding": [1.0, 0.0] if value == question or "供應商詢價" in value else [0.0, 1.0]}
                for index, value in enumerate(payload["input"])
            ]
            if payload["input"] == [unrelated]:
                data[0]["embedding"] = [-1.0, 0.0]
            result = {"data": data, "model": payload["model"], "object": "list",
                      "usage": {"prompt_tokens": 1, "total_tokens": 1}}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Embeddings) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            monkeypatch.setenv("PUBLIC_DEMO_MODE", "true")
            monkeypatch.setenv("KNOWLEDGE_SEMANTIC_ENABLED", "true")
            monkeypatch.setenv("KNOWLEDGE_EMBEDDING_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
            monkeypatch.setenv("KNOWLEDGE_EMBEDDING_DIMENSIONS", "2")
            settings.cache_clear()
            with make_client() as visitor:
                assert visitor.post("/api/demo/session").status_code == 200
                assert visitor.post("/api/demo/role", json={"role": "manager"}).status_code == 200
                initial = visitor.post("/api/knowledge/query", json={"message": question}).json()
                assert initial["status"] == "no_evidence"
                assert requests == []

                count = rebuild(engine(), settings())
                assert count == len(requests[0])
                assert all("PROC-EX-719" not in passage and "QA-RT-284" not in passage
                           and "OLD-APP-700" not in passage for passage in requests[0])
                result = visitor.post("/api/knowledge/query", json={"message": question}).json()
                assert result["status"] == "answered"
                assert result["mode"] == "mock"
                assert result["trace"][0]["strategy"] == "hybrid+sqlite-vector"
                assert [(c["document_id"], c["paragraph"]) for c in result["citations"]] == [
                    ("purchase-sop", "2.1"),
                ]

                unknown = visitor.post("/api/knowledge/query", json={"message": unrelated}).json()
                assert unknown["status"] == "no_evidence"
                calls = len(requests)
                for filters in ({"document_id": "supplier-exception"},
                                {"document_id": "archive-approval"}, {"version": 1, "document_id": "purchase-sop"}):
                    blocked = visitor.post(
                        "/api/knowledge/query", json={"message": question, "filters": filters},
                    ).json()
                    assert blocked["status"] == "no_evidence"
                assert len(requests) == calls
                fallback = visitor.post("/api/knowledge/query", json={"message": "逾時測試 三家"}).json()
                assert fallback["status"] == "answered"
                assert fallback["trace"][0]["strategy"] == "keyword+sqlite-vector"
        finally:
            server.shutdown()
            worker.join()
