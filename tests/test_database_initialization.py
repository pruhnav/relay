import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import database


class DatabaseInitializationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path_patch = patch.object(database, "DATABASE_PATH", Path(temporary.name) / "relay.db")
        path_patch.start()
        self.addCleanup(path_patch.stop)
        original_connect = database.connect

        def tracked_connect():
            connection = original_connect()
            # SQLite's transaction context does not close the connection.
            self.addCleanup(connection.close)
            return connection

        connect_patch = patch.object(database, "connect", tracked_connect)
        connect_patch.start()
        self.addCleanup(connect_patch.stop)

    def test_fresh_database_seeds_demo_accounts(self):
        database.initialize(demo_accounts=True)

        with database.connect() as db:
            for user_id, name, email, password, role in database.DEMO_USERS:
                with self.subTest(user_id=user_id):
                    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                    self.assertEqual(user["email"], email)
                    self.assertEqual(user["role"], role)
                    self.assertTrue(database.verify_password(password, user["password_hash"]))

    def test_reinitialization_preserves_changed_passwords_and_roles(self):
        database.initialize(demo_accounts=True)
        changed_password = "operator-changed-password-for-test"
        changed_hash = database.hash_password(changed_password)
        with database.connect() as db:
            db.execute("UPDATE users SET password_hash = ?, role = 'member' WHERE id = 'john'", (changed_hash,))
            db.execute("UPDATE users SET role = 'admin' WHERE id = 'mary'")

        for restart in range(2):
            database.initialize(demo_accounts=True)
            with self.subTest(restart=restart), database.connect() as db:
                john = db.execute("SELECT * FROM users WHERE id = 'john'").fetchone()
                mary = db.execute("SELECT * FROM users WHERE id = 'mary'").fetchone()
                self.assertEqual(john["password_hash"], changed_hash)
                self.assertTrue(database.verify_password(changed_password, john["password_hash"]))
                self.assertFalse(database.verify_password(database.DEMO_USERS[0][3], john["password_hash"]))
                self.assertEqual(john["role"], "member")
                self.assertEqual(mary["role"], "admin")

    def test_reinitialization_does_not_restore_disabled_password(self):
        database.initialize(demo_accounts=True)
        with database.connect() as db:
            db.execute("UPDATE users SET password_hash = NULL WHERE id = 'john'")

        database.initialize(demo_accounts=True)

        with database.connect() as db:
            john = db.execute("SELECT * FROM users WHERE id = 'john'").fetchone()
        self.assertIsNone(john["password_hash"])
        self.assertFalse(database.verify_password(database.DEMO_USERS[0][3], john["password_hash"]))

    def test_reinitialization_preserves_changed_name_and_email(self):
        database.initialize(demo_accounts=True)
        with database.connect() as db:
            db.execute("UPDATE users SET name = 'Johnny', email = 'johnny@example.com' WHERE id = 'john'")

        database.initialize(demo_accounts=True)

        with database.connect() as db:
            john = db.execute("SELECT * FROM users WHERE id = 'john'").fetchone()
        self.assertEqual((john["name"], john["email"]), ("Johnny", "johnny@example.com"))

    def test_reinitialization_keeps_accounts_that_are_not_demo_users(self):
        database.initialize(demo_accounts=True)
        with database.connect() as db:
            db.execute(
                "INSERT INTO users (id, team_id, name, email, role) VALUES ('alice', ?, 'Alice', 'alice@example.com', 'member')",
                (database.DEMO_TEAM_ID,),
            )
            # Owning a conversation used to make startup fail on a foreign key error.
            db.execute(
                """INSERT INTO conversations (id, team_id, user_id, title, created_at)
                   VALUES ('alice-chat', ?, 'alice', 'Research', '2026-01-01T00:00:00Z')""",
                (database.DEMO_TEAM_ID,),
            )

        database.initialize(demo_accounts=True)

        with database.connect() as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM users WHERE id = 'alice'").fetchone())
            self.assertIsNotNone(db.execute("SELECT 1 FROM conversations WHERE id = 'alice-chat'").fetchone())

    def test_upgrading_a_database_without_logins_gives_demo_users_credentials(self):
        legacy = sqlite3.connect(database.DATABASE_PATH)
        legacy.executescript(
            """
            CREATE TABLE teams (id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE users (id TEXT PRIMARY KEY, team_id TEXT NOT NULL REFERENCES teams(id),
                                name TEXT NOT NULL, email TEXT NOT NULL UNIQUE);
            INSERT INTO teams VALUES ('team-northstar', 'Northstar Consulting');
            INSERT INTO users VALUES ('john', 'team-northstar', 'John', 'john@northstar.consulting');
            """
        )
        legacy.close()

        database.initialize(demo_accounts=True)

        with database.connect() as db:
            john = db.execute("SELECT * FROM users WHERE id = 'john'").fetchone()
        self.assertEqual(john["role"], "admin")
        self.assertTrue(database.verify_password(database.DEMO_USERS[0][3], john["password_hash"]))


if __name__ == "__main__":
    unittest.main()
