.PHONY: install up down spider index eval serve mcp redteam test lint tables freeze
RUN ?= run
BACKEND ?= openai

install:
	pip install -r requirements.txt && pip install -e .

up:            ## Postgres + pgvector
	docker compose up -d db

down:
	docker compose down

spider:        ## needs SPIDER_URL, see scripts/download_spider.sh
	bash scripts/download_spider.sh

index:         ## embed schemas into the vector store (T2S_STORE)
	python scripts/build_index.py

eval:          ## make eval RUN=qlora-fp16 BACKEND=openai
	python -m text2sql.eval.run_eval --run-name $(RUN) --backend $(BACKEND)

serve:         ## API on :8080
	uvicorn text2sql.app.main:app --host 0.0.0.0 --port 8080 --reload

mcp:           ## MCP server over stdio
	python -m text2sql.app.mcp_server

redteam:
	python -m text2sql.guard.redteam_eval

test:
	pytest -q

lint:
	ruff check src tests scripts

tables:        ## results/runs/*.json -> results/*.md and docs/accuracy.png
	python scripts/make_tables.py

freeze:
	pip freeze > requirements.lock
