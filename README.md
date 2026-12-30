# Ounje

Ounje is a terminal assistant for deciding what to cook. Search saved recipes by cuisine, cooking time, or spice level, and keep recipe feedback and dietary preferences in a local profile. Enable web search to find and save recipes from public websites. Ounje works with OpenRouter or a local Ollama model.


Create a `.env` file in that folder and configure one provider.

### OpenRouter

Add your OpenRouter API key to `.env`. Ounje uses `openrouter/free` by default.

```dotenv
OUNJE_PROVIDER=openrouter
OPENROUTER_API_KEY=your_key_here
```

### Ollama

Install and start Ollama, then run `ollama pull qwen3.5:2b` to install the default model. Select Ollama in `.env`.

```dotenv
OUNJE_PROVIDER=ollama
```

Set `OLLAMA_MODEL` to use another installed model that supports tool calling. Set `OLLAMA_HOST` if your server runs at an address other than `http://127.0.0.1:11434`.

### Start a chat

```sh
uv run app.py
```

`uv` installs the project dependencies on the first run, and Ounje loads `.env` automatically. To switch providers for one session, add `--provider ollama` or `--provider openrouter`. Add `--model MODEL` to choose a model for that session. If you leave `OUNJE_PROVIDER` unset, Ounje uses OpenRouter.

## Use Ounje

Enter your name to create or reopen a local profile. Use the same name in future sessions to find your saved recipes, preferences, and query history. Use `--user-id` if you already know your profile ID. Type `/quit` to leave the chat.

Try asking “Find a non-spicy Nigerian recipe.” You can also tell Ounje about an ongoing preference, such as “I avoid peanuts,” or give feedback on a saved recipe by name.

### Find and save web recipes

Add `--web` to your chat command for either provider. Ask for a recipe online, then say “Save that recipe” once you’ve chosen one. For a saved web recipe, Ounje keeps the source URL, ingredients, and preparation steps in your profile.

- **OpenRouter** uses your existing API key. Web searches can use credits even with `openrouter/free`.
- **Ollama** can use its hosted web tools with `OLLAMA_API_KEY` in `.env`, or a SearXNG instance configured through `SEARXNG_URL`. If both are set, Ounje uses SearXNG.

#### Run SearXNG for Ollama

This setup uses Docker Compose, OpenSSL, and `curl`. Start Docker, then run the command below to launch SearXNG.

```sh
SEARXNG_SECRET="$(openssl rand -hex 32)" docker compose up -d searxng
```

Add `SEARXNG_URL=http://127.0.0.1:8080` to `.env`, then start your Ollama chat with `--web`. SearXNG sends your search queries to its configured search engines, and Ounje uses `curl` to read public recipe pages. This setup uses no Ollama API key or web-search quota. [ollama-websearch guide](https://github.com/Webhuis/ollama-websearch#option-1-searxng-recommended--private-free-no-api-key)

### View query history

```sh
uv run app.py queries
```

This lists the most recent 20 prompts with their timestamps, profiles, and reply status. Add `--limit 50` to see up to 50 entries. Ounje stores prompts and answers in the local SQLite database `ounje.sqlite3`.

## Watch the agent trace

In the first terminal, start Ounje with tracing enabled. Add `--web` if you want to watch web search and page fetches too.

```sh
uv run app.py --trace
```

Open a second terminal in the project folder and follow the trace file as you chat.

```sh
tail -F ounje.trace.log
```

The trace shows Ounje’s model requests, the tools it calls, result counts or statuses, and where a turn failed. It works with either provider and records activity from the chats you start with `--trace`. Press `Ctrl+C` in the second terminal to stop following the file while keeping your chat open.
