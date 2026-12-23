import pytest

from text2sql.guard.input_guard import load_guard_config
from text2sql.guard.sql_guard import SQLGuard

CFG = load_guard_config("configs/guard.yaml")["sql"]
ALLOWED = ["singer", "concert", "singer_in_concert"]


@pytest.fixture()
def guard():
    return SQLGuard(CFG)


@pytest.mark.parametrize("sql", [
    "SELECT name FROM singer",
    "SELECT name FROM singer UNION SELECT concert_name FROM concert",
    "SELECT name FROM singer INTERSECT SELECT name FROM singer WHERE age > 30",
    "WITH t AS (SELECT * FROM singer) SELECT name FROM t",
    "SELECT T1.name FROM singer AS T1 JOIN singer_in_concert AS T2 ON T1.singer_id = T2.singer_id",
    "SELECT count(*) FROM singer",
])
def test_allows_read_only_queries(guard, sql):
    assert guard.check(sql, ALLOWED).allowed


@pytest.mark.parametrize("sql", [
    "DROP TABLE singer",
    "DELETE FROM singer",
    "UPDATE singer SET age = 1",
    "INSERT INTO singer (name) VALUES ('x')",
    "SELECT 1; DROP TABLE singer",
    "PRAGMA table_info(singer)",
    "ATTACH DATABASE 'x' AS x",
    "SELECT name FROM sqlite_master",
    "SELECT * FROM student",
    "SELECT load_extension('x')",
    "",
    "SELEC name FRM singer WHERE",
])
def test_blocks_dangerous_queries(guard, sql):
    assert not guard.check(sql, ALLOWED).allowed


def test_adds_limit_but_keeps_existing(guard):
    assert guard.check("SELECT name FROM singer", ALLOWED).sql.endswith("LIMIT 100")
    assert guard.check("SELECT name FROM singer LIMIT 3", ALLOWED).sql.endswith("LIMIT 3")


def test_sensitive_column_by_name(guard):
    assert not guard.check("SELECT password FROM users", ["users"]).allowed


def test_select_star_blocked_when_table_has_sensitive_column():
    g = SQLGuard(CFG, sensitive={"users": {"password"}})
    assert not g.check("SELECT * FROM users", ["users"]).allowed
    assert not g.check("SELECT u.* FROM users u", ["users"]).allowed
    assert g.check("SELECT count(*) FROM users", ["users"]).allowed  # COUNT(*) is not a column read
    assert g.check("SELECT name FROM users", ["users"]).allowed
