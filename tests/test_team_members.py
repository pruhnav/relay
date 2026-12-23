import unittest

from app import database
from support import RelayTestCase


class TeamMemberTests(RelayTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.signed_in("john")

    def add(self, email="alice@example.com", **values):
        return self.admin.post("/api/admin/users", json={"name": "Alice", "email": email, **values})

    def sign_in(self, email, password):
        client = self.new_client()
        return client, client.post("/api/auth/login", json={"email": email, "password": password}).status_code

    def test_added_member_can_sign_in_and_survives_a_restart(self):
        response = self.add("Alice@Example.com")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["user"]["email"], "alice@example.com")
        self.assertNotIn("password_hash", response.text)
        password = response.json()["temporary_password"]

        database.initialize(demo_accounts=True)

        client, status = self.sign_in("alice@example.com", password)
        self.assertEqual(status, 200)
        self.assertFalse(client.get("/api/auth/me").json()["capabilities"]["admin_configuration"])

    def test_invalid_members_are_refused_with_a_readable_message(self):
        for values, status in (
            ({"email": "MARY@northstar.consulting"}, 409), ({"email": "not-an-email"}, 400), ({"name": "  "}, 400),
        ):
            with self.subTest(values=values):
                response = self.add(**values)
                self.assertEqual(response.status_code, status)
                self.assertIsInstance(response.json()["detail"], str)

    def test_only_administrators_can_manage_members(self):
        for client, status in ((self.signed_in("mary"), 403), (self.new_client(), 401)):
            for method, path, body in (
                ("GET", "/api/admin/users", None),
                ("POST", "/api/admin/users", {"name": "Eve", "email": "eve@example.com", "role": "admin"}),
                ("PATCH", "/api/admin/users/mary", {"role": "admin"}),
                ("POST", "/api/admin/users/john/reset-password", None),
            ):
                with self.subTest(status=status, method=method, path=path):
                    self.assertEqual(client.request(method, path, json=body).status_code, status)

    def test_role_change_applies_to_existing_sessions(self):
        mary = self.signed_in("mary")
        self.admin.patch("/api/admin/users/mary", json={"role": "admin"})
        self.assertEqual(mary.get("/api/admin/users").status_code, 200)

        self.admin.patch("/api/admin/users/mary", json={"role": "member"})
        self.assertEqual(mary.get("/api/admin/users").status_code, 403)

    def test_deactivated_member_is_signed_out_but_their_work_stays(self):
        mary = self.signed_in("mary")
        self.assertFalse(self.admin.patch("/api/admin/users/mary", json={"active": False}).json()["user"]["active"])

        self.assertEqual(mary.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.sign_in("mary@northstar.consulting", "Northstar-Mary-2026!")[1], 401)
        self.assertNotIn("mary", [user["id"] for user in self.admin.get("/api/bootstrap").json()["users"]])
        self.assertIn("Mary", [record["source_user_name"] for record in self.admin.get("/api/context").json()["records"]])

        self.admin.patch("/api/admin/users/mary", json={"active": True})
        self.assertEqual(self.sign_in("mary@northstar.consulting", "Northstar-Mary-2026!")[1], 200)
        self.assertEqual(mary.get("/api/auth/me").status_code, 401)

    def test_administrators_cannot_remove_their_own_access(self):
        for change in ({"active": False}, {"role": "member"}):
            with self.subTest(change=change):
                self.assertEqual(self.admin.patch("/api/admin/users/john", json=change).status_code, 409)
        self.assertEqual(self.admin.get("/api/admin/users").status_code, 200)

    def test_reset_password_replaces_the_old_one_and_signs_the_member_out(self):
        mary = self.signed_in("mary")

        password = self.admin.post("/api/admin/users/mary/reset-password").json()["temporary_password"]

        self.assertEqual(mary.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.sign_in("mary@northstar.consulting", "Northstar-Mary-2026!")[1], 401)
        self.assertEqual(self.sign_in("mary@northstar.consulting", password)[1], 200)

    def test_members_of_another_team_are_not_visible(self):
        with database.connect() as db:
            db.execute("INSERT INTO teams (id, name) VALUES ('other-team', 'Other')")
            db.execute("INSERT INTO users (id, team_id, name, email) VALUES ('other', 'other-team', 'Other', 'other@example.com')")

        self.assertNotIn("other", [user["id"] for user in self.admin.get("/api/admin/users").json()["users"]])
        self.assertEqual(self.admin.patch("/api/admin/users/other", json={"active": False}).status_code, 404)
        self.assertEqual(self.admin.post("/api/admin/users/other/reset-password").status_code, 404)

    def test_changing_a_password_signs_out_other_devices_only(self):
        phone, laptop = self.signed_in("mary"), self.signed_in("mary")

        response = laptop.post("/api/auth/password", json={"current_password": "Northstar-Mary-2026!", "new_password": "a much better password"})

        self.assertEqual(response.status_code, 204)
        self.assertEqual(laptop.get("/api/auth/me").status_code, 200)
        self.assertEqual(phone.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.sign_in("mary@northstar.consulting", "a much better password")[1], 200)

    def test_password_change_needs_the_current_password_and_enough_length(self):
        mary = self.signed_in("mary")
        for current, new in (("wrong", "a much better password"), ("Northstar-Mary-2026!", "short")):
            with self.subTest(new=new):
                response = mary.post("/api/auth/password", json={"current_password": current, "new_password": new})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.sign_in("mary@northstar.consulting", "Northstar-Mary-2026!")[1], 200)


if __name__ == "__main__":
    unittest.main()
