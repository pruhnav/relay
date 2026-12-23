"""Shared setup for tests that exercise the API against a temporary database."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import database
from app.main import app


class RelayTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path_patch = patch.object(database, "DATABASE_PATH", Path(temporary.name) / "relay.db")
        path_patch.start()
        self.addCleanup(path_patch.stop)
        database.initialize(demo_accounts=True)

    def new_client(self) -> TestClient:
        client = TestClient(app)
        self.addCleanup(client.close)
        return client

    def signed_in(self, user_id: str) -> TestClient:
        client = self.new_client()
        email, password = next((user[2], user[3]) for user in database.DEMO_USERS if user[0] == user_id)
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        self.assertEqual(response.status_code, 200)
        return client

    def rows(self, sql, *parameters):
        with database.connect() as db:
            return [dict(row) for row in db.execute(sql, parameters)]
