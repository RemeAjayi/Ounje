import json
import re
import socket
import subprocess
from html.parser import HTMLParser
from ipaddress import ip_address
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from ollama import OllamaError


def search(base_url: str, query: str) -> list[dict[str, str]]:
    params = urlencode({"q": query, "format": "json"})
    try:
        with urlopen(f"{base_url.rstrip('/')}/search?{params}", timeout=20) as response:
            result = json.load(response)
        items = result["results"]
        if not isinstance(items, list):
            raise ValueError("Expected a list of search results.")
    except (OSError, TypeError, KeyError, ValueError) as error:
        raise OllamaError(f"SearXNG search failed at {base_url}: {error}") from error
    return [
        {"title": item.get("title") or "", "url": item["url"], "content": (item.get("content") or "")[:1500]}
        for item in items[:3]
    ]


class _RecipePage(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.structured: list[str] = []
        self.hidden_tag: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden_tag = tag
            if tag == "script" and dict(attrs).get("type") == "application/ld+json":
                self.hidden_tag = "json-ld"

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden_tag or (tag == "script" and self.hidden_tag == "json-ld"):
            self.hidden_tag = None

    def handle_data(self, data: str) -> None:
        if self.hidden_tag == "json-ld":
            self.structured.append(data.strip())
        elif self.hidden_tag is None and data.strip():
            self.text.append(data.strip())


def _public_addresses(url: str) -> tuple[str, int, list[str]]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = {"http": 80, "https": 443}.get(parts.scheme)
    if (port is None or parts.port not in {None, port} or parts.username is not None
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", host)):
        raise ValueError("Expected a public HTTP or HTTPS recipe URL.")
    addresses = {ip_address(info[4][0]) for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    if not addresses or any(not address.is_global or address.is_multicast for address in addresses):
        raise ValueError("Recipe URLs must resolve to public addresses.")
    ordered = sorted(addresses, key=lambda address: (address.version, int(address)))
    return host, port, [f"[{address}]" if address.version == 6 else str(address) for address in ordered]


def fetch_page(url: str) -> dict[str, str]:
    page_url = url
    try:
        for _ in range(4):
            host, port, addresses = _public_addresses(page_url)
            # Pin the checked addresses and validate each redirect before following it.
            response = subprocess.run(
                ["curl", "--disable", "--fail", "--silent", "--show-error", "--noproxy", "*",
                 "--proto", "=http,https", "--max-time", "8", "--max-filesize", "3000000", "--globoff",
                 "--resolve", f"{host}:{port}:{','.join(addresses)}",
                 "--write-out", "\n%{redirect_url}\n%{content_type}", "--", page_url],
                check=True, capture_output=True, timeout=10,
            )
            body, redirect, content_type = response.stdout.rsplit(b"\n", 2)
            if redirect:
                page_url = redirect.decode()
                continue
            if not content_type.lower().startswith((b"text/html", b"application/xhtml+xml")):
                raise ValueError("The recipe URL did not return an HTML page.")
            page = _RecipePage()
            page.feed(body.decode("utf-8", errors="replace"))
            page.close()
            structured = [entry for entry in page.structured if '"Recipe"' in entry]
            content = "\n".join([*structured, *page.text]).strip()
            if not content:
                raise ValueError("The recipe page contained no readable text.")
            return {"url": url, "title": "", "content": content[:16_000]}
        raise ValueError("The recipe URL redirected too many times.")
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        detail = str(error)
        if isinstance(error, subprocess.CalledProcessError):
            detail = error.stderr.decode(errors="replace").strip() or detail
        raise OllamaError(f"Could not read the recipe page: {detail}") from error
