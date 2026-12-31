import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from web import server
from web.llama_client import InferenceConfig
from web.store import LocalSqliteChatStore


def _parse_sse_events(body: str) -> list[dict]:
    events: list[dict] = []
    for chunk in body.split("\n\n"):
        line = chunk.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            continue
        events.append(json.loads(payload))
    return events


class FeedbackApiTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "chat.db"
        self.store = LocalSqliteChatStore(db_path=self.db_path)
        self.admin_token = "test-admin-secret"

        self.env_patch = patch.dict(
            os.environ,
            {
                "VIMIND_ADMIN_TOKEN": self.admin_token,
                "VIMIND_ALLOW_LOCAL_ADMIN": "0",
                "CLOUDFLARE_API_TOKEN": "",
                "CLOUDFLARE_ZONE_ID": "",
            },
        )
        self.store_patch = patch.object(server, "CHAT_STORE", self.store)
        self.cfg_patch = patch.object(
            server,
            "ACTIVE_CONFIG",
            InferenceConfig(mode="mock", model="vimind-176m"),
        )

        self.env_patch.start()
        self.store_patch.start()
        self.cfg_patch.start()
        self.client = TestClient(server.app)

    def tearDown(self):
        self.cfg_patch.stop()
        self.store_patch.stop()
        self.env_patch.stop()
        self.tmpdir.cleanup()

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.admin_token}"}

    def _send_chat_turn(self, session_id: str, prompt: str) -> tuple[str, str]:
        resp = self.client.post(
            "/api/chat/completions",
            json={
                "session_id": session_id,
                "model": "vimind-176m",
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        self.assertEqual(resp.status_code, 200)
        events = _parse_sse_events(resp.text)
        meta = next(ev for ev in events if ev.get("type") == "meta")
        assistant_text = "".join(ev.get("content", "") for ev in events if ev.get("type") == "delta")
        self.assertEqual(meta["session_id"], session_id)
        self.assertTrue(meta["message_id"])
        return meta["message_id"], assistant_text

    def test_sse_emits_and_persists_assistant_message_id(self):
        msg_id, assistant_text = self._send_chat_turn("sess-sse-1", "Hello ViMind")

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "select id, session_id, role, content, model, backend from chat_messages where id = ?",
                (msg_id,),
            ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], msg_id)
        self.assertEqual(row[1], "sess-sse-1")
        self.assertEqual(row[2], "assistant")
        self.assertEqual(row[3], assistant_text)
        self.assertEqual(row[4], "vimind-176m")
        self.assertEqual(row[5], "mock")

    def test_upsert_feedback_idempotent_and_ignores_spoofed_model_backend(self):
        msg_id, _ = self._send_chat_turn("sess-fb-1", "Solve 3x + 7 = 22")

        create_resp = self.client.put(
            "/api/feedback",
            json={
                "message_id": msg_id,
                "session_id": "sess-fb-1",
                "rating": 1,
                "model": "spoofed-model",
                "backend": "llama",
            },
        )
        self.assertEqual(create_resp.status_code, 200)
        first = create_resp.json()["feedback"]
        self.assertEqual(first["rating"], 1)
        self.assertIsNone(first["reason"])
        self.assertIsNone(first["comment"])
        self.assertEqual(first["model"], "vimind-176m")
        self.assertEqual(first["backend"], "mock")

        time.sleep(0.01)

        update_resp = self.client.put(
            "/api/feedback",
            json={
                "message_id": msg_id,
                "session_id": "sess-fb-1",
                "rating": -1,
                "reason": "incorrect",
                "comment": "  Wrong arithmetic step.  ",
                "model": "another-spoof",
                "backend": "error",
            },
        )
        self.assertEqual(update_resp.status_code, 200)
        updated = update_resp.json()["feedback"]
        self.assertEqual(updated["rating"], -1)
        self.assertEqual(updated["reason"], "incorrect")
        self.assertEqual(updated["comment"], "Wrong arithmetic step.")
        self.assertEqual(updated["model"], "vimind-176m")
        self.assertEqual(updated["backend"], "mock")
        self.assertEqual(updated["created_at"], first["created_at"])
        self.assertGreater(updated["updated_at"], first["updated_at"])

    def test_put_feedback_not_found_and_validation_errors(self):
        msg_id, _ = self._send_chat_turn("sess-val-1", "Write binary search")

        missing_resp = self.client.put(
            "/api/feedback",
            json={"message_id": "does-not-exist", "session_id": "sess-val-1", "rating": 1},
        )
        self.assertEqual(missing_resp.status_code, 404)

        wrong_session_resp = self.client.put(
            "/api/feedback",
            json={"message_id": msg_id, "session_id": "other-session", "rating": 1},
        )
        self.assertEqual(wrong_session_resp.status_code, 404)

        for bad_payload in (
            {"message_id": msg_id, "session_id": "sess-val-1", "rating": 0},
            {"message_id": msg_id, "session_id": "sess-val-1", "rating": 5},
            {"message_id": msg_id, "session_id": "sess-val-1", "rating": -1, "reason": "bad_reason"},
            {"message_id": "   ", "session_id": "sess-val-1", "rating": 1},
            {"message_id": msg_id, "session_id": "sess-val-1", "rating": -1, "comment": "x" * 1001},
        ):
            with self.subTest(payload=bad_payload):
                resp = self.client.put("/api/feedback", json=bad_payload)
                self.assertEqual(resp.status_code, 422)

    def test_delete_feedback(self):
        msg_id, _ = self._send_chat_turn("sess-del-1", "Explain recursion")
        self.assertEqual(
            self.client.put(
                "/api/feedback",
                json={"message_id": msg_id, "session_id": "sess-del-1", "rating": 1},
            ).status_code,
            200,
        )

        mismatch = self.client.delete(f"/api/feedback/{msg_id}", params={"session_id": "wrong-session"})
        self.assertEqual(mismatch.status_code, 404)

        deleted = self.client.delete(f"/api/feedback/{msg_id}", params={"session_id": "sess-del-1"})
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json(), {"ok": True, "deleted": True})

        repeat = self.client.delete(f"/api/feedback/{msg_id}", params={"session_id": "sess-del-1"})
        self.assertEqual(repeat.status_code, 404)

    def test_admin_feedback_auth_stats_filters_and_multiturn_pairing(self):
        # Unauthenticated / wrong token rejected
        self.assertEqual(self.client.get("/api/admin/feedback").status_code, 401)
        self.assertEqual(
            self.client.get("/api/admin/feedback", headers={"Authorization": "Bearer wrong"}).status_code,
            403,
        )

        msg1, _ = self._send_chat_turn("sess-multi", "First question about lists")
        time.sleep(0.01)
        msg2, _ = self._send_chat_turn("sess-multi", "Second question about dicts")
        time.sleep(0.01)
        msg3, _ = self._send_chat_turn("sess-other", "Third question about math")

        self.client.put(
            "/api/feedback",
            json={"message_id": msg1, "session_id": "sess-multi", "rating": 1},
        )
        self.client.put(
            "/api/feedback",
            json={
                "message_id": msg2,
                "session_id": "sess-multi",
                "rating": -1,
                "reason": "incomplete",
                "comment": "Missing example",
            },
        )
        self.client.put(
            "/api/feedback",
            json={
                "message_id": msg3,
                "session_id": "sess-other",
                "rating": -1,
                "reason": "incorrect",
            },
        )

        all_resp = self.client.get("/api/admin/feedback?days=7&rating=all", headers=self._auth_headers())
        self.assertEqual(all_resp.status_code, 200)
        fb = all_resp.json()["feedback"]
        self.assertEqual(fb["total"], 3)
        self.assertEqual(fb["positive"], 1)
        self.assertEqual(fb["negative"], 2)
        self.assertEqual(fb["positive_rate"], 33.3)
        self.assertEqual(fb["by_reason"], {"incomplete": 1, "incorrect": 1})
        by_id = {item["message_id"]: item for item in fb["recent_feedback"]}
        self.assertEqual(by_id[msg1]["user_preview"], "First question about lists")
        self.assertEqual(by_id[msg2]["user_preview"], "Second question about dicts")
        self.assertEqual(by_id[msg3]["user_preview"], "Third question about math")

        pos_resp = self.client.get("/api/admin/feedback?days=7&rating=positive", headers=self._auth_headers())
        self.assertEqual(pos_resp.status_code, 200)
        pos_fb = pos_resp.json()["feedback"]
        self.assertEqual(pos_fb["total"], 3)
        self.assertEqual(pos_fb["by_reason"], {"incomplete": 1, "incorrect": 1})
        self.assertEqual([item["message_id"] for item in pos_fb["recent_feedback"]], [msg1])

        neg_resp = self.client.get("/api/admin/feedback?days=7&rating=negative", headers=self._auth_headers())
        self.assertEqual(neg_resp.status_code, 200)
        neg_ids = {item["message_id"] for item in neg_resp.json()["feedback"]["recent_feedback"]}
        self.assertEqual(neg_ids, {msg2, msg3})

    def test_admin_feedback_export_jsonl_and_traffic_rating(self):
        self.assertEqual(self.client.get("/api/admin/feedback/export").status_code, 401)
        self.assertEqual(
            self.client.get("/api/admin/feedback/export", headers={"Authorization": "Bearer wrong"}).status_code,
            403,
        )

        msg_rated, reply_rated = self._send_chat_turn("sess-exp-1", "What is a generator in Python?")
        msg_unrated, _ = self._send_chat_turn("sess-exp-2", "What is a decorator?")

        self.client.put(
            "/api/feedback",
            json={
                "message_id": msg_rated,
                "session_id": "sess-exp-1",
                "rating": -1,
                "reason": "formatting",
                "comment": "Code block missing",
            },
        )

        export_resp = self.client.get("/api/admin/feedback/export?days=30", headers=self._auth_headers())
        self.assertEqual(export_resp.status_code, 200)
        self.assertIn("application/x-ndjson", export_resp.headers["content-type"])
        self.assertIn("vimind-rlhf-feedback.jsonl", export_resp.headers["content-disposition"])

        lines = [line for line in export_resp.text.splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["message_id"], msg_rated)
        self.assertEqual(record["session_id"], "sess-exp-1")
        self.assertEqual(record["prompt"], "What is a generator in Python?")
        self.assertEqual(record["response"], reply_rated)
        self.assertEqual(record["rating"], -1)
        self.assertEqual(record["reason"], "formatting")
        self.assertEqual(record["comment"], "Code block missing")
        self.assertEqual(record["model"], "vimind-176m")
        self.assertEqual(record["backend"], "mock")

        traffic_resp = self.client.get("/api/admin/traffic?days=7", headers=self._auth_headers())
        self.assertEqual(traffic_resp.status_code, 200)
        payload = traffic_resp.json()
        self.assertTrue(payload["ok"])
        self.assertIn("cloudflare", payload)
        storage = payload["storage"]
        for key in (
            "backend",
            "configured",
            "total_sessions",
            "total_messages",
            "turns_last_24h",
            "by_backend",
            "daily",
            "recent_turns",
        ):
            self.assertIn(key, storage)
        turns_by_id = {turn["id"]: turn for turn in storage["recent_turns"]}
        self.assertEqual(turns_by_id[msg_rated]["rating"], -1)
        self.assertIsNone(turns_by_id[msg_unrated]["rating"])


if __name__ == "__main__":
    unittest.main()
