.PHONY: setup lint format test eval-ci docker-build docker-test

setup:        ## instala dependências (inclui dev)
	uv sync --group dev

lint:         ## ruff check + verificação de formatação
	uv run ruff check .
	uv run ruff format --check .

format:       ## aplica a formatação
	uv run ruff format .

test:         ## pytest (acervo sintético em diretório temporário)
	uv run pytest

eval-ci:      ## ingest + eval no acervo sintético, como no CI
	rm -rf .ci && mkdir .ci
	uv run python tests/fixtures/gerar_pdfs.py .ci/acervo
	NORMAS_RAIZ=.ci/acervo NORMAS_DB=.ci/normas.db NORMAS_CATALOGO=.ci/catalogo.yaml uv run python normas.py ingest
	NORMAS_DB=.ci/normas.db NORMAS_PERGUNTAS=tests/fixtures/perguntas.yaml uv run python normas.py eval

docker-build: ## imagem do servidor MCP
	docker build -t normas-rag .

docker-test:  ## autoteste dentro do container
	docker run --rm normas-rag teste
