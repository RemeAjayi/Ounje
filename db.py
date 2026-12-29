import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4


DB_PATH = Path(__file__).with_name("ounje.sqlite3")
UUID_PATTERN = "-".join("[0-9a-f]" * length for length in (8, 4, 4, 4, 12))
UUID_DEFAULT = """
    lower(hex(randomblob(4)) || '-' || hex(randomblob(2)) || '-4' ||
          substr(hex(randomblob(2)), 2) || '-' ||
          substr('89ab', 1 + (random() & 3), 1) || substr(hex(randomblob(2)), 2) ||
          '-' || hex(randomblob(6)))
"""


def _create_base_schema(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS recipes (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            cuisine TEXT NOT NULL,
            spicy INTEGER NOT NULL CHECK (spicy IN (0, 1)),
            cooking_time INTEGER NOT NULL CHECK (cooking_time >= 0)
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS recipe_feedback (
            user_id INTEGER NOT NULL REFERENCES users(id),
            recipe_id INTEGER NOT NULL REFERENCES recipes(id),
            feedback TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, recipe_id)
        )
    """)
    connection.execute("""
        INSERT INTO recipes (name, cuisine, spicy, cooking_time) VALUES
            ('Jollof rice', 'Nigerian', 1, 60),
            ('Efo riro', 'Nigerian', 1, 40),
            ('Moi moi', 'Nigerian', 0, 60),
            ('Chicken stir fry', 'Asian-inspired', 0, 25)
    """)


def _add_recipe_details(connection: sqlite3.Connection) -> None:
    connection.execute("ALTER TABLE recipes ADD COLUMN description TEXT NOT NULL DEFAULT ''")
    connection.execute("""
        CREATE TABLE recipe_ingredients (
            recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
            ingredient TEXT NOT NULL,
            quantity REAL CHECK (quantity > 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (recipe_id, ingredient)
        )
    """)

    sample_details = [
        (
            1, "Jollof rice", "Rice cooked in a spicy tomato and red pepper sauce.",
            [
                ("long-grain rice", 2, "cup"), ("tomato", 3, "each"),
                ("red bell pepper", 1, "each"), ("onion", 1, "each"),
                ("Scotch bonnet pepper", 1, "each"), ("vegetable oil", 3, "tbsp"),
                ("tomato paste", 2, "tbsp"), ("vegetable stock", 2, "cup"),
            ],
        ),
        (
            2, "Efo riro", "A spicy spinach stew with peppers, onion, and palm oil.",
            [
                ("spinach", 450, "g"), ("red bell pepper", 2, "each"),
                ("onion", 1, "each"), ("Scotch bonnet pepper", 1, "each"),
                ("palm oil", 3, "tbsp"), ("ground crayfish", 1, "tbsp"),
            ],
        ),
        (
            3, "Moi moi", "A savory steamed bean pudding with sweet red pepper and onion.",
            [
                ("peeled black-eyed peas", 2, "cup"), ("red bell pepper", 1, "each"),
                ("onion", 1, "each"), ("vegetable oil", 3, "tbsp"),
                ("water", 1, "cup"), ("salt", 1, "tsp"),
            ],
        ),
        (
            4, "Chicken stir fry", "Chicken and vegetables tossed in a mild soy and ginger sauce.",
            [
                ("chicken breast", 450, "g"), ("broccoli", 2, "cup"),
                ("red bell pepper", 1, "each"), ("soy sauce", 2, "tbsp"),
                ("fresh ginger", 1, "tsp"), ("vegetable oil", 1, "tbsp"),
            ],
        ),
    ]
    for recipe_id, name, description, ingredients in sample_details:
        updated = connection.execute(
            "UPDATE recipes SET description = ? WHERE id = ? AND name = ?",
            (description, recipe_id, name),
        )
        if updated.rowcount:
            connection.executemany(
                "INSERT INTO recipe_ingredients (recipe_id, ingredient, quantity, unit) VALUES (?, ?, ?, ?)",
                ((recipe_id, ingredient, quantity, unit) for ingredient, quantity, unit in ingredients),
            )


def _migrate_to_uuid_keys(connection: sqlite3.Connection) -> None:
    for table in ("users", "recipes", "recipe_ingredients", "recipe_feedback"):
        connection.execute(f"ALTER TABLE {table} RENAME TO legacy_{table}")

    connection.execute(f"""
        CREATE TABLE users (
            id TEXT NOT NULL PRIMARY KEY DEFAULT ({UUID_DEFAULT}) CHECK (id GLOB '{UUID_PATTERN}'),
            name TEXT NOT NULL
        )
    """)
    connection.execute(f"""
        CREATE TABLE recipes (
            user_id TEXT NOT NULL REFERENCES users(id),
            recipe_id TEXT NOT NULL DEFAULT ({UUID_DEFAULT}) CHECK (recipe_id GLOB '{UUID_PATTERN}'),
            name TEXT NOT NULL,
            cuisine TEXT NOT NULL,
            spicy INTEGER NOT NULL CHECK (spicy IN (0, 1)),
            cooking_time INTEGER NOT NULL CHECK (cooking_time >= 0),
            description TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (user_id, recipe_id)
        )
    """)
    connection.execute("""
        CREATE TABLE recipe_ingredients (
            user_id TEXT NOT NULL,
            recipe_id TEXT NOT NULL,
            ingredient TEXT NOT NULL,
            quantity REAL CHECK (quantity > 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (user_id, recipe_id, ingredient),
            FOREIGN KEY (user_id, recipe_id) REFERENCES recipes(user_id, recipe_id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE TABLE recipe_feedback (
            user_id TEXT NOT NULL REFERENCES users(id),
            recipe_user_id TEXT NOT NULL,
            recipe_id TEXT NOT NULL,
            feedback TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, recipe_id),
            FOREIGN KEY (recipe_user_id, recipe_id) REFERENCES recipes(user_id, recipe_id)
        )
    """)

    for table in ("legacy_users", "legacy_recipes"):
        connection.execute(f"ALTER TABLE {table} ADD COLUMN uuid TEXT")
        connection.execute(f"UPDATE {table} SET uuid = {UUID_DEFAULT}")

    library_user_id = str(uuid4())
    connection.execute("INSERT INTO users (id, name) VALUES (?, ?)", (library_user_id, "Ounje Recipe Library"))
    connection.execute("INSERT INTO users (id, name) SELECT uuid, name FROM legacy_users")
    connection.execute("""
        INSERT INTO recipes (user_id, recipe_id, name, cuisine, spicy, cooking_time, description)
        SELECT ?, uuid, name, cuisine, spicy, cooking_time, description FROM legacy_recipes ORDER BY id
    """, (library_user_id,))
    connection.execute("""
        INSERT INTO recipe_ingredients (user_id, recipe_id, ingredient, quantity, unit)
        SELECT ?, r.uuid, i.ingredient, i.quantity, i.unit
        FROM legacy_recipe_ingredients AS i JOIN legacy_recipes AS r ON r.id = i.recipe_id
    """, (library_user_id,))
    connection.execute("""
        INSERT INTO recipe_feedback (user_id, recipe_user_id, recipe_id, feedback, updated_at)
        SELECT u.uuid, ?, r.uuid, f.feedback, f.updated_at
        FROM legacy_recipe_feedback AS f
        JOIN legacy_users AS u ON u.id = f.user_id
        JOIN legacy_recipes AS r ON r.id = f.recipe_id
    """, (library_user_id,))

    for table in ("recipe_feedback", "recipe_ingredients", "recipes", "users"):
        connection.execute(f"DROP TABLE legacy_{table}")


def _initialize(connection: sqlite3.Connection) -> None:
    if connection.execute("PRAGMA user_version").fetchone()[0] >= 6:
        return

    with connection:
        connection.execute("BEGIN IMMEDIATE")
        # Another connection may have migrated the database while we waited.
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            _create_base_schema(connection)
        if version < 2:
            _add_recipe_details(connection)
        if version < 3:
            _migrate_to_uuid_keys(connection)
        if version < 4:
            connection.execute("""
                CREATE TABLE chat_queries (
                    id TEXT NOT NULL PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    user_id TEXT REFERENCES users(id),
                    question TEXT NOT NULL,
                    answer TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                )
            """)
            connection.execute("CREATE INDEX chat_queries_conversation ON chat_queries (conversation_id)")
        if version < 5:
            connection.execute(f"""
                CREATE TABLE user_preferences (
                    id TEXT NOT NULL PRIMARY KEY DEFAULT ({UUID_DEFAULT}) CHECK (id GLOB '{UUID_PATTERN}'),
                    user_id TEXT NOT NULL REFERENCES users(id),
                    preference TEXT NOT NULL CHECK (length(trim(preference)) > 0),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (user_id, preference)
                )
            """)
        if version < 6:
            connection.execute("ALTER TABLE recipes ADD COLUMN source_url TEXT")
            connection.execute("ALTER TABLE recipes ADD COLUMN instructions TEXT NOT NULL DEFAULT '[]'")
            connection.execute("CREATE UNIQUE INDEX recipes_owner_source ON recipes (user_id, source_url)")
            connection.execute("PRAGMA user_version = 6")


@contextmanager
def connect_db() -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(DB_PATH)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        _initialize(connection)
        with connection:
            yield connection


def fetch_recipes() -> list[dict[str, Any]]:
    """Read recipes and their ingredients from one database snapshot."""
    ingredients_by_recipe = defaultdict(list)
    with connect_db() as connection:
        connection.execute("BEGIN")
        rows = connection.execute("""
            SELECT user_id, recipe_id, name, cuisine, spicy, cooking_time, description, source_url, instructions
            FROM recipes ORDER BY rowid
        """).fetchall()
        for row in connection.execute(
            "SELECT user_id, recipe_id, ingredient, quantity, unit FROM recipe_ingredients ORDER BY ingredient"
        ):
            key = (row["user_id"], row["recipe_id"])
            ingredients_by_recipe[key].append({
                "ingredient": row["ingredient"],
                "quantity": row["quantity"],
                "unit": row["unit"],
            })

    recipes = []
    for row in rows:
        recipe = dict(row)
        recipe["spicy"] = bool(recipe["spicy"])
        recipe["instructions"] = json.loads(recipe["instructions"])
        recipe["ingredients"] = ingredients_by_recipe[(recipe["user_id"], recipe["recipe_id"])]
        recipes.append(recipe)
    return recipes


def save_recipe(user_id: str, recipe: dict[str, Any]) -> str:
    """Save a validated web recipe and its ingredients in one transaction."""
    with connect_db() as connection:
        saved = connection.execute("""
            INSERT INTO recipes (user_id, name, cuisine, spicy, cooking_time, description, source_url, instructions)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id, source_url) DO NOTHING
            RETURNING recipe_id
        """, (
            user_id, recipe["name"], recipe["cuisine"], recipe["spicy"], recipe["cooking_time"],
            recipe["description"], recipe["source_url"], json.dumps(recipe["instructions"]),
        )).fetchone()
        if saved is None:
            existing = connection.execute(
                "SELECT recipe_id FROM recipes WHERE user_id = ? AND source_url = ?",
                (user_id, recipe["source_url"]),
            ).fetchone()
            return existing["recipe_id"]

        recipe_id = saved["recipe_id"]
        connection.executemany("""
            INSERT INTO recipe_ingredients (user_id, recipe_id, ingredient, quantity, unit)
            VALUES (?, ?, ?, ?, ?)
        """, (
            (user_id, recipe_id, item["ingredient"], item["quantity"], item["unit"])
            for item in recipe["ingredients"]
        ))
        return recipe_id


def save_feedback(user_id: str, recipe_user_id: str, recipe_id: str, feedback: str) -> None:
    """Save or replace a user's feedback for an owned recipe."""
    with connect_db() as connection:
        saved = connection.execute("""
            INSERT INTO recipe_feedback (user_id, recipe_user_id, recipe_id, feedback)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (user_id, recipe_id) DO UPDATE SET
                feedback = excluded.feedback,
                updated_at = CURRENT_TIMESTAMP
            WHERE recipe_feedback.recipe_user_id = excluded.recipe_user_id
        """, (user_id, recipe_user_id, recipe_id, feedback))
        if saved.rowcount == 0:
            raise ValueError("Feedback for this recipe ID already belongs to a different recipe owner.")


def save_preference(user_id: str, preference: str) -> None:
    """Save a preference once per user and exact text."""
    with connect_db() as connection:
        connection.execute("""
            INSERT INTO user_preferences (user_id, preference) VALUES (?, ?)
            ON CONFLICT (user_id, preference) DO NOTHING
        """, (user_id, preference.strip()))


def start_chat_query(conversation_id: str, user_id: str | None, question: str) -> str:
    query_id = str(uuid4())
    with connect_db() as connection:
        connection.execute(
            "INSERT INTO chat_queries (id, conversation_id, user_id, question) VALUES (?, ?, ?, ?)",
            (query_id, conversation_id, user_id, question),
        )
    return query_id


def finish_chat_query(query_id: str, *, answer: str | None = None, error: str | None = None) -> None:
    with connect_db() as connection:
        connection.execute("UPDATE chat_queries SET answer = ?, error = ? WHERE id = ?", (answer, error, query_id))


def fetch_chat_queries(conversation_id: str | None = None, *, limit: int = 100) -> list[dict[str, Any]]:
    with connect_db() as connection:
        rows = connection.execute("""
            SELECT q.id, q.question, q.answer, q.error, q.created_at, users.name AS user_name
            FROM chat_queries AS q LEFT JOIN users ON q.user_id = users.id
            WHERE (? IS NULL OR q.conversation_id = ?)
            ORDER BY q.rowid DESC LIMIT ?
        """, (conversation_id, conversation_id, limit)).fetchall()
    return [dict(row) for row in rows]


def fetch_user_name(user_id: str) -> str | None:
    with connect_db() as connection:
        row = connection.execute("SELECT name FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["name"] if row else None


def get_or_create_user(name: str) -> str:
    name = name.strip()
    if not name:
        raise ValueError("Enter a name for your local profile.")

    with connect_db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        matches = [
            row["id"] for row in connection.execute("SELECT id, name FROM users")
            if row["name"].strip().casefold() == name.casefold()
        ]
        if len(matches) > 1:
            raise ValueError("Several profiles share that name. Specify one with --user-id.")
        if matches:
            return matches[0]

        user = connection.execute("INSERT INTO users (name) VALUES (?) RETURNING id", (name,)).fetchone()
        return user["id"]


if __name__ == "__main__":
    with connect_db():
        print(f"SQLite database ready at {DB_PATH}")
