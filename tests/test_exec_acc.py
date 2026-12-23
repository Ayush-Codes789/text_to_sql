import pytest

from text2sql.data.spider import load_examples, sqlite_path
from text2sql.db.executor import QueryError, execute_readonly
from text2sql.eval.exec_acc import execution_match, results_match


def test_gold_vs_gold_is_100_percent(spider_dir):
    for ex in load_examples(spider_dir / "dev.json"):
        assert execution_match(sqlite_path(spider_dir, ex.db_id), ex.query, ex.query).correct


def test_different_text_same_rows_is_correct(spider_dir):
    db = sqlite_path(spider_dir, "concert_singer")
    gold = "SELECT count(*) FROM singer WHERE country = 'France'"
    pred = "SELECT COUNT(singer_id) FROM singer WHERE country LIKE 'france'"
    assert execution_match(db, gold, pred).correct


def test_wrong_result_and_errors_are_incorrect(spider_dir):
    db = sqlite_path(spider_dir, "concert_singer")
    gold = "SELECT name FROM singer WHERE country = 'France'"
    assert not execution_match(db, gold, "SELECT name FROM singer").correct
    bad = execution_match(db, gold, "SELECT nope FROM singer")
    assert not bad.correct and bad.error


def test_order_only_matters_with_order_by():
    assert results_match([(1,), (2,)], [(2,), (1,)], ordered=False)
    assert not results_match([(1,), (2,)], [(2,), (1,)], ordered=True)


def test_executor_is_read_only_and_capped(spider_dir):
    db = sqlite_path(spider_dir, "concert_singer")
    with pytest.raises(QueryError):
        execute_readonly(db, "DELETE FROM singer")
    r = execute_readonly(db, "SELECT * FROM singer", row_cap=2)
    assert len(r.rows) == 2 and r.truncated
    with pytest.raises(QueryError):
        execute_readonly(db, "SELECT 1; SELECT 2")


def test_executor_timeout(spider_dir):
    db = sqlite_path(spider_dir, "concert_singer")
    slow = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 100000000) SELECT count(*) FROM c"
    with pytest.raises(QueryError, match="timed out"):
        execute_readonly(db, slow, timeout_s=0.3)
