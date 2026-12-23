import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app import main
from support import RelayTestCase

JOHN = ("john@northstar.consulting", "Northstar-John-2026!")
MARY = ("mary@northstar.consulting", "Northstar-Mary-2026!")


class LoginLimitTests(RelayTestCase):
    def setUp(self):
        super().setUp()
        self.time = 1_000_000.0
        clock = patch.object(main.time, "time", lambda: self.time)
        clock.start()
        self.addCleanup(clock.stop)
        # Password hashing is deliberately slow; these tests are about counting.
        hashing = patch.object(main, "verify_password", lambda password, _: password in {JOHN[1], MARY[1]})
        hashing.start()
        self.addCleanup(hashing.stop)
        self.client = self.new_client()

    def login(self, email, password="wrong"):
        return self.client.post("/api/auth/login", json={"email": email, "password": password})

    def test_repeated_failures_pause_sign_in_with_a_clear_message(self):
        statuses = [self.login(JOHN[0]).status_code for _ in range(main.MAX_ACCOUNT_LOGIN_ATTEMPTS)]
        self.assertEqual(set(statuses), {401})

        blocked = self.login(*JOHN)

        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.json()["detail"], "Too many sign-in attempts. Try again in 5 minutes.")
        self.assertEqual(blocked.headers["Retry-After"], str(main.LOGIN_COOLDOWN_SECONDS))

    def test_sign_in_works_again_after_the_cooldown(self):
        for _ in range(main.MAX_ACCOUNT_LOGIN_ATTEMPTS):
            self.login(JOHN[0])
        self.time += main.LOGIN_COOLDOWN_SECONDS - 1
        # Trying again while paused must not extend the pause.
        self.assertEqual(self.login(*JOHN).json()["detail"], "Too many sign-in attempts. Try again in 1 minute.")

        self.time += 1

        self.assertEqual(self.login(*JOHN).status_code, 200)

    def test_one_paused_account_does_not_block_another(self):
        for _ in range(main.MAX_ACCOUNT_LOGIN_ATTEMPTS):
            self.login(JOHN[0])

        self.assertEqual(self.login(*JOHN).status_code, 429)
        self.assertEqual(self.login(*MARY).status_code, 200)

    def test_email_case_and_spacing_share_one_count(self):
        for index in range(main.MAX_ACCOUNT_LOGIN_ATTEMPTS):
            self.login(JOHN[0].upper() if index % 2 else f" {JOHN[0]} ")

        self.assertEqual(self.login(*JOHN).status_code, 429)

    def test_unknown_accounts_are_paused_in_the_same_way(self):
        for _ in range(main.MAX_ACCOUNT_LOGIN_ATTEMPTS):
            self.assertEqual(self.login("nobody@example.com").status_code, 401)

        self.assertEqual(self.login("nobody@example.com").status_code, 429)

    def test_successful_sign_in_clears_earlier_failures(self):
        for _ in range(3):
            for _ in range(main.MAX_ACCOUNT_LOGIN_ATTEMPTS - 1):
                self.login(JOHN[0])
            self.assertEqual(self.login(*JOHN).status_code, 200)

    def test_guessing_across_accounts_pauses_the_address(self):
        for index in range(main.MAX_ADDRESS_LOGIN_ATTEMPTS):
            # Signing in to a valid account along the way must not reset the count.
            if index % 10 == 0:
                self.assertEqual(self.login(*MARY).status_code, 200)
            self.assertEqual(self.login(f"user{index}@example.com").status_code, 401)

        self.assertEqual(self.login(*JOHN).status_code, 429)

    def test_successful_sign_ins_do_not_count_towards_the_address_limit(self):
        for _ in range(main.MAX_ADDRESS_LOGIN_ATTEMPTS + 5):
            self.assertEqual(self.login(*JOHN).status_code, 200)

    def test_parallel_guesses_cannot_exceed_the_limit(self):
        with ThreadPoolExecutor(8) as pool:
            statuses = list(pool.map(lambda _: self.login(JOHN[0]).status_code, range(20)))

        self.assertEqual(statuses.count(401), main.MAX_ACCOUNT_LOGIN_ATTEMPTS)
        self.assertEqual(statuses.count(429), 20 - main.MAX_ACCOUNT_LOGIN_ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
