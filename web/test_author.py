import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from web import server


class AuthorTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(server, "AUTHOR_PATH", Path(directory) / "profile.json"))
        self.enterContext(patch.dict(os.environ, VIMIND_ADMIN_TOKEN="test-admin"))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server.app), base_url="http://test"
        ))
        self.profile = (await self.client.get("/api/author")).json()
        self.headers = {"Authorization": "Bearer test-admin"}

    async def test_edit_public_profile(self):
        changes = dict(self.profile, title="Ta\u0301c giả", projects=[],
                       achievements=[{"title": "ViMind", "description": "Đã công bố"}])
        saved = await self.client.put("/api/admin/author", json=changes, headers=self.headers)
        self.assertEqual(saved.status_code, 200)
        public = await self.client.get("/api/author")
        self.assertEqual(public.json(), dict(changes, title="Tác giả"))

    async def test_rejected_edits_leave_profile_unchanged(self):
        url = "/api/admin/author"
        unauthorized = await self.client.put(url, json=dict(self.profile, name="Other"))
        self.assertEqual(unauthorized.status_code, 401)
        for changes in [{"cv": "javascript:alert(1)"}, {"title": "   "},
                        {"projects": [{"title": "A", "url": "data:text/html,x"}]}]:
            result = await self.client.put(url, json=self.profile | changes, headers=self.headers)
            self.assertEqual(result.status_code, 422)
        self.assertEqual((await self.client.get("/api/author")).json(), self.profile)
