import json
import os
from collections import defaultdict
from typing import Any, Literal

from openrouter import OpenRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from db import connect_db

FilterName = Literal["cuisine", "spicy", "cooking_time"]

class Filter(BaseModel):
    name: FilterName
    value: Any


def search_recipes(filters: list[Filter] | None = None) -> list[dict[str, Any]]:
    active_filters = filters if filters is not None else []
    matches = []
    ingredients_by_recipe = defaultdict(list)

    with connect_db() as connection:
        connection.execute("BEGIN")
        rows = connection.execute(
            "SELECT user_id, recipe_id, name, cuisine, spicy, cooking_time, description FROM recipes ORDER BY rowid"
        ).fetchall()
        for row in connection.execute(
            "SELECT user_id, recipe_id, ingredient, quantity, unit FROM recipe_ingredients ORDER BY ingredient"
        ):
            key = (row["user_id"], row["recipe_id"])
            ingredients_by_recipe[key].append({
                "ingredient": row["ingredient"],
                "quantity": row["quantity"],
                "unit": row["unit"],
            })

    for row in rows:
        recipe = dict(row)
        recipe["spicy"] = bool(recipe["spicy"])
        for rule in active_filters:
            if rule.name == "cooking_time":
                if recipe["cooking_time"] > rule.value:
                    break
            elif recipe[rule.name] != rule.value:
                break
        else:
            recipe["ingredients"] = ingredients_by_recipe[(recipe["user_id"], recipe["recipe_id"])]
            matches.append(recipe)

    return matches


class RecipeSearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    cuisine: str | None = Field(default=None, description="Exact cuisine name, such as Nigerian")
    spicy: bool | None = Field(default=None, description="Use false for non-spicy recipes")
    cooking_time: int | None = Field(
        default=None, ge=0, description="Maximum cooking time in minutes, inclusive"
    )


class Assistant:
    def __init__(self, client: OpenRouter | None = None):
        self.client = client
        self.tools = [{
            "type": "function",
            "name": "search_recipes",
            "description": "Find recipes that match every supplied filter. Omit unspecified filters.",
            "parameters": RecipeSearchInput.model_json_schema(),
            "strict": False,
        }]

    def reply(self, question: str) -> str:
        if self.client is not None:
            return self._reply(question, self.client)

        api_key = os.getenv("OPENROUTER_API_KEY")
        if not api_key:
            raise RuntimeError("Set OPENROUTER_API_KEY to make a live request.")
        with OpenRouter(api_key=api_key) as client:
            return self._reply(question, client)

    def _reply(self, question: str, client: OpenRouter) -> str:
        conversation = [{"role": "user", "content": question}]
        instructions = (
            """Use search_recipes for recipe requests. If a matching recipe is not found search the web.
               When a user gives feedback about a recipe, use save_feedback to save the users feedback.
            """
        )

        # Allow one search round and one follow-up for the final answer.
        for tool_choice in ("auto", "none"):
            response = client.responses.send(
                model="openrouter/free",
                input=conversation,
                instructions=instructions,
                tools=self.tools,
                tool_choice=tool_choice,
                retries=None,
            )
            if response.status != "completed":
                message = response.error.message if response.error else f"Response ended as {response.status}"
                raise RuntimeError(message)

            calls = [item for item in response.output if item.type == "function_call"]
            if not calls:
                text = "".join(
                    part.text
                    for item in response.output if item.type == "message"
                    for part in item.content if part.type == "output_text"
                ).strip()
                if not text:
                    raise RuntimeError(f"Empty reply (response {response.id})")
                return text

            if tool_choice == "none":
                break
            conversation.extend(item.model_dump(mode="json", by_alias=True) for item in response.output)
            for call in calls:
                if call.name != "search_recipes":
                    raise RuntimeError(f"Unexpected tool call: {call.name}")
                try:
                    arguments = RecipeSearchInput.model_validate_json(call.arguments)
                except ValidationError as error:
                    raise RuntimeError("The model sent invalid recipe filters.") from error
                filters = [
                    Filter(name=name, value=value)
                    for name, value in arguments.model_dump(exclude_none=True).items()
                ]
                conversation.append({
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(search_recipes(filters)),
                })

        raise RuntimeError("The model requested another tool call instead of a final answer.")
