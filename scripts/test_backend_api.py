"""End-to-end verification tests for FastAPI Backend + ChromaDB integration."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Use isolated temporary SQLite DB for tests so user's app.db stays clean
TEST_DB = ROOT / "data" / "test_app.db"
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["APP_DB_PATH"] = str(TEST_DB)

from backend.main import app  # noqa: E402


def run_tests() -> None:
    with TestClient(app) as client:
        # 1. Health & ChromaDB check
        r = client.get("/api/v1/health")
        assert r.status_code == 200 and r.json()["status"] == "ok", r.text

        r = client.get("/api/v1/health/ready")
        assert r.status_code == 200, r.text
        ready_data = r.json()
        print("Health ready:", ready_data)
        assert ready_data["status"] == "ready"
        assert ready_data["chroma_text_vectors"] == 82604, f"Expected 82604, got {ready_data['chroma_text_vectors']}"
        assert ready_data["chroma_image_vectors"] == 26445, f"Expected 26445, got {ready_data['chroma_image_vectors']}"

        # 2. Analytics endpoints
        ov = client.get("/api/v1/analytics/overview").json()
        print("Analytics overview:", ov)
        assert ov["totalDocuments"] == 380
        assert ov["totalChunks"] == 82604
        assert ov["chromaTextVectors"] == 82604

        dist = client.get("/api/v1/analytics/distribution").json()
        assert len(dist["items"]) == 9

        hist = client.get("/api/v1/analytics/chunk-size-histogram").json()
        assert sum(b["count"] for b in hist["items"]) == 82604

        # 3. Documents & Preview
        docs = client.get("/api/v1/documents?limit=5").json()
        assert docs["total"] == 380 and len(docs["items"]) == 5
        first_doc_id = docs["items"][0]["id"]
        prev = client.get(f"/api/v1/documents/{first_doc_id}/preview").json()
        assert prev["document"]["id"] == first_doc_id and len(prev["markdown"]) > 0

        # 4. Chunking Studio Preview & Chunks Search
        doc_chunks = client.get(f"/api/v1/documents/{first_doc_id}/chunks").json()
        assert doc_chunks["total"] > 0 and len(doc_chunks["items"]) > 0
        cp = client.post(
            "/api/v1/chunking/preview",
            json={"documentId": first_doc_id, "strategy": "FIXED_WINDOW", "maxTokens": 300, "overlapTokens": 30},
        ).json()
        assert cp["totalChunks"] > 0

        # 5. Portal Chat (Conversational routing vs RAG retrieval) & Retrieval Playground
        for casual_q in ["hello", "bạn khỏe không", "bạn là ai", "cảm ơn"]:
            c_res = client.post(
                "/api/v1/chat/completions",
                json={"message": casual_q, "knowledgeScope": "ALL"},
            )
            assert c_res.status_code == 200, c_res.text
            assert c_res.json()["citations"] == [], f"Unexpected RAG citations for casual query '{casual_q}'"
            assert c_res.json()["retrievalMeta"]["mode"] == "conversational_greeting"

        chat_res = client.post(
            "/api/v1/chat/completions",
            json={"message": "Thuật toán Contrastive Divergence (CD) hoạt động như thế nào?", "knowledgeScope": "ALL"},
        )
        assert chat_res.status_code == 200, chat_res.text
        cj = chat_res.json()
        print("Portal chat citations:", [(c["chunkId"], c["similarityScore"]) for c in cj["citations"][:3]])
        assert len(cj["citations"]) >= 1
        assert len(cj["answer"]) > 50

        ret_res = client.post(
            "/api/v1/retrieval/search",
            json={"query": "Information or Entropy in decision trees", "topK": 5},
        )
        assert ret_res.status_code == 200, ret_res.text
        rj = ret_res.json()
        assert len(rj["results"]) == 5
        assert rj["results"][0]["inChroma"] is True

        # 6. Topics & Quiz
        topics = client.get("/api/v1/topics").json()
        assert len(topics["items"]) >= 4 and topics["totalChunks"] == 82604

        quiz = client.get("/api/v1/quiz/questions").json()
        assert len(quiz["items"]) >= 5

        # 7. MVP Auth + Conversations + Chat + Multimodal (docs/api_contract.md)
        reg = client.post(
            "/api/v1/auth/register",
            json={"user_name": "testuser01", "full_name": "Test User", "password": "Password123"},
        )
        assert reg.status_code == 201, reg.text
        log = client.post(
            "/api/v1/auth/login",
            json={"user_name": "testuser01", "password": "Password123"},
        )
        assert log.status_code == 200, log.text
        assert client.get("/api/v1/auth/me").json()["user_name"] == "testuser01"

        conv_chat = client.post("/api/v1/chat", json={"conversation_id": None, "message": "Horn clause là gì?"})
        assert conv_chat.status_code == 200, conv_chat.text
        conv_id = conv_chat.json()["conversation_id"]
        assert len(conv_chat.json()["sources"]) > 0

        msgs = client.get(f"/api/v1/conversations/{conv_id}/messages").json()
        assert len(msgs["items"]) == 2

        del_conv = client.delete(f"/api/v1/conversations/{conv_id}")
        assert del_conv.status_code == 204

        # 8. Export endpoints
        st_exp = client.get("/api/v1/export/stats-json")
        assert st_exp.status_code == 200

    if TEST_DB.exists():
        TEST_DB.unlink()
    print("\nALL BACKEND + CHROMADB + API CONTRACT TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
