def tool_call_passes(name: str, arguments: dict[str, object]) -> bool:
    """Grade the tool call for the non-spicy Nigerian recipe eval."""
    return (
        name == "search_recipes"
        and arguments.get("cuisine") == "Nigerian"
        and arguments.get("spicy") is False
        and arguments.get("cooking_time") is None
    )
