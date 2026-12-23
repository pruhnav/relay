"""Live chat, tool calls and approvals, with the AI provider simulated."""

import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from app import database, main
from support import RelayTestCase


def reply(text=None, *output, response_id="response-1"):
    return SimpleNamespace(id=response_id, output=list(output), output_text=text)


class FakeOpenAI:
    """Returns scripted responses in order and records each request."""

    def __init__(self, *responses):
        self.scripted = list(responses)
        self.requests = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(request)
        response = self.scripted.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class LiveAgentTests(RelayTestCase):
    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"})
        environment.start()
        self.addCleanup(environment.stop)
        self.client = self.signed_in("mary")
        created = self.client.post("/api/conversations", json={}).json()
        self.conversation_id = created["conversation"]["id"]

    def script(self, *responses) -> FakeOpenAI:
        provider = FakeOpenAI(*responses)
        provider_patch = patch.object(main, "OpenAI", lambda **_: provider)
        provider_patch.start()
        self.addCleanup(provider_patch.stop)
        return provider

    def serve_tool(self, handler):
        real_client = httpx.Client
        for target in (
            patch.object(main, "validate_public_https_url", lambda url: url),
            patch.object(main.httpx, "Client", lambda **options: real_client(transport=httpx.MockTransport(handler), **options)),
        ):
            target.start()
            self.addCleanup(target.stop)

    def send(self, content):
        return self.client.post(f"/api/conversations/{self.conversation_id}/messages", json={"content": content})

    def test_reply_is_grounded_in_team_memory_and_saved(self):
        provider = self.script(reply("John finished Google sign-in."))

        response = self.send("What is done for authentication?")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["assistant_message"]["content"], "John finished Google sign-in.")
        self.assertIn("I finished setting up Google OAuth authentication", provider.requests[0]["input"])
        saved = self.rows("SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY created_at", self.conversation_id)
        self.assertEqual([message["role"] for message in saved], ["user", "assistant"])

    def test_tool_call_runs_and_its_result_reaches_the_model(self):
        call = SimpleNamespace(type="function_call", name="search_github_repositories", call_id="call-1", arguments='{"q": "fastapi"}')
        provider = self.script(reply(None, call), reply("FastAPI is the top result."))
        requests = []

        def tool(request):
            requests.append(request)
            return httpx.Response(200, json={"items": [{"full_name": "fastapi/fastapi"}]})

        self.serve_tool(tool)
        response = self.send("Search GitHub for fastapi")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["assistant_message"]["content"], "FastAPI is the top result.")
        self.assertEqual(requests[0].url.params["q"], "fastapi")
        output = provider.requests[1]["input"][0]
        self.assertEqual(output["call_id"], "call-1")
        self.assertIn("fastapi/fastapi", output["output"])
        self.assertEqual([item["state"] for item in response.json()["turn"]["executions"]], ["succeeded"])

    def test_failed_tool_call_is_reported_to_the_model_as_an_error(self):
        call = SimpleNamespace(type="function_call", name="search_github_repositories", call_id="call-1", arguments='{"q": "fastapi"}')
        provider = self.script(reply(None, call), reply("The search failed."))
        self.serve_tool(lambda request: httpx.Response(503))

        response = self.send("Search GitHub for fastapi")

        self.assertEqual([item["state"] for item in response.json()["turn"]["executions"]], ["failed"])
        self.assertIn("HTTP 503", json.loads(provider.requests[1]["input"][0]["output"])["error"])

    def test_tool_the_team_has_not_enabled_is_rejected(self):
        call = SimpleNamespace(type="function_call", name="delete_everything", call_id="call-1", arguments="{}")
        self.script(reply(None, call), reply("I cannot do that."))

        response = self.send("Delete everything")

        self.assertEqual([item["state"] for item in response.json()["turn"]["executions"]], ["rejected"])

    def test_provider_failure_returns_an_error_and_keeps_the_question(self):
        self.script(RuntimeError("secret provider detail"))

        response = self.send("Hello")

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("secret provider detail", response.text)
        self.assertEqual([row["role"] for row in self.rows("SELECT role FROM messages WHERE conversation_id = ?", self.conversation_id)], ["user"])

    def request_approval(self, *later_responses):
        with database.connect() as db:
            db.execute("UPDATE agent_mcp_servers SET approval_policy = 'always' WHERE label = 'deepwiki_docs'")
        approval = SimpleNamespace(type="mcp_approval_request", id="approval-1", server_label="deepwiki_docs", name="read_wiki_structure", arguments='{"repoName": "fastapi/fastapi"}')
        provider = self.script(reply(None, approval), *later_responses)
        response = self.send("Read the FastAPI wiki")
        self.assertEqual(response.status_code, 202)
        execution = response.json()["turn"]["executions"][0]
        self.assertEqual(execution["state"], "awaiting_approval")
        return provider, f"/api/tool-executions/{execution['id']}/approve"

    def test_approved_call_continues_the_same_response(self):
        provider, url = self.request_approval(reply("The wiki has five sections."))

        response = self.client.post(url, json={"approved": True})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["turn"]["assistant_message"]["content"], "The wiki has five sections.")
        self.assertEqual(provider.requests[1]["previous_response_id"], "response-1")
        self.assertEqual(provider.requests[1]["input"], [{"type": "mcp_approval_response", "approval_request_id": "approval-1", "approve": True}])
        self.assertEqual(self.client.post(url, json={"approved": True}).status_code, 409)

    def test_rejected_call_never_reaches_the_provider(self):
        provider, url = self.request_approval()

        response = self.client.post(url, json={"approved": False})

        self.assertEqual(response.json()["turn"]["executions"][0]["state"], "rejected")
        self.assertEqual(len(provider.requests), 1)

    def test_only_the_conversation_owner_can_approve(self):
        provider, url = self.request_approval()

        self.assertEqual(self.signed_in("john").post(url, json={"approved": True}).status_code, 404)
        self.assertEqual(len(provider.requests), 1)


class AgentModeTests(unittest.TestCase):
    def test_live_mode_needs_a_real_key(self):
        for key, expected in (("", "demo"), (main.PLACEHOLDER_API_KEY, "demo"), ("sk-something", "live")):
            with self.subTest(key=key), patch.dict(os.environ, {"OPENAI_API_KEY": key}):
                self.assertEqual(main.agent_mode(), expected)

    def test_placeholder_matches_the_example_file(self):
        example = (main.Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
        self.assertIn(f"OPENAI_API_KEY={main.PLACEHOLDER_API_KEY}", example)


if __name__ == "__main__":
    unittest.main()
