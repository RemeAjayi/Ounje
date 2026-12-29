# Ounje

Ounje is a household meal planning and grocery agent. The first exercise is local recipe search, which will later become an LLM tool.

## Setup

From the project folder, run `uv sync`. Use `uv run python` to try the exercise in a Python prompt.

## Chat and query history

With `OPENROUTER_API_KEY` set in `.env`, start a terminal chat:

```sh
uv run --env-file .env python -m app chat
```

Enter your name to select a local profile. A new name creates a profile with a UUID. Enter the same name next time to keep queries, feedback, and preferences linked to that profile. You can also pass `--user-id` to select an existing profile directly. Type `/quit` to exit.

To find and import recipes from the web, start a chat with web tools enabled:

```sh
uv run --env-file .env python -m app chat --web
```

Ask for a recipe, then say “I like that recipe” or “Save that recipe” once you've picked one. Ounje opens the source page and saves its URL, ingredients, and preparation steps to your profile. The same source URL is saved once per user. Web search can spend OpenRouter credits even with the free model router.

### Use Ollama locally

Start Ollama and make sure a tool-capable model is installed. The default is `qwen3.5:2b`. Use `ollama pull qwen3.5:2b` if you want to install that model, or choose an installed model with `--model`.

```sh
uv run --offline python -m app chat --provider ollama
```

Ollama uses its local Responses API at `http://127.0.0.1:11434` by default. Set `OLLAMA_HOST` to override the address or `OLLAMA_MODEL` to override the default model. Local recipe search, feedback, and preferences work with either provider.

For Ollama web search and recipe imports, set `OLLAMA_API_KEY` in `.env` and enable `--web`. The model runs locally. Ounje sends search queries and page URLs to Ollama's hosted web tools.

```sh
uv run --env-file .env python -m app chat --provider ollama --web
```

### View saved queries

View recent queries without calling OpenRouter:

```sh
uv run --offline python -m app queries --limit 20
```

The query list shows the prompt, time, user when available, and reply status. Queries and answers are stored locally in SQLite.

## Exercise

1. **Understand.** In `model.py`, each recipe must satisfy every filter. Cuisine and spiciness use equality. Cooking time is an inclusive maximum in minutes. `Filter` validates the allowed names.
2. **Plan.** Trace Moi moi through `cuisine="Nigerian"` and `spicy=False` by hand. At what point do you know the recipe belongs in the result?
3. **Try.** Implement `search_recipes()` and check the cases below.
4. **Look back.** Explain why an empty filter list returns every recipe and why matching two filters still returns a recipe only once.

| Filters | Expected recipe names |
| --- | --- |
| None supplied | All four recipes, once each |
| Cuisine Nigerian, spicy false | Moi moi |
| Cuisine Nigerian, at most 40 minutes | Efo riro |
| At most 25 minutes | Chicken stir fry |
| Cuisine Nigerian, at most 25 minutes | No matches |
| Unknown filter name such as `difficulty` | Pydantic validation error when creating the filter |

## Implementation plan

- Keep SQL execution in `db.py`. Model tools call database functions and handle tool inputs and results in `model.py`.
- Keep `search_recipes()` as a sequential loop when exposing it as an LLM tool. For four in-memory recipes, scheduling work in a thread pool would likely take longer than the filter checks.
- Consider `ThreadPoolExecutor` when adding independent blocking I/O, such as fetching prices from multiple grocery stores at the same time.

The feedback tool is available when the app passes an existing user's ID to `Assistant.reply(question, user_id=user_id)`. The model supplies the saved recipe name and the feedback text.

## Test the assistant offline

Run `uv run --offline python -m unittest -v` after setup. The tests use the OpenRouter SDK with a fake HTTP transport. They check tool arguments, local recipe results, and the follow-up request without using an API key or making network calls.

For an optional live check, set `OPENROUTER_API_KEY` in `.env` and run the following from the project folder. The assistant uses `openrouter/free` and sends up to two requests per question, including the follow-up with recipe results.

```sh
uv run --env-file .env python -c 'from model import Assistant; print(Assistant().reply("Find a non-spicy Nigerian recipe."))'
```

## Model evals

### Find a non-spicy Nigerian recipe

- **Prompt** — “Find a non-spicy Nigerian recipe.”
- **Tool call passes** if the model requests `search_recipes` with `{"cuisine": "Nigerian", "spicy": false}`. The prompt gives no cooking-time limit, so that filter should be omitted or null.
- **Final answer passes** if the model recommends Moi moi without recommending any other recipe. The wording can vary.

Record each check separately. The offline tests supply a scripted tool call and answer. A live eval grades the tool call and answer the model produces for the prompt.


TODO
- Fix web search
- Evals to check that the agent saves the users feedback and preferences
- Evals to check that the agent searches the web
- Evals to check the agent saves only recipes the user likes
- RAG with recipe books uploaded by users - start with Afrobowls & cite
- Learn other topics from the plan
