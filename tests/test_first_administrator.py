import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import database
from app.main import app

SETTINGS = ("RELAY_DEMO_ACCOUNTS", "RELAY_TEAM_NAME", "RELAY_ADMIN_NAME", "RELAY_ADMIN_EMAIL", "RELAY_ADMIN_PASSWORD")


class FirstAdministratorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        for change in (
            patch.object(database, "DATABASE_PATH", Path(temporary.name) / "relay.db"),
            patch.dict(os.environ),
        ):
            change.start()
            self.addCleanup(change.stop)
        for name in SETTINGS:
            os.environ.pop(name, None)

    def start(self, **settings):
        """Start the app as the server would and return what it logged."""
        with patch.dict(os.environ, settings), patch.object(database.logger, "warning") as warning:
            with TestClient(app):
                pass
        return "\n".join(call.args[0] % call.args[1:] for call in warning.call_args_list)

    def users(self):
        with database.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM users ORDER BY id")]

    def sign_in(self, email, password):
        client = TestClient(app)
        self.addCleanup(client.close)
        return client.post("/api/auth/login", json={"email": email, "password": password})

    def test_new_installation_has_no_demo_accounts_or_data(self):
        self.start()

        self.assertEqual([(user["email"], user["role"]) for user in self.users()], [("admin@relay.local", "admin")])
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM shared_context_records").fetchone()[0], 0)
            self.assertNotIn("Northstar", db.execute("SELECT system_prompt FROM agent_configurations").fetchone()[0])
        for _, _, email, password, _ in database.DEMO_USERS:
            self.assertEqual(self.sign_in(email, password).status_code, 401)

    def test_demo_accounts_are_created_when_turned_on(self):
        log = self.start(RELAY_DEMO_ACCOUNTS="true")

        self.assertEqual([user["id"] for user in self.users()], ["bob", "john", "mary"])
        self.assertEqual(log, "")

    def test_generated_password_is_shown_once_and_works(self):
        log = self.start()
        password = log.split("Password: ")[1].strip()

        self.assertGreaterEqual(len(password), 20)
        self.assertEqual(self.sign_in("admin@relay.local", password).status_code, 200)
        self.assertEqual(self.start(), "")
        self.assertEqual(self.sign_in("admin@relay.local", password).status_code, 200)

    def test_chosen_credentials_are_used_and_never_logged(self):
        chosen = {
            "RELAY_ADMIN_EMAIL": "Ada@Example.com", "RELAY_ADMIN_NAME": "Ada", "RELAY_TEAM_NAME": "Acme Research",
            "RELAY_ADMIN_PASSWORD": "correct horse battery",
        }
        log = self.start(**chosen)

        response = self.sign_in("ada@example.com", "correct horse battery")
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["user"]["name"], response.json()["team"]["name"]), ("Ada", "Acme Research"))
        self.assertNotIn("correct horse battery", log)

    def test_later_setting_changes_do_not_reset_the_administrator(self):
        self.start(RELAY_ADMIN_PASSWORD="correct horse battery")
        self.start(RELAY_ADMIN_PASSWORD="a different password", RELAY_ADMIN_EMAIL="other@example.com")

        self.assertEqual(len(self.users()), 1)
        self.assertEqual(self.sign_in("admin@relay.local", "correct horse battery").status_code, 200)

    def test_short_password_stops_startup(self):
        with self.assertRaisesRegex(RuntimeError, "at least 12 characters"):
            self.start(RELAY_ADMIN_PASSWORD="short")

    def test_existing_demo_installation_keeps_its_accounts_with_a_warning(self):
        self.start(RELAY_DEMO_ACCOUNTS="true")

        log = self.start()

        self.assertEqual([user["id"] for user in self.users()], ["bob", "john", "mary"])
        self.assertIn("john@northstar.consulting", log)
        self.assertIn("public passwords", log)

    def test_changed_demo_password_is_not_reported_as_public(self):
        self.start(RELAY_DEMO_ACCOUNTS="true")
        with database.connect() as db:
            db.execute("UPDATE users SET password_hash = ?", (database.hash_password("a private password"),))

        self.assertEqual(self.start(), "")


if __name__ == "__main__":
    unittest.main()
