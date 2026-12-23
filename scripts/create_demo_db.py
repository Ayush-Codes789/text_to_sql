"""Create a small Spider-format demo database under data/spider/ for local testing.

Includes `concert_singer` and `pets` with realistic sample rows so the full LangGraph
pipeline (schema retrieval, SQL generation, sqlglot guard, read-only SQLite execution)
works immediately before downloading the full Spider dataset.

Usage:  python scripts/create_demo_db.py
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

TABLES = [
    {
        "db_id": "concert_singer",
        "table_names_original": ["stadium", "singer", "concert", "singer_in_concert"],
        "column_names_original": [
            [-1, "*"],
            [0, "stadium_id"], [0, "location"], [0, "name"], [0, "capacity"],
            [1, "singer_id"], [1, "name"], [1, "country"], [1, "song_name"],
            [1, "song_release_year"], [1, "age"], [1, "is_male"],
            [2, "concert_id"], [2, "concert_name"], [2, "theme"], [2, "stadium_id"], [2, "year"],
            [3, "concert_id"], [3, "singer_id"],
        ],
        "column_types": [
            "text",
            "number", "text", "text", "number",
            "number", "text", "text", "text", "text", "number", "others",
            "number", "text", "text", "number", "number",
            "number", "number",
        ],
        "primary_keys": [1, 5, 12],
        "foreign_keys": [[15, 1], [17, 12], [18, 5]],
    },
    {
        "db_id": "pets",
        "table_names_original": ["student", "pet", "has_pet"],
        "column_names_original": [
            [-1, "*"],
            [0, "stu_id"], [0, "name"], [0, "age"], [0, "major"],
            [1, "pet_id"], [1, "pet_type"], [1, "pet_age"], [1, "weight"],
            [2, "stu_id"], [2, "pet_id"],
        ],
        "column_types": [
            "text",
            "number", "text", "number", "text",
            "number", "text", "number", "number",
            "number", "number",
        ],
        "primary_keys": [1, 5],
        "foreign_keys": [[9, 1], [10, 5]],
    },
]

DEV = [
    {
        "db_id": "concert_singer",
        "question": "How many singers are from France?",
        "query": "SELECT count(*) FROM singer WHERE country = 'France'",
    },
    {
        "db_id": "concert_singer",
        "question": "Show name, country, and age for all singers ordered by age from oldest to youngest.",
        "query": "SELECT name, country, age FROM singer ORDER BY age DESC",
    },
    {
        "db_id": "pets",
        "question": "What is the heaviest pet weight?",
        "query": "SELECT max(weight) FROM pet",
    },
]


def _build_db(path: Path, statements: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        for stmt in statements:
            conn.execute(stmt)
        conn.commit()
    finally:
        conn.close()


def main() -> None:
    root = Path("data/spider")
    if (root / "tables.json").exists():
        print(f"Spider directory already exists at {root}; skipping demo DB creation.")
        return

    root.mkdir(parents=True, exist_ok=True)
    (root / "tables.json").write_text(json.dumps(TABLES, indent=2), encoding="utf-8")
    (root / "dev.json").write_text(json.dumps(DEV, indent=2), encoding="utf-8")

    _build_db(
        root / "database" / "concert_singer" / "concert_singer.sqlite",
        [
            "CREATE TABLE stadium (stadium_id INTEGER PRIMARY KEY, location TEXT, name TEXT, capacity INTEGER)",
            "CREATE TABLE singer (singer_id INTEGER PRIMARY KEY, name TEXT, country TEXT, "
            "song_name TEXT, song_release_year TEXT, age INTEGER, is_male INTEGER)",
            "CREATE TABLE concert (concert_id INTEGER PRIMARY KEY, concert_name TEXT, theme TEXT, "
            "stadium_id INTEGER, year INTEGER)",
            "CREATE TABLE singer_in_concert (concert_id INTEGER, singer_id INTEGER)",
            "INSERT INTO stadium VALUES "
            "(1,'Paris','Stade de France',81338),"
            "(2,'London','Wembley Stadium',90000),"
            "(3,'Tokyo','National Stadium',68000),"
            "(4,'Berlin','Olympiastadion',74475)",
            "INSERT INTO singer VALUES "
            "(1,'Ana Laurent','France','Midnight Seine','2019',30,0),"
            "(2,'Bo Moreau','France','Paris Rain','2021',41,1),"
            "(3,'Cy Rivera','Peru','Andes Echo','2018',25,0),"
            "(4,'Kenji Sato','Japan','Neon Pulse','2022',34,1),"
            "(5,'Maya Lind','Sweden','North Light','2020',28,0),"
            "(6,'Lucas Bernard','France','Blue Horizon','2023',37,1)",
            "INSERT INTO concert VALUES "
            "(1,'Summer Beats','Pop',1,2014),"
            "(2,'Rock Night','Rock',2,2015),"
            "(3,'Euro Live','Electronic',2,2016),"
            "(4,'Tokyo Fest','Pop',3,2015),"
            "(5,'Autumn Gala','Jazz',4,2013)",
            "INSERT INTO singer_in_concert VALUES (1,1),(1,2),(1,6),(2,3),(2,5),(3,1),(3,4),(4,4),(5,2)",
        ],
    )

    _build_db(
        root / "database" / "pets" / "pets.sqlite",
        [
            "CREATE TABLE student (stu_id INTEGER PRIMARY KEY, name TEXT, age INTEGER, major TEXT)",
            "CREATE TABLE pet (pet_id INTEGER PRIMARY KEY, pet_type TEXT, pet_age INTEGER, weight REAL)",
            "CREATE TABLE has_pet (stu_id INTEGER, pet_id INTEGER)",
            "INSERT INTO student VALUES "
            "(1,'Dee Patel',20,'Computer Science'),"
            "(2,'Eli Wong',22,'Data Science'),"
            "(3,'Nora Kim',19,'Statistics'),"
            "(4,'Sam Ortiz',21,'Mathematics')",
            "INSERT INTO pet VALUES "
            "(1,'dog',3,14.5),"
            "(2,'cat',2,4.2),"
            "(3,'dog',5,22.8),"
            "(4,'cat',1,3.4),"
            "(5,'rabbit',2,2.1)",
            "INSERT INTO has_pet VALUES (1,1),(1,2),(2,3),(3,4),(4,5)",
        ],
    )
    print(f"Created demo Spider-format databases in {root.resolve()}")


if __name__ == "__main__":
    main()
