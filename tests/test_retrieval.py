from text2sql.data.spider import load_schemas, render_ddl
from text2sql.retrieval.embedder import HashingEmbedder
from text2sql.retrieval.index import MemoryStore, index_schemas
from text2sql.retrieval.metrics import gold_tables
from text2sql.retrieval.schema_docs import build_docs
from text2sql.retrieval.schema_graph import SchemaGraph
from text2sql.retrieval.search import SchemaRetriever


def _retriever(spider_dir, graph=True, top_k=1):
    schemas = load_schemas(spider_dir)
    store, emb = MemoryStore(), HashingEmbedder()
    index_schemas(store, emb, build_docs(schemas))
    return schemas, SchemaRetriever(store, emb, graph=SchemaGraph(schemas) if graph else None, top_k=top_k)


def test_routes_to_the_right_database(spider_dir):
    _, r = _retriever(spider_dir, graph=False)
    assert r.retrieve("How many singers are from France?").db_id == "concert_singer"
    assert r.retrieve("What is the heaviest pet weight?").db_id == "pets"


def test_db_filter_is_respected(spider_dir):
    _, r = _retriever(spider_dir, graph=False)
    assert r.retrieve("How many singers are there?", db_id="pets").db_id == "pets"


def test_fk_expansion_adds_join_partners(spider_dir):
    _, r = _retriever(spider_dir, graph=True, top_k=1)
    res = r.retrieve("How many singers are from France?")
    assert res.tables[0] == "singer" and "singer_in_concert" in res.tables


def test_render_ddl_subset_keeps_only_internal_fks(spider_dir):
    schemas = load_schemas(spider_dir)
    ddl = render_ddl(schemas["concert_singer"], ["singer", "singer_in_concert"])
    assert "CREATE TABLE singer (" in ddl and "CREATE TABLE concert (" not in ddl
    assert "REFERENCES singer(singer_id)" in ddl and "REFERENCES concert(" not in ddl


def test_gold_tables():
    sql = "SELECT T1.name FROM singer AS T1 JOIN concert AS T3 ON T1.x = T3.y"
    assert gold_tables(sql) == {"singer", "concert"}


def test_build_retriever_memory_store_indexes_on_startup(spider_dir):
    from text2sql.config import Settings
    from text2sql.retrieval.search import build_retriever

    schemas = load_schemas(spider_dir)
    retr = build_retriever(Settings(store="memory"), schemas, embedder=HashingEmbedder())
    assert retr.retrieve("What is the heaviest pet weight?").db_id == "pets"
