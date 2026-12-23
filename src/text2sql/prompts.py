"""Prompt format. Training, evaluation and serving MUST all use these same functions."""
from __future__ import annotations

import re

NOT_SQL_RESPONSE = "This is not SQL"

SYSTEM_PROMPT = (
    "You are a SQLite expert. Given a database schema and a question, write one SQLite SELECT query that answers it. "
    "Output only the SQL query, with no explanation and no markdown code fences. "
    "If the question is irrelevant, off-topic, or cannot be answered using the provided database schema, "
    f"ignore it and respond with exactly: {NOT_SQL_RESPONSE}"
)



def build_user_prompt(schema_ddl: str, question: str) -> str:
    return f"Schema:\n{schema_ddl}\n\nQuestion: {question}\nSQL:"


def build_messages(
    schema_ddl: str,
    question: str,
    previous_sql: str | None = None,
    error: str | None = None,
) -> list[dict]:
    """Chat messages. When `error` is set, append a self-correction turn."""
    msgs = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_prompt(schema_ddl, question)},
    ]
    if previous_sql and error:
        msgs.append({"role": "assistant", "content": previous_sql})
        msgs.append(
            {
                "role": "user",
                "content": f"That query failed with this SQLite error: {error}\n"
                "Return a corrected SQLite query. Only the SQL.",
            }
        )
    return msgs


_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def is_not_sql_response(text: str) -> bool:
    cleaned = re.sub(r"[.!?\s]+$", "", text.strip()).lower()
    return cleaned == NOT_SQL_RESPONSE.lower()


def extract_sql(text: str) -> str:
    """Strip code fences and a leading 'SQL:' label. Extra statements are kept on purpose,
    so the SQL guard (not this function) rejects them."""
    text = text.strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    text = re.sub(r"^\s*sql\s*:\s*", "", text, flags=re.IGNORECASE)
    return text.strip().rstrip(";").strip()
