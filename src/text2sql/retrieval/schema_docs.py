"""Turn each table into one searchable text document."""
from __future__ import annotations

from dataclasses import dataclass

from text2sql.data.spider import Schema, Table


@dataclass
class SchemaDoc:
    db_id: str
    table: str
    text: str


def table_text(schema: Schema, table: Table) -> str:
    cols = ", ".join(f"{c} ({ty.lower()})" for c, ty in table.columns)
    text = f"database {schema.db_id} | table {table.name} | columns: {cols}"
    refs = [f"{f.column} -> {f.ref_table}.{f.ref_column}" for f in schema.foreign_keys if f.table == table.name]
    if refs:
        text += " | references: " + ", ".join(refs)
    return text


def build_docs(schemas: dict[str, Schema]) -> list[SchemaDoc]:
    return [
        SchemaDoc(s.db_id, t.name, table_text(s, t))
        for s in schemas.values()
        for t in s.tables.values()
    ]
