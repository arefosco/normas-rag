# Normas RAG: busca em normas técnicas para agentes de IA

[![CI](https://github.com/arefosco/normas-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/arefosco/normas-rag/actions/workflows/ci.yml)

🇧🇷 Português · [🇺🇸 English](README.en.md)

```text
$ ./normas.py buscar "largura saída de emergência"
### NPT 012, item 6.1.6 (p. 7)
NPT 012 > 6 SAÍDAS (NORMAIS E DE EMERGÊNCIA) > 6.1 Generalidades
6.1.6 As circulações não podem sofrer estreitamento em sua «largura», no sentido da «saída» do recinto, ...
```

## Problema de negócio

Num escritório de engenharia, cada projeto precisa citar o **item exato** de normas técnicas (ABNT NBR, normas de bombeiros, leis e manuais). Elas estão espalhadas em centenas de PDFs. Procurar à mão é lento, e um LLM sozinho "inventa" itens. A ferramenta dá aos agentes de IA (e às pessoas) uma busca que devolve **norma, item, página e texto literal**, para que toda citação seja verificável.

## Dados e licença

- **Acervo não incluído.** Normas ABNT e similares são protegidas por direitos autorais. O repositório traz só o código; cada usuário aponta para o próprio acervo de PDFs em `NORMAS_RAIZ`.
- O índice local usado nos números abaixo cobre **280 documentos** e **31.979 trechos**.
- Código sob licença [MIT](LICENSE).

## Abordagem

1. **Ingestão** (`normas.py ingest`): lê os PDFs com PyMuPDF, infere norma, ano e disciplina pelo nome e pela pasta, e **divide o texto por item numerado** (6.1.6, Art. 12...), não em blocos de tamanho fixo. Assim cada resultado corresponde a uma unidade citável. A ingestão é incremental: só reprocessa arquivos novos ou alterados (pelo hash SHA-1).
2. **Índice:** SQLite FTS5 sem acentos, com filtros por disciplina, abrangência e vigência (normas revogadas ficam ocultas por padrão).
3. **Catálogo editável** (`catalogo.yaml`, gerado): correções manuais de metadados (norma, ano, vigência, "substituída por") valem na próxima ingestão.
4. **Servidor MCP** (`normas.py serve`): expõe `buscar_norma` e `ler_item` para que agentes de LLM (por exemplo, Claude) consultem e citem normas durante o trabalho.
5. **Avaliação** (`normas.py eval`): mede o acerto nos 5 primeiros resultados (hit@5) sobre perguntas com a norma e o item corretos conhecidos (`perguntas.yaml`).
6. **Higiene do acervo** (`acervo.py`): padroniza nomes e encontra duplicados exatos e quase exatos. Gera primeiro um plano em CSV e permite desfazer.

## Resultado

| Métrica | Valor |
|---|---|
Índice do acervo real construído no container em 17/12/2026: **263 PDFs**, **27.637 trechos**.

**Avaliação ampliada** ([`eval/`](eval/resultados.md)): 43 perguntas, das quais 37 têm resposta no acervo e 6 não têm. Execução única, sem ajustar índice nem busca.

| Métrica | Valor |
|---|---|
| hit@1 | 23/37 (62%) |
| hit@3 | 29/37 (78%) |
| hit@5 | **31/37 (84%)** |
| MRR@10 | 0,716 |
| hit@5: perguntas diretas e com siglas | 18/18 |
| hit@5: paráfrases em linguagem de obra | 10/15 |
| Falso positivo (perguntas sem resposta que recebem resultado) | **6/6** |
| Conjunto histórico (`perguntas.yaml`, 8 perguntas) | hit@5 8/8 |

Leitura: a busca acerta quando a pergunta usa os termos da norma e perde quando usa linguagem de obra. Ela **nunca** responde "nada encontrado", porque a consulta é um OR sem limiar. Por isso, quem precisa conferir o trecho antes de citar é o agente. As falhas e as melhorias propostas estão em [`eval/resultados.md`](eval/resultados.md).

**Como as perguntas foram criadas:** foram escritas com apoio de IA (Claude) a partir da leitura direta dos itens no banco, sem consultar a busca antes da medição. Elas se dividem em 10 diretas, 15 paráfrases, 8 com sinônimos ou siglas, 4 que atravessam normas e 6 sem resposta. **Revisão:** uma amostra de 10 perguntas foi revisada pelo autor (engenheiro) e aprovada sem alteração.

**Experimentos:** um limiar de cobertura de termos e um dicionário de sinônimos foram medidos contra o mesmo conjunto. Nenhum dos dois foi adotado. O limiar não reduz o falso positivo quando medido no trecho que o agente vê. Os sinônimos sobem o hit@5 para 33/37, mas foram escritos depois de ver as falhas. Os detalhes estão em `eval/resultados.md`.

## Como rodar

Requisitos: Python 3.11+ e [uv](https://docs.astral.sh/uv/). O `uv` instala as dependências declaradas no cabeçalho dos scripts.

```bash
export NORMAS_RAIZ="/caminho/para/pasta/de/normas"   # obrigatória para ingest e acervo.py
./normas.py teste                                     # autoteste (não precisa de acervo)
./normas.py ingest                                    # cria normas.db e catalogo.yaml
./normas.py buscar "critério de nega para estacas" -d estrutural
./normas.py item "NBR 6122" 9.2.2.1 --ano 2010
./normas.py eval                                      # hit@5 em perguntas.yaml
./normas.py serve                                     # servidor MCP (stdio)
```

Para usar o índice com um cliente MCP (por exemplo, Claude Code):

```json
{ "mcpServers": { "normas": { "command": "/caminho/normas-rag/normas.py", "args": ["serve"] } } }
```

Testado em dezembro de 2026: `teste`, `buscar`, `eval` e a mensagem de erro de `ingest` sem `NORMAS_RAIZ`.

## Docker (servidor MCP em container)

A imagem (multi-stage, `python:3.12-slim`, usuário não root, sem segredos) contém só o código e as dependências. **O índice não vai na imagem:** monte a pasta com o `normas.db` em `/data`.

```bash
docker build -t normas-rag .

# servidor MCP (stdio) usando um índice já criado em ./dados/normas.db
docker run -i --rm -v "$PWD/dados:/data:ro" normas-rag serve

# criar ou atualizar o índice a partir dos PDFs (acervo só leitura em /acervo)
docker run --rm -v "/caminho/das/normas:/acervo:ro" -v "$PWD/dados:/data" \
  -e NORMAS_RAIZ=/acervo normas-rag ingest
```

Testado em 17/12/2026 no Windows 11 (Docker Desktop 29.10, WSL2) com o acervo real: 283 arquivos, 263 PDFs indexados (21 deles via OCR), 3 PDFs escaneados sem texto aproveitável (`ocr_pendente`), 17 arquivos não PDF ignorados, 27.637 trechos e hit@5 de 8/8 no `perguntas.yaml`. O servidor MCP respondeu a `initialize`, `tools/list` e `ler_item` via stdio.

Cliente MCP apontando para o container:

```json
{ "mcpServers": { "normas": { "command": "docker",
  "args": ["run", "-i", "--rm", "-v", "/caminho/dados:/data:ro", "normas-rag", "serve"] } } }
```

## Desenvolvimento

O `pyproject.toml` e o `uv.lock` definem as dependências usadas no CI (as mesmas do cabeçalho dos scripts, mais `pytest` e `ruff`).

```bash
make setup      # uv sync --group dev
make lint       # ruff check + ruff format --check
make test       # pytest: autotestes, ingest, busca, item, caso sem resultado e eval
make eval-ci    # ingest + eval num acervo sintético, como no CI
make docker-build docker-test
```

Os testes não usam o acervo real. Em `tests/fixtures/` há 3 documentos **fictícios** (uma "norma" em duas edições e uma "lei"), convertidos em PDF na hora do teste. O CI (GitHub Actions) roda lint, formatação, testes e a avaliação nesse acervo sintético, depois faz o build da imagem Docker e um smoke test. Esse hit@5 sintético só confirma que o pipeline funciona e **não mede a qualidade** da busca no acervo real.

Variáveis de ambiente: `NORMAS_RAIZ` (pasta dos PDFs), `NORMAS_DB` (índice), `NORMAS_CATALOGO` (catálogo) e `NORMAS_PERGUNTAS` (conjunto de avaliação).

## Limitações

- **Avaliação:** 43 perguntas escritas com apoio de IA por quem conhece o corpus, num domínio restrito (construção civil, incêndio PR, BIM, leis de Toledo-PR). O vocabulário tende a ficar mais próximo da norma do que o de um usuário real, e há poucas perguntas por tipo. O acervo não é público, então os números não são reproduzíveis por terceiros (o código e as perguntas são).
- **Sem limiar de relevância:** perguntas fora do acervo recebem resultados de assunto vizinho (falso positivo 6/6).
- **A busca é só lexical (FTS5),** sem embeddings: sinônimos e paráfrases distantes podem não ser encontrados.
- PDFs escaneados: o `ingest` faz OCR automático com OCRmyPDF + Tesseract (por+eng) quando o `ocrmypdf` está instalado. A imagem Docker já traz os dois; fora dela, instale-os à parte. Cópias com OCR ficam em cache em `NORMAS_OCR`, que no container é `/data/ocr`. A qualidade depende da digitalização.
- A inferência de metadados depende de nomes de arquivo razoavelmente padronizados (o `acervo.py` ajuda nisso).

## Próximos passos

- Validar os sinônimos do domínio num conjunto novo de perguntas (o ganho medido está contaminado).
- Limiar semântico para declarar lacuna (o limiar lexical testado não funcionou).
- Busca híbrida (FTS5 + embeddings) com reranking.
