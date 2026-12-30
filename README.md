# Ounje

Ounje is a household meal planning and grocery agent. The first exercise is local recipe search, which will later become an LLM tool.

## Run Ounje

From the project folder, run:

```sh
uv run app.py
```

Ounje loads `.env` automatically. Use `--provider openrouter` or `--provider ollama` to switch for one run. Set `OUNJE_PROVIDER` in `.env` to choose a default. Without that setting, Ounje uses OpenRouter.

| Provider | Setup |
| --- | --- |
| OpenRouter | Set `OPENROUTER_API_KEY` in `.env`. The default model is `openrouter/free`. |
| Ollama | Start Ollama and install `qwen3.5:2b` with `ollama pull qwen3.5:2b`, or set `OLLAMA_MODEL` to an installed tool-capable model. Set `OLLAMA_HOST` to change the server address from `http://127.0.0.1:11434`. |

Both providers support `--model` and `--user-id`. Enter your name to select a profile, and use the same name in future sessions to keep your recipes, preferences, and query history together. Type `/quit` to exit.

### Web recipes

Add `--web` to the same command for either provider. Ask for a recipe, then say “I like that recipe” or “Save that recipe” to save the source URL, ingredients, and preparation steps to your profile. OpenRouter web search can spend credits even with `openrouter/free`.

For Ollama with SearXNG, set `SEARXNG_URL=http://127.0.0.1:8080` in `.env` and start SearXNG with Docker. This setup uses no Ollama API key or web-search quota. [ollama-websearch guide](https://github.com/Webhuis/ollama-websearch#option-1-searxng-recommended--private-free-no-api-key)

```sh
SEARXNG_SECRET="$(openssl rand -hex 32)" docker compose up -d searxng
```

SearXNG sends queries to its configured search engines, and Ounje uses `curl` to read public recipe pages. For Ollama's hosted web tools, leave `SEARXNG_URL` unset and set `OLLAMA_API_KEY` in `.env`.

### View saved queries

View the most recent 20 queries from either provider. Use `--limit` to change how many appear.

```sh
uv run app.py queries
```

The query list shows the prompt, time, user when available, and reply status. Queries and answers are stored locally in SQLite.

### Watch tool activity

Add `--trace` to a chat command. In a second terminal, run `tail -F ounje.trace.log` from the project folder. The trace shows model requests, tool names, result counts or statuses, and failures for either provider. It records activity from new traced sessions.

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

Run `uv run python -m unittest -v`. The tests use fake HTTP responses to check tool arguments, local recipe results, and follow-up requests for both providers. For a live check, start a chat and ask “Find a non-spicy Nigerian recipe.”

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
