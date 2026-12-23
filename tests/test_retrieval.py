import unittest

from app import database
from app.retrieval import rank_records, stem, terms

RECORDS = [
    {"title": None, "artifact_type": None, "created_at": "", **record} for record in database.load_shared_context_json()
]


def found(question, records=RECORDS):
    return [record["id"] for record in rank_records(question, records, limit=6)]


class RetrievalTests(unittest.TestCase):
    def test_questions_find_the_records_that_answer_them(self):
        # question: (records that must be found, records that may come first)
        expected = {
            "What has the team completed on authentication?": ({"C001", "C002", "C016"}, {"C001", "C016"}),
            "Is anyone already working on the dashboard?": ({"C009", "C011", "C012"}, {"C009", "C011", "C012"}),
            "What database are we using?": ({"C006", "C007", "C008"}, {"C008"}),
            "How do I sign in?": ({"C001", "C002", "C016"}, {"C001", "C002", "C016"}),
            "Who is calculating balances?": ({"C005", "C013", "C014"}, {"C005", "C013", "C014"}),
            "How do I delete an expense?": ({"C003", "C004"}, {"C003", "C004"}),
            "Is there any documentation for the expenses API?": ({"C004"}, {"C004"}),
            "Did we choose MongoDB?": ({"C007", "C008"}, {"C007", "C008"}),
            "What is blocked?": ({"C005"}, {"C005"}),
        }
        for question, (required, first) in expected.items():
            with self.subTest(question=question):
                results = found(question)
                self.assertLessEqual(required, set(results))
                self.assertIn(results[0], first)

    def test_unrelated_questions_find_nothing(self):
        for question in (
            "Help me write a haiku about the sea",
            "What is the weather in Paris?",
            "Can you summarize this article for me?",
            "How should I price a consulting engagement?",
            "I need to draft an email to a client",
            "Give me three ideas for a team lunch",
            "What do you think we should do?",
            "",
        ):
            with self.subTest(question=question):
                self.assertEqual(found(question), [])

    def test_title_match_ranks_above_content_match(self):
        records = [
            {**RECORDS[0], "id": "content", "title": "Notes", "content": "Pricing came up in passing."},
            {**RECORDS[0], "id": "title", "title": "Pricing", "content": "Interview notes."},
        ]

        self.assertEqual(found("pricing", records), ["title", "content"])

    def test_one_shared_word_in_a_long_question_is_not_enough(self):
        self.assertEqual(found("Compare climate response policy across coastal European cities since 2010"), [])

    def test_word_endings_do_not_matter(self):
        for words in (("calculating", "calculation", "calculated"), ("expense", "expenses"), ("plan", "planned", "planning")):
            with self.subTest(words=words):
                self.assertEqual(len({stem(word) for word in words}), 1)

    def test_sign_in_phrases_mean_login(self):
        for phrase in ("sign in", "Log-in", "logging in", "signin"):
            with self.subTest(phrase=phrase):
                self.assertTrue(terms(phrase) & {"login", "signin"})


if __name__ == "__main__":
    unittest.main()
