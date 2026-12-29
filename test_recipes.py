import json
import unittest

import httpx
from openrouter import OpenRouter

from recipes import Assistant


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
    def reply_offline(self, question, arguments, answer):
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
            self.assertEqual(body["tool_choice"], "none")
            self.assertEqual(body["input"][1]["call_id"], "call_recipe")
            message = {
                "type": "message",
                "id": "msg_recipe",
                "role": "assistant",
                "content": [{"type": "output_text", "text": answer}],
            }
            return httpx.Response(200, json=response_body(body, [message]))

        with httpx.Client(transport=httpx.MockTransport(handle)) as http_client:
            with OpenRouter(api_key="offline-test", client=http_client) as client:
                reply = Assistant(client).reply(question)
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

    def test_rejects_invalid_filter_arguments(self):
        with self.assertRaisesRegex(RuntimeError, "invalid recipe filters"):
            self.reply_offline(
                "Find a recipe within 25 minutes.",
                {"cooking_time": "25"},
                "This answer should never be requested.",
            )
