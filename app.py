import argparse
import logging
import os
import sys
from pathlib import Path
from time import monotonic
from traceback import extract_tb
from uuid import uuid4

from dotenv import load_dotenv

import db
from model import Assistant, AssistantProtocol
from ollama import OllamaError, require_web_backend

trace = logging.getLogger("ounje.trace")
TRACE_PATH = Path(__file__).with_name("ounje.trace.log")


def chat(assistant: AssistantProtocol, user_id: str | None = None, *, web: bool = False) -> None:
    conversation_id = str(uuid4())
    web_status = "Web search on." if web else "Web search off. Restart with --web to enable it."
    print(f"Ounje chat ({assistant.provider}, {assistant.model}). {web_status} Type /quit to exit.")

    while True:
        try:
            question = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if question == "/quit":
            return
        if not question:
            continue

        history = []
        for query in reversed(db.fetch_chat_queries(conversation_id, limit=8)):
            if query["answer"] is not None:
                history.extend([
                    {"role": "user", "content": query["question"]},
                    {"role": "assistant", "content": query["answer"]},
                ])

        query_id = db.start_chat_query(conversation_id, user_id, question)
        started = monotonic()
        trace.info("Turn %s started provider=%s model=%s web=%s", query_id, assistant.provider, assistant.model, web)
        try:
            answer = assistant.reply(question, user_id=user_id, history=history, web=web)
        except KeyboardInterrupt:
            trace.info("Turn %s interrupted after %.2fs", query_id, monotonic() - started)
            db.finish_chat_query(query_id, error="Request interrupted.")
            print()
            return
        except Exception as failure:
            if trace.isEnabledFor(logging.INFO):
                frame = extract_tb(failure.__traceback__)[-1]
                trace.info("Turn %s failed after %.2fs error=%s at %s:%s", query_id, monotonic() - started,
                           type(failure).__name__, Path(frame.filename).name, frame.lineno)
            if isinstance(failure, OllamaError):
                error = str(failure)
            else:
                error = "The assistant could not complete the request."
            db.finish_chat_query(query_id, error=error)
            print(f"Ounje> {error}")
        else:
            trace.info("Turn %s answered in %.2fs", query_id, monotonic() - started)
            db.finish_chat_query(query_id, answer=answer)
            print(f"Ounje> {answer}")


def show_queries(limit: int) -> None:
    queries = db.fetch_chat_queries(limit=limit)
    if not queries:
        print("No queries yet.")
        return

    for query in queries:
        status = "Answered" if query["answer"] is not None else query["error"] or "Pending"
        user = query["user_name"] or "Local"
        print(f'{query["created_at"]}  {user}  [{status}]')
        print(query["question"])
        print()


def main(argv: list[str] | None = None) -> None:
    load_dotenv(Path(__file__).with_name(".env"))
    parser = argparse.ArgumentParser(description="Chat with Ounje and view past queries.")
    commands = parser.add_subparsers(dest="command", required=True)
    chat_parser = commands.add_parser(
        "chat", prog=parser.prog, help="Start an assistant chat (default).",
        description="Start an assistant chat. Use the queries command to view past queries.",
    )
    chat_parser.add_argument("--user-id", help="Use an existing Ounje user for preferences, feedback, and query attribution.")
    chat_parser.add_argument(
        "--provider", choices=("openrouter", "ollama"),
        help="Choose a provider. Defaults to OUNJE_PROVIDER or openrouter.",
    )
    chat_parser.add_argument("--model", help="Override the default model for the selected provider.")
    chat_parser.add_argument("--web", action="store_true", help="Enable the provider's web search and recipe imports.")
    chat_parser.add_argument("--trace", action="store_true", help="Write tool activity to ounje.trace.log.")
    queries_parser = commands.add_parser("queries", help="List recent queries, newest first.")
    queries_parser.add_argument("--limit", type=int, default=20, help="Number of queries to show.")
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in {"chat", "queries"}:
        argv = ["chat", *argv]
    args = parser.parse_args(argv)

    if args.command == "chat":
        args.provider = args.provider or os.getenv("OUNJE_PROVIDER") or "openrouter"
        if args.provider not in {"openrouter", "ollama"}:
            chat_parser.error("Set OUNJE_PROVIDER to openrouter or ollama.")
        if args.provider == "openrouter" and not os.getenv("OPENROUTER_API_KEY"):
            chat_parser.error("Set OPENROUTER_API_KEY in .env to use OpenRouter.")
        if args.web and args.provider == "ollama":
            try:
                require_web_backend()
            except OllamaError as error:
                chat_parser.error(str(error))
        user_id = args.user_id
        if user_id is None:
            try:
                name = input("Your name> ").strip()
                while not name:
                    name = input("Please enter your name> ").strip()
                user_id = db.get_or_create_user(name)
            except (EOFError, KeyboardInterrupt):
                print()
                return
            except ValueError as error:
                chat_parser.error(str(error))
        elif db.fetch_user_name(user_id) is None:
            chat_parser.error("The supplied user ID does not exist in the database.")
        assistant = Assistant(provider=args.provider, model=args.model)
        if not args.trace:
            chat(assistant, user_id, web=args.web)
            return
        try:
            handler = logging.FileHandler(TRACE_PATH, encoding="utf-8")
        except OSError as error:
            chat_parser.error(f"Could not open the trace log. {error}")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(process)d] %(message)s", "%Y-%m-%d %H:%M:%S"))
        previous_level = trace.level
        trace.setLevel(logging.INFO)
        trace.addHandler(handler)
        try:
            print(f"Tracing to {TRACE_PATH}")
            chat(assistant, user_id, web=args.web)
        finally:
            trace.removeHandler(handler)
            trace.setLevel(previous_level)
            handler.close()
    else:
        if args.limit < 1:
            queries_parser.error("--limit must be a positive integer.")
        show_queries(args.limit)


if __name__ == "__main__":
    main()
