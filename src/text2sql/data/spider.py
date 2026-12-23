"""Load the Spider benchmark: schemas (tables.json), examples, and SQLite paths."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Table:
    name: str
    columns: list[tuple[str, str]]  # (column name, type)
    primary_key: list[str] = field(default_factory=list)


@dataclass
class ForeignKey:
    table: str
    column: str
    ref_table: str
    ref_column: str


@dataclass
class Schema:
    db_id: str
    tables: dict[str, Table]
    foreign_keys: list[ForeignKey]

    def table_names(self) -> list[str]:
        return list(self.tables)


@dataclass
class Example:
    db_id: str
    question: str
    query: str


def _parse_schema(entry: dict) -> Schema:
    tnames = entry["table_names_original"]
    cols = entry["column_names_original"]
    ctypes = entry["column_types"]
    tables = {n: Table(n, []) for n in tnames}
    for (ti, cname), ctype in zip(cols, ctypes, strict=True):
        if ti < 0:  # the "*" pseudo-column
            continue
        tables[tnames[ti]].columns.append((cname, ctype))
    for pk in entry.get("primary_keys", []):
        for idx in pk if isinstance(pk, list) else [pk]:
            ti, cname = cols[idx]
            tables[tnames[ti]].primary_key.append(cname)
    fks = []
    for a, b in entry.get("foreign_keys", []):
        (ti, ca), (tj, cb) = cols[a], cols[b]
        fks.append(ForeignKey(tnames[ti], ca, tnames[tj], cb))
    return Schema(entry["db_id"], tables, fks)


def load_schemas(spider_dir: str | Path) -> dict[str, Schema]:
    """Read spider_dir/tables.json into {db_id: Schema}."""
    raw = json.loads((Path(spider_dir) / "tables.json").read_text(encoding="utf-8"))
    return {e["db_id"]: _parse_schema(e) for e in raw}


def load_examples(path: str | Path) -> list[Example]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Example(e["db_id"], e["question"], e["query"]) for e in raw]


def sqlite_path(spider_dir: str | Path, db_id: str) -> Path:
    return Path(spider_dir) / "database" / db_id / f"{db_id}.sqlite"


_PLAIN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _q(name: str) -> str:
    return name if _PLAIN.fullmatch(name) else f'"{name}"'


def render_ddl(schema: Schema, tables: list[str] | None = None) -> str:
    """CREATE TABLE text for the schema. With `tables`, only those tables (and FKs between them)."""
    keep = None if tables is None else {t.lower() for t in tables}
    blocks = []
    for t in schema.tables.values():
        if keep is not None and t.name.lower() not in keep:
            continue
        lines = [f"  {_q(c)} {ty.upper()}" for c, ty in t.columns]
        if t.primary_key:
            lines.append(f"  PRIMARY KEY ({', '.join(_q(c) for c in t.primary_key)})")
        for fk in schema.foreign_keys:
            if fk.table != t.name:
                continue
            if keep is not None and fk.ref_table.lower() not in keep:
                continue
            lines.append(f"  FOREIGN KEY ({_q(fk.column)}) REFERENCES {_q(fk.ref_table)}({_q(fk.ref_column)})")
        blocks.append(f"CREATE TABLE {_q(t.name)} (\n" + ",\n".join(lines) + "\n);")
    return "\n\n".join(blocks)
