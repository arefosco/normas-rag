# Normas RAG: busca em normas técnicas para agentes de IA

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
| Documentos indexados | 280 |
| Trechos (itens) indexados | 31.979 |
| hit@5 no conjunto de avaliação | **8/8 (100%)** |
| Autoteste de divisão em itens e inferência de metadados | ok |

> O conjunto de avaliação ainda é pequeno (8 perguntas). Veja as limitações.

## Como rodar

Requisitos: Python 3.11+ e [uv](https://docs.astral.sh/uv/). O `uv` instala as dependências declaradas no cabeçalho dos scripts.

```bash
export NORMAS_RAIZ="/caminho/para/pasta/de/normas"   # obrigatória para ingest e acervo.py
./normas.py teste                                     # autoteste (não precisa de acervo)
./normas.py ingest                                    # cria normas.db e catalogo.yaml
./normas.py buscar "critério de nega para estacas" -d estrutural
./normas.py item "NBR 6122" 7.4.2 --ano 2010
./normas.py eval                                      # hit@5 em perguntas.yaml
./normas.py serve                                     # servidor MCP (stdio)
```

Para usar o índice com um cliente MCP (por exemplo, Claude Code):

```json
{ "mcpServers": { "normas": { "command": "/caminho/normas-rag/normas.py", "args": ["serve"] } } }
```

Testado em dezembro de 2026: `teste`, `buscar`, `eval` e a mensagem de erro de `ingest` sem `NORMAS_RAIZ`.

## Limitações

- **A avaliação é pequena:** são só 8 perguntas, geradas a partir de títulos de itens. A meta é 50 a 100 perguntas reais de projetos. O 100% não deve ser lido como precisão geral.
- **A busca é só lexical (FTS5),** sem embeddings: sinônimos e paráfrases distantes podem não ser encontrados.
- PDFs escaneados precisam de OCR antes da ingestão, e a etapa de OCR não está neste repositório.
- A inferência de metadados depende de nomes de arquivo razoavelmente padronizados (o `acervo.py` ajuda nisso).

## Próximos passos

- Ampliar `perguntas.yaml` com perguntas reais e medir também o MRR.
- Busca híbrida (FTS5 + embeddings) com reranking.
- Incluir a etapa de OCR no pipeline.
