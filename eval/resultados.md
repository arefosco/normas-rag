# Avaliação ampliada: resultados

Execução única em 17/12/2026, sem ajuste no índice nem na busca. A busca foi rodada pela primeira vez sobre este conjunto já na medição.

- Índice: acervo real construído no container Docker (263 PDFs indexados, 27.637 trechos).
- Busca: `normas.buscar` sem filtro de disciplina, top 10.
- Comando: `NORMAS_DB=… python eval/avaliar.py --saida eval/resultado_bruto.json`. A saída bruta está em [`resultado_bruto.json`](resultado_bruto.json).

## Conjunto

| Tipo | Perguntas | O que testa |
|---|---|---|
| direta | 10 | cita a norma e o assunto do item |
| parafrase | 15 | linguagem de obra, sem citar a norma ("concreto por fora do aço") |
| sinonimo_sigla | 8 | siglas (VUP, TRRF, EIR, PIR, CA, CAA, SVVIE, RACI) |
| multi_norma | 4 | o assunto aparece em mais de uma norma; qualquer item listado conta como acerto |
| sem_resposta | 6 | nenhum item do acervo responde (mede falso positivo) |
| **Total** | **43** | 37 respondíveis + 6 sem resposta |

As 8 perguntas originais (`perguntas.yaml`) ficaram intactas como conjunto histórico. No mesmo índice, elas dão hit@5 = 8/8.

## Métricas (37 respondíveis)

| Métrica | Valor |
|---|---|
| hit@1 | 23/37 (62%) |
| hit@3 | 29/37 (78%) |
| hit@5 | **31/37 (84%)** |
| hit@10 | 34/37 (92%) |
| MRR@10 | 0,716 |
| Falso positivo (6 sem resposta) | **6/6 (100%)** |

hit@5 por tipo: direta 10/10 · sinônimo/sigla 8/8 · multi-norma 3/4 · paráfrase 10/15.

## Falhas e motivo

| ID | Pergunta | Esperado | Posição | Motivo |
|---|---|---|---|---|
| P02 | quantos centímetros de concreto devem ficar por fora do aço para proteger a armadura | NBR 6118 7.4.7 | fora do top 10 | **Vocabulário:** a pergunta não usa "cobrimento". A busca lexical não liga "concreto por fora do aço" a esse termo técnico. |
| P07 | quanto tempo tenho para começar a obra antes do projeto aprovado perder a validade em Toledo | Zoneamento Toledo Art. 13 | 8 | **Ambiguidade entre leis:** os artigos do Código de Obras sobre licença e revalidação (Art. 8, Art. 25) usam as mesmas palavras e ficam acima. A resposta exata (2 anos) está no Zoneamento. |
| P10 | a válvula de descarga do vaso pode causar golpe de aríete de até quanto de pressão | NBR 15575-6 7.2.1 | fora do top 10 | **Vocabulário:** a norma diz "sobrepressão", não "golpe de aríete". A NBR 5626 (água fria) domina pelas palavras "válvula" e "descarga". |
| P11 | parede entre dois apartamentos precisa resistir ao fogo por quanto tempo | NPT 008 5.4.4 | fora do top 10 | **Vocabulário:** a norma diz "paredes divisórias entre unidades autônomas" e "TRRF". "Apartamentos" e "resistir ao fogo" não casam. |
| P14 | o solo afunda quando fica molhado: qual ensaio de laboratório pedir | NBR 6122 4.6.6 | 8 | **Vizinhança:** a busca acerta a seção (4.6, ensaios de laboratório), mas os itens irmãos (4.6.7, 4.6.2…) ficam acima. A palavra "colapso" não está na pergunta. |
| M02 | inclinação máxima de rampa acessível e de rampa de saída de emergência | NBR 9050 6.6.2.1 ou NPT 011 5.6 | 8 | **Diluição:** a consulta vira um OR de muitos termos comuns ("rampa", "saída", "emergência"). Definições e itens da NPT 012 com alta frequência desses termos ficam acima. |

### Falso positivo: 6/6

A busca monta a consulta FTS5 como **OR** de todos os termos e não tem limiar de relevância. Por isso **sempre** devolve algo quando qualquer palavra existe no acervo. Nas 6 perguntas sem resposta, ela devolveu 10 resultados de assunto vizinho:

