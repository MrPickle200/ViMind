import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

from web import server


class StartInferenceTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, VIMIND_ADMIN_TOKEN="admin", VIMIND_MANAGER_TOKEN="manager"))
        self.enterContext(patch("web.server.asyncio.sleep", new_callable=AsyncMock))
        self.calls = []
        self.replies = []
        client = httpx.AsyncClient

        def connect(**kwargs):
            return client(transport=httpx.MockTransport(self.handle), **kwargs)

        self.enterContext(patch("web.server.httpx.AsyncClient", connect))

    def handle(self, request):
        self.assertEqual(request.url.host, "vimind-inference-manager.onrender.com")
        self.assertEqual(request.headers["Authorization"], "Bearer manager")
        self.calls.append((request.method, request.url.raw_path))
        code, status = self.replies.pop(0)
        return httpx.Response(code, json={"status": status, "internal": "private"})

    async def test_no_admin(self):
        with self.assertRaises(HTTPException) as exc:
            await server.start_admin_inference(None)
        self.assertEqual(exc.exception.status_code, 401)
        self.assertFalse(self.calls)

    async def test_cold_start(self):
        self.replies = [(502, None), (200, "idle"), (202, "starting")]
        response = await server.start_admin_inference("Bearer admin")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.body, b'{"status":"starting"}')
        self.assertEqual(self.calls, [("POST", b"/start?rotate=true"), ("GET", b"/status"),
                                     ("POST", b"/start?rotate=true")])

    async def test_no_restart_when_active(self):
        for code in (409, 502):
            self.calls.clear()
            self.replies = [(code, None), (200, "ready")]
            response = await server.start_admin_inference("Bearer admin")
            self.assertEqual(response.body, b'{"status":"ready"}')
            self.assertEqual(len(self.calls), 2)
