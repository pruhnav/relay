import sqlite3
import unittest

from app import database
from support import RelayTestCase


class DatabaseConnectionTests(RelayTestCase):
    def test_connection_commits_and_closes_when_its_block_ends(self):
        with database.connect() as db:
            db.execute("UPDATE users SET name = 'Renamed' WHERE id = 'john'")

        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")
        self.assertEqual(self.rows("SELECT name FROM users WHERE id = 'john'"), [{"name": "Renamed"}])

    def test_connection_rolls_back_and_closes_when_its_block_fails(self):
        with self.assertRaises(RuntimeError):
            with database.connect() as db:
                db.execute("UPDATE users SET name = 'Renamed' WHERE id = 'john'")
                raise RuntimeError("stop")

        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute("SELECT 1")
        self.assertEqual(self.rows("SELECT name FROM users WHERE id = 'john'"), [{"name": "John"}])


if __name__ == "__main__":
    unittest.main()
