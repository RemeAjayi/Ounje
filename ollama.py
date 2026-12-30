import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OllamaError(RuntimeError):
    """An Ollama model or web request did not complete."""


def require_web_backend() -> None:
    if not (os.getenv("SEARXNG_URL") or os.getenv("OLLAMA_API_KEY")):
        raise OllamaError("Set SEARXNG_URL or OLLAMA_API_KEY to use web search with Ollama.")


def _post_json(url: str, payload: dict[str, Any], *, api_key: str | None = None) -> dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if api_key is not None:
        headers["Authorization"] = f"Bearer {api_key}"
    request = Request(
        url,
        data=json.dumps(payload).encode(),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=120) as response:
            result = json.load(response)
    except HTTPError as error:
        try:
            body = json.load(error)
            detail = body.get("error") if isinstance(body, dict) else None
            if isinstance(detail, dict):
                detail = detail.get("message")
        except ValueError:
            detail = None
        raise OllamaError(f"Ollama returned HTTP {error.code}: {detail or error.reason}") from error
    except (URLError, TimeoutError) as error:
        raise OllamaError(f"Could not get a response from Ollama at {url}.") from error
    except ValueError as error:
        raise OllamaError("Ollama returned an invalid JSON response.") from error

    if not isinstance(result, dict):
        raise OllamaError("Ollama returned an invalid JSON response.")
    return result


def send_ollama(payload: dict[str, Any]) -> dict[str, Any]:
    host = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    if "://" not in host:
        host = f"http://{host}"
    result = _post_json(f"{host}/v1/responses", payload)
    if not isinstance(result.get("output"), list):
        raise OllamaError("Ollama returned an invalid Responses API reply.")
    return result


def web_search(query: str, api_key: str | None) -> list[dict[str, str]]:
    response = _post_json("https://ollama.com/api/web_search", {"query": query, "max_results": 3}, api_key=api_key)
    results = response.get("results") or []
    return [
        {"title": result["title"], "url": result["url"], "content": result["content"][:1500]}
        for result in results[:3]
    ]


def web_fetch(url: str, api_key: str | None) -> dict[str, str]:
    response = _post_json("https://ollama.com/api/web_fetch", {"url": url}, api_key=api_key)
    content = response.get("content")
    if not isinstance(content, str) or not content.strip():
        raise OllamaError("Ollama web fetch returned no page content.")
    return {"url": url, "title": response.get("title", ""), "content": content[:16_000]}
