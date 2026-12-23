"""Postgres connection helper (only needed for the pgvector store)."""
from __future__ import annotations


def connect(dsn: str):
    """Autocommit psycopg connection with the pgvector adapter registered."""
    import psycopg
    from pgvector.psycopg import register_vector

    conn = psycopg.connect(dsn, autocommit=True)
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(conn)
    return conn
