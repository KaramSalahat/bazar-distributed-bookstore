
import os
import json
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

JSON_FILE = BASE_DIR / "books.json"

DB_FILE = Path(
    os.getenv("BOOKS_DB", str(BASE_DIR / "books.db"))
)


def initialize_database():

    # Create the database directory if it does not exist.
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(JSON_FILE, "r", encoding="utf-8") as file:
        books = json.load(file)

    with sqlite3.connect(DB_FILE, timeout=10) as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                topic TEXT NOT NULL,
                price REAL NOT NULL CHECK (price >= 0),
                stock INTEGER NOT NULL CHECK (stock >= 0)
            )
        """)

        # Seed books without overwriting existing inventory.
        connection.executemany(
            """
            INSERT OR IGNORE INTO books
                (id, title, topic, price, stock)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    book["id"],
                    book["title"],
                    book["topic"],
                    book["price"],
                    book["stock"]
                )
                for book in books
            ]
        )

    print(f"Catalog database initialized: {DB_FILE}")
    print(f"Seed books: {len(books)}")


if __name__ == "__main__":
    initialize_database()