| ID | Pergunta | 1º resultado |
|---|---|---|
| N01 | tirolesa em parque de aventura | Plano diretor Toledo Art. 155 |
| N02 | pavimento flexível de rodovia pelo método do DNIT | livro de pavimentação asfáltica |
| N03 | salva-vidas em piscina de clube | NBR 12721 |
| N04 | aerogerador de pequeno porte | NPT 028 Parte 3 |
| N05 | umidade máxima dos grãos em silo | NPT 027 Parte 1 4.46. Fala de silos (incêndio), mas não fixa umidade dos grãos; o item mais próximo é a definição de "secador" (4.51). |
| N06 | cura de piso de resina epóxi | livro de patologia de estruturas de concreto |

A regra do servidor MCP ("sem resultado → declarar lacuna") **nunca é acionada** nesses casos. Quem garante que nada seja citado sem cobertura é o agente, que precisa ler o trecho antes de citar. A busca sozinha não garante isso. É a limitação mais importante encontrada.

## Leitura

- A busca funciona bem quando a pergunta usa os termos da norma (diretas e siglas: 18/18 no top 5).
- Ela cai com a linguagem de obra (paráfrases: 10/15). O problema é a distância de vocabulário, que é o esperado numa busca só lexical.
- O 8/8 do conjunto original era otimista: aquelas perguntas foram geradas a partir dos títulos dos itens.

## Melhorias propostas (não aplicadas e não medidas)

Cada uma deve ser medida contra **este mesmo conjunto**, com antes e depois, num commit separado:

1. **Limiar de relevância ou consulta AND parcial:** exigir que uma fração mínima dos termos case, ou cortar pelo escore bm25. Alvo: reduzir o falso positivo sem perder hit@5.
2. **Dicionário de sinônimos do domínio** ("golpe de aríete" → sobrepressão, "apartamento" → unidade autônoma, "concreto por fora do aço" → cobrimento). Alvo: as paráfrases.
3. **Busca híbrida** (FTS5 + embeddings) com reranking. Alvo: paráfrases e falso positivo, usando o escore semântico como limiar.

## Revisão humana (pendente)

Amostra de 10 perguntas para o André revisar antes de publicar. Para cada uma, conferir se a pergunta é realista e se o item esperado é mesmo a melhor resposta:

| ID | Tipo | Pergunta | Esperado | Revisado |
|---|---|---|---|---|
| D02 | direta | NBR 6118 cobrimento nominal e tolerância de execução | NBR 6118 7.4.7 | [ ] |
| D07 | direta | Código de Obras de Toledo prazo para apresentar defesa contra a autuação | Código de Obras Art. 196 | [ ] |
| P03 | paráfrase | posso colocar arame farpado em cima do muro de casa em Toledo | Código de Obras Art. 46 | [ ] |
| P07 | paráfrase | prazo para começar a obra antes do projeto aprovado perder a validade | Zoneamento Art. 13 | [ ] |
| P13 | paráfrase | o que precisa estar funcionando para a obra ser considerada concluída | Código de Obras Art. 31 | [ ] |
| S05 | sigla | CA do lote em Toledo | Zoneamento Art. 63 | [ ] |
| S08 | sigla | matriz RACI de responsabilidades na entrega das informações BIM | NBR ISO 19650-1 10.3 | [ ] |
| M01 | multi-norma | altura dos corrimãos em rampas e escadas | NBR 9050 6.9.3.2 ou NPT 011 5.8.2 | [ ] |
| M03 | multi-norma | extintores: capacidade extintora e posicionamento | NBR 15575-6 8.2.1 ou NPT 021 5.1 | [ ] |
| N05 | sem resposta | umidade máxima dos grãos para armazenagem em silo | — (confirmar que o acervo não responde) | [ ] |

## Limitações desta avaliação

- As perguntas foram escritas por quem conhece o corpus, a partir da leitura direta dos itens no banco, sem passar pela busca. Ainda assim, o vocabulário tende a ficar mais próximo da norma do que o de um usuário real.
- O domínio é restrito: normas de construção civil, prevenção de incêndio (PR), BIM e legislação de Toledo-PR.
- São 43 perguntas, poucas por tipo (multi-norma tem só 4). As porcentagens por tipo têm margem grande.
- O acerto é medido no nível do item. Um subitem do item esperado conta como acerto; um item "irmão" que também responderia não conta.
- O acervo real não é público (direitos autorais), então o resultado não é reproduzível por terceiros. O código e as perguntas são.
