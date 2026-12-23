"""Foreign-key graph used to pull in join partners of retrieved tables.

Retrieval by similarity finds `singer` for "singers from France" but can miss the bridge
table `singer_in_concert` needed to join to `concert`. Expanding retrieved tables along FK
edges fixes that. Two backends: in-memory (default) and Neo4j.
"""
from __future__ import annotations

from collections import defaultdict

from text2sql.data.spider import Schema


def _expand(neigh: dict[str, list[str]], tables: list[str], max_extra: int) -> list[str]:
    seen = {t.lower() for t in tables}
    extra: list[str] = []
    for t in tables:
        for n in sorted(neigh.get(t.lower(), [])):
            if n.lower() not in seen:
                seen.add(n.lower())
                extra.append(n)
    return list(tables) + extra[:max_extra]


class SchemaGraph:
    def __init__(self, schemas: dict[str, Schema]):
        self.adj: dict[tuple[str, str], dict[str, None]] = defaultdict(dict)
        for s in schemas.values():
            for fk in s.foreign_keys:
                self.adj[(s.db_id, fk.table.lower())][fk.ref_table] = None
                self.adj[(s.db_id, fk.ref_table.lower())][fk.table] = None

    def expand(self, db_id: str, tables: list[str], max_extra: int = 2) -> list[str]:
        neigh = {t.lower(): list(self.adj.get((db_id, t.lower()), {})) for t in tables}
        return _expand(neigh, tables, max_extra)


class Neo4jSchemaGraph:
    def __init__(self, uri: str, user: str, password: str):
        from neo4j import GraphDatabase

        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def load(self, schemas: dict[str, Schema]) -> None:
        with self.driver.session() as s:
            s.run("MATCH (t:Table) DETACH DELETE t")
            for schema in schemas.values():
                for t in schema.tables.values():
                    s.run("MERGE (:Table {db: $db, name: $name})", db=schema.db_id, name=t.name)
                for fk in schema.foreign_keys:
                    s.run(
                        "MATCH (a:Table {db: $db, name: $a}), (b:Table {db: $db, name: $b}) "
                        "MERGE (a)-[:FK {column: $ca, ref: $cb}]->(b)",
                        db=schema.db_id, a=fk.table, b=fk.ref_table, ca=fk.column, cb=fk.ref_column,
                    )

    def expand(self, db_id: str, tables: list[str], max_extra: int = 2) -> list[str]:
        query = (
            "MATCH (a:Table {db: $db})-[:FK]-(b:Table {db: $db}) "
            "WHERE a.name IN $names AND NOT b.name IN $names "
            "RETURN DISTINCT b.name AS name ORDER BY name LIMIT $n"
        )
        with self.driver.session() as s:
            extra = [r["name"] for r in s.run(query, db=db_id, names=list(tables), n=max_extra)]
        return list(tables) + extra

    def close(self) -> None:
        self.driver.close()
