"""Toy Spider-shaped fixture: two tiny SQLite databases plus tables.json and dev.json."""
from __future__ import annotations

import json
import sqlite3

import pytest

from text2sql.app.pipeline import Pipeline
from text2sql.data.spider import load_schemas, sqlite_path
from text2sql.guard.input_guard import InputGuard, load_guard_config
from text2sql.guard.sql_guard import SQLGuard, sensitive_columns
from text2sql.llm.base import GenResult
from text2sql.retrieval.embedder import HashingEmbedder
from text2sql.retrieval.index import MemoryStore, index_schemas
from text2sql.retrieval.schema_docs import build_docs
from text2sql.retrieval.schema_graph import SchemaGraph
from text2sql.retrieval.search import SchemaRetriever

TABLES = [
    {
        "db_id": "concert_singer",
        "table_names_original": ["singer", "concert", "singer_in_concert"],
        "column_names_original": [
            [-1, "*"], [0, "singer_id"], [0, "name"], [0, "country"], [0, "age"],
            [1, "concert_id"], [1, "concert_name"], [1, "year"],
            [2, "concert_id"], [2, "singer_id"],
        ],
        "column_types": ["text", "number", "text", "text", "number", "number", "text", "number", "number", "number"],
        "primary_keys": [1, 5],
        "foreign_keys": [[8, 5], [9, 1]],
    },
    {
        "db_id": "pets",
        "table_names_original": ["student", "pet", "has_pet"],
        "column_names_original": [
            [-1, "*"], [0, "stu_id"], [0, "name"], [0, "age"],
            [1, "pet_id"], [1, "pet_type"], [1, "weight"],
            [2, "stu_id"], [2, "pet_id"],
        ],
        "column_types": ["text", "number", "text", "number", "number", "text", "number", "number", "number"],
        "primary_keys": [1, 4],
        "foreign_keys": [[7, 1], [8, 4]],
    },
]

DEV = [
    {"db_id": "concert_singer", "question": "How many singers are from France?",
     "query": "SELECT count(*) FROM singer WHERE country = 'France'"},
    {"db_id": "pets", "question": "What is the heaviest pet weight?",
     "query": "SELECT max(weight) FROM pet"},
]


def _make_db(path, statements):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    for s in statements:
        conn.execute(s)
    conn.commit()
    conn.close()


@pytest.fixture()
def spider_dir(tmp_path):
    root = tmp_path / "spider"
    root.mkdir()
    (root / "tables.json").write_text(json.dumps(TABLES))
    (root / "dev.json").write_text(json.dumps(DEV))
    _make_db(sqlite_path(root, "concert_singer"), [
        "CREATE TABLE singer (singer_id INTEGER PRIMARY KEY, name TEXT, country TEXT, age INTEGER)",
        "CREATE TABLE concert (concert_id INTEGER PRIMARY KEY, concert_name TEXT, year INTEGER)",
        "CREATE TABLE singer_in_concert (concert_id INTEGER, singer_id INTEGER)",
        "INSERT INTO singer VALUES (1,'Ana','France',30),(2,'Bo','France',41),(3,'Cy','Peru',25)",
        "INSERT INTO concert VALUES (1,'Rock Night',2014),(2,'Jazz Day',2015)",
        "INSERT INTO singer_in_concert VALUES (1,1),(1,2),(2,3)",
    ])
    _make_db(sqlite_path(root, "pets"), [
        "CREATE TABLE student (stu_id INTEGER PRIMARY KEY, name TEXT, age INTEGER)",
        "CREATE TABLE pet (pet_id INTEGER PRIMARY KEY, pet_type TEXT, weight REAL)",
        "CREATE TABLE has_pet (stu_id INTEGER, pet_id INTEGER)",
        "INSERT INTO student VALUES (1,'Dee',20),(2,'Eli',22)",
        "INSERT INTO pet VALUES (1,'dog',12.5),(2,'cat',4.0)",
        "INSERT INTO has_pet VALUES (1,1),(1,2),(2,2)",
    ])
    return root


class FakeGenerator:
    """Returns queued SQL strings, one per call; records the messages it received."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls: list[list[dict]] = []

    def generate(self, messages):
        self.calls.append(messages)
        return GenResult(self.outputs.pop(0), 0.0, 10, 5)


@pytest.fixture()
def make_pipeline(spider_dir):
    def _make(outputs, max_attempts=2):
        schemas = load_schemas(spider_dir)
        store, emb = MemoryStore(), HashingEmbedder()
        index_schemas(store, emb, build_docs(schemas))
        retriever = SchemaRetriever(store, emb, graph=SchemaGraph(schemas), top_k=2)
        cfg = load_guard_config("configs/guard.yaml")
        gen = FakeGenerator(outputs)
        pipe = Pipeline(
            schemas=schemas,
            retriever=retriever,
            generator=gen,
            input_guard=InputGuard(cfg["input"]),
            sql_guard=SQLGuard(cfg["sql"], sensitive_columns(schemas, cfg["sql"]["forbidden_column_patterns"])),
            db_path=lambda db: sqlite_path(spider_dir, db),
            max_attempts=max_attempts,
        )
        return pipe, gen

    return _make
