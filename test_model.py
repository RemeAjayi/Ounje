import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from openrouter import OpenRouter

import db
from model import Assistant, OllamaAssistant


def response_body(request, output):
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 0,
        "completed_at": 0,
        "error": None,
        "frequency_penalty": None,
        "incomplete_details": None,
        "instructions": None,
        "metadata": None,
        "model": request["model"],
        "output": output,
        "parallel_tool_calls": False,
        "presence_penalty": None,
        "status": "completed",
        "temperature": None,
        "tool_choice": request["tool_choice"],
        "tools": request["tools"],
        "top_p": None,
    }


class AssistantTests(unittest.TestCase):
    def test_ollama_runs_local_recipe_tool_and_gets_a_reply(self):
        requests = []
        call = {
            "type": "function_call",
            "id": "fc_local",
            "call_id": "call_local",
            "name": "search_recipes",
            "arguments": json.dumps({"cuisine": "Nigerian", "spicy": False}),
        }
        reply = {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Try Moi moi."}],
        }

        def respond(request, *, timeout):
            self.assertEqual(request.full_url, "http://127.0.0.1:11434/v1/responses")
            self.assertIsNone(request.get_header("Authorization"))
            requests.append(json.loads(request.data))
            output = [call] if len(requests) == 1 else [reply]
            return BytesIO(json.dumps({"status": "completed", "output": output}).encode())

        with patch.dict(os.environ, {}, clear=True), patch("ollama.urlopen", side_effect=respond):
            answer = Assistant(provider="ollama", model="qwen3.5:2b").reply("Find a non-spicy Nigerian dish.")

        self.assertEqual(answer, "Try Moi moi.")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0]["model"], "qwen3.5:2b")
        self.assertEqual(requests[0]["tools"][0]["name"], "search_recipes")
        self.assertNotIn("tools", requests[1])
        tool_result = requests[1]["input"][-1]
        self.assertEqual(tool_result["call_id"], "call_local")
        self.assertEqual([recipe["name"] for recipe in json.loads(tool_result["output"])], ["Moi moi"])

    def test_ollama_web_tools_search_fetch_and_save(self):
        url = "https://example.com/egusi-soup"
        recipe = {
            "source_url": url, "name": "Egusi soup", "description": "A melon seed soup.",
            "cuisine": "Nigerian", "spicy": False, "cooking_time": 45,
            "ingredients": [{"ingredient": "egusi", "quantity": 1, "unit": "cup"}],
            "instructions": ["Cook the egusi mixture."],
        }
        tool_calls = iter([
            ("search_recipes", {"keyword": "egusi"}),
            ("web_search", {"query": "Nigerian egusi soup recipe"}),
            ("web_fetch", {"url": url}),
            ("save_recipes", recipe),
        ])
        requests = []

        def respond(request, *, timeout):
            body = json.loads(request.data)
            requests.append(request.full_url)
            if request.full_url == "https://ollama.com/api/web_search":
                self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
                self.assertEqual(body, {"query": "Nigerian egusi soup recipe", "max_results": 3})
                result = {"results": [{"title": "Egusi soup", "url": url, "content": "A recipe."}]}
            elif request.full_url == "https://ollama.com/api/web_fetch":
                self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
                self.assertEqual(body, {"url": url})
                result = {"title": "Egusi soup", "content": "Cook one cup of egusi."}
            else:
                self.assertEqual(request.full_url, "http://127.0.0.1:11434/v1/responses")
                self.assertIsNone(request.get_header("Authorization"))
                request_index = len(requests)
                if request_index == 2:
                    self.assertEqual([tool["name"] for tool in body["tools"]], ["web_search"])
                if request_index == 7:
                    self.assertEqual(json.loads(body["input"][-1]["output"])["status"], "saved")
                call = next(tool_calls, None)
                if call is None:
                    item = {"type": "message", "content": [{"type": "output_text", "text": "Saved Egusi soup."}]}
                else:
                    name, arguments = call
                    item = {"type": "function_call", "name": name, "call_id": f"call_{request_index}",
                            "arguments": json.dumps(arguments)}
                result = {"status": "completed", "output": [item]}
            return BytesIO(json.dumps(result).encode())

        with TemporaryDirectory() as directory, patch("db.DB_PATH", Path(directory) / "test.sqlite3"):
            user_id = db.get_or_create_user("Test cook")
            with patch.dict(os.environ, {"OLLAMA_API_KEY": "test-key"}, clear=True):
                with patch("ollama.urlopen", side_effect=respond):
                    answer = OllamaAssistant().reply("Find and save an egusi soup recipe.", user_id=user_id, web=True)
            saved = next(recipe for recipe in db.fetch_recipes() if recipe["source_url"] == url)
            self.assertEqual(saved["user_id"], user_id)
            self.assertEqual(saved["ingredients"], recipe["ingredients"])
        self.assertIn(url, answer)
        self.assertEqual(len(requests), 7)

    def reply_offline(self, question, arguments, answer, *, web=False, web_output=()):
        requests = []
        tool_call = {
            "id": "fc_recipe",
            "type": "function_call",
            "name": "search_recipes",
            "call_id": "call_recipe",
            "arguments": json.dumps(arguments),
        }

        def handle(request):
            self.assertEqual(request.url.path, "/api/v1/responses")
            body = json.loads(request.content)
            requests.append(body)
            self.assertEqual(body["model"], "openrouter/free")
            if len(requests) == 1:
                self.assertEqual(body["input"], [{"role": "user", "content": question}])
                self.assertEqual(body["tools"][0]["name"], "search_recipes")
                self.assertEqual(body["tool_choice"], "auto")
                return httpx.Response(200, json=response_body(body, [tool_call]))

            self.assertEqual(len(requests), 2)
            self.assertEqual(body["tool_choice"], "auto" if web else "none")
            self.assertEqual(body["input"][1]["call_id"], "call_recipe")
            message = {
                "type": "message",
                "id": "msg_recipe",
                "role": "assistant",
                "content": [{"type": "output_text", "text": answer}],
            }
            return httpx.Response(200, json=response_body(body, [*web_output, message]))

        with httpx.Client(transport=httpx.MockTransport(handle)) as http_client:
            with OpenRouter(api_key="offline-test", client=http_client) as client:
                reply = Assistant(client).reply(question, web=web)
        return reply, requests

    def test_search_returns_moi_moi(self):
        reply, requests = self.reply_offline(
            "Find a non-spicy Nigerian recipe.",
            {"cuisine": "Nigerian", "spicy": False},
            "Try Moi moi.",
        )
        output = requests[1]["input"][-1]
        self.assertEqual(output["type"], "function_call_output")
        self.assertEqual(output["call_id"], "call_recipe")
        self.assertEqual([recipe["name"] for recipe in json.loads(output["output"])], ["Moi moi"])
        self.assertEqual(reply, "Try Moi moi.")

    def test_search_returns_no_matches(self):
        reply, requests = self.reply_offline(
            "Find a Nigerian recipe I can cook in 25 minutes.",
            {"cuisine": "Nigerian", "cooking_time": 25},
            "No recipes match.",
        )
        self.assertEqual(json.loads(requests[1]["input"][-1]["output"]), [])
        self.assertEqual(reply, "No recipes match.")

    def test_search_includes_recipe_at_cooking_time_limit(self):
        _, requests = self.reply_offline(
            "Find a Nigerian recipe I can cook in 40 minutes.",
            {"cuisine": "Nigerian", "cooking_time": 40},
            "Try Efo riro.",
        )
        tool_output = requests[1]["input"][-1]
        recipes = json.loads(tool_output["output"])
        self.assertEqual([recipe["name"] for recipe in recipes], ["Efo riro"])

    def test_unmatched_nigerian_soup_request_uses_web_tools(self):
        url = "https://example.com/egusi-soup"
        reply, requests = self.reply_offline(
            "I want to make another Nigerian soup.",
            {"cuisine": "Nigerian", "keyword": "soup", "exclude_names": ["Efo riro"]},
            "I found an egusi soup recipe.",
            web=True,
            web_output=[
                {"type": "openrouter:web_search", "status": "completed", "id": "search_soup"},
                {"type": "openrouter:web_fetch", "status": "completed", "id": "fetch_soup", "url": url},
            ],
        )
        fallback = requests[1]
        self.assertEqual(json.loads(fallback["input"][-1]["output"]), [])
        self.assertEqual({tool["type"] for tool in fallback["tools"]}, {"openrouter:web_search", "openrouter:web_fetch"})
        self.assertIn("Local search found no match. Run web search now", fallback["instructions"])
        self.assertIn(url, reply)

    def test_rejects_invalid_filter_arguments(self):
        with self.assertRaisesRegex(RuntimeError, "invalid recipe filters"):
            self.reply_offline(
                "Find a recipe within 25 minutes.",
                {"cooking_time": "25"},
                "This answer should never be requested.",
            )
