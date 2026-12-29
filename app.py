import argparse
import os
from uuid import uuid4

import db
from model import Assistant, AssistantProtocol
from ollama import OllamaError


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
        try:
            answer = assistant.reply(question, user_id=user_id, history=history, web=web)
        except KeyboardInterrupt:
            db.finish_chat_query(query_id, error="Request interrupted.")
            print()
            return
        except Exception as failure:
            if isinstance(failure, OllamaError):
                error = str(failure)
            elif assistant.provider == "openrouter" and not os.getenv("OPENROUTER_API_KEY"):
                error = "Set OPENROUTER_API_KEY in .env and restart the chat."
            else:
                error = "The assistant could not complete the request."
            db.finish_chat_query(query_id, error=error)
            print(f"Ounje> {error}")
        else:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat with Ounje and view past queries.")
    commands = parser.add_subparsers(dest="command", required=True)
    chat_parser = commands.add_parser("chat", help="Start an assistant chat.")
    chat_parser.add_argument("--user-id", help="Use an existing Ounje user for preferences, feedback, and query attribution.")
    chat_parser.add_argument("--provider", choices=("openrouter", "ollama"), default="openrouter")
    chat_parser.add_argument("--model", help="Override the default model for the selected provider.")
    chat_parser.add_argument("--web", action="store_true", help="Enable the provider's web search and recipe imports.")
    queries_parser = commands.add_parser("queries", help="List recent queries, newest first.")
    queries_parser.add_argument("--limit", type=int, default=20, help="Number of queries to show.")
    args = parser.parse_args()

    if args.command == "chat":
        if args.web and args.provider == "ollama" and not os.getenv("OLLAMA_API_KEY"):
            chat_parser.error("Set OLLAMA_API_KEY to use Ollama web search.")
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
        chat(Assistant(provider=args.provider, model=args.model), user_id, web=args.web)
    else:
        if args.limit < 1:
            queries_parser.error("--limit must be a positive integer.")
        show_queries(args.limit)


if __name__ == "__main__":
    main()
