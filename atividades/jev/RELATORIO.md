# Relatório do Experimento: Jev vs. LLMs (CriaComp News)

Gerado por `src/report.py` em **2026-11-30 23:12 UTC** a partir das tabelas de `src/metrics_cost_latency.py` e `src/metrics_quality.py`.

---

## 1. Resumo comparativo (latência, custo e concordância)

| condicao | modelo | escopo | n | lat_mediana_s | lat_p95_s | custo_por_1k_usd | acc_choice | acc_score_exata | acc_score_tol1 | acc_noul |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | typesafe/jev-1.13 | escala_completa (82 itens) | 828 | 0.511 | 0.613 | 0.0294 | 0.866 | 0.598 | 0.951 | 0.878 |
| B | openai/gpt-4.1-nano | piloto_apenas (5 itens) | 15 | 1.42 | 2.15 | 0.0633 | 0.8 | 0.2 | 0.8 | 0.4 |
| C | openai/gpt-4.1 | piloto_apenas (5 itens) | 15 | 1.4 | 1.84 | 1.29 | 1 | 0.6 | 1 | 1 |

> **Escopo:** a condição **A** (`typesafe/jev-1.13`) rodou nos 82 itens completos (3 repetições sequenciais, 1 concorrente com 4 workers, variações e checagem do alias `~typesafe/jev-latest`). Por limite de crédito na conta (ver seção 5), **B** (`openai/gpt-4.1-nano`) e **C** (`openai/gpt-4.1`) ficaram restritas ao smoke test e ao piloto de 5 itens (`n = 15` chamadas por condição).

### Latência detalhada (sem aquecimento nem erros)

**Por condição e modo de execução:**

| condicao | modelo | modo_execucao | n | erros | media_s | mediana_s | p95_s | p99_s | min_s | max_s | dp_s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | typesafe/jev-1.13 | concorrente | 246 | 0 | 0.55 | 0.506 | 1.16 | 1.62 | 0.416 | 1.74 | 0.222 |
| A | typesafe/jev-1.13 | sequencial | 828 | 0 | 0.524 | 0.511 | 0.613 | 1.23 | 0.416 | 2.15 | 0.136 |

**Por condição, primitivo e modo de execução:**

| condicao | primitivo | modo_execucao | n | erros | media_s | mediana_s | p95_s | p99_s | min_s | max_s | dp_s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | choice | concorrente | 82 | 0 | 0.561 | 0.507 | 1.17 | 1.58 | 0.424 | 1.63 | 0.25 |
| A | choice | sequencial | 316 | 0 | 0.528 | 0.511 | 0.613 | 1.4 | 0.418 | 1.66 | 0.14 |
| A | noul | concorrente | 82 | 0 | 0.564 | 0.507 | 1.19 | 1.69 | 0.416 | 1.74 | 0.237 |
| A | noul | sequencial | 246 | 0 | 0.527 | 0.511 | 0.613 | 1.18 | 0.425 | 2.15 | 0.142 |
| A | score | concorrente | 82 | 0 | 0.524 | 0.488 | 0.611 | 1.28 | 0.426 | 1.62 | 0.17 |
| A | score | sequencial | 246 | 0 | 0.518 | 0.511 | 0.597 | 1.09 | 0.416 | 1.74 | 0.129 |
| A | score3 | sequencial | 20 | 0 | 0.496 | 0.511 | 0.552 | 0.559 | 0.431 | 0.561 | 0.0362 |

**Throughput no modo concorrente:**

| condicao | modelo | workers | n | erros | tempo_parede_s | throughput_dec_s |
| --- | --- | --- | --- | --- | --- | --- |
| A | typesafe/jev-1.13 | 4 | 251 | 0 | 33.9 | 7.4 |

![Distribuição de latência por condição](results/figures/latencia.png)

![Comparativo custo × latência no piloto (A vs. B vs. C)](results/figures/custo_latencia_piloto_ABC.png)

### Custo e conferência de saldo

**Por condição (preços consultados em 2026-11-30):**

| condicao | modelo | n | tokens_in_medio | tokens_out_medio | custo_medido_total_usd | custo_estimado_total_usd | divergencia_pct | custo_medido_por_1k_usd | custo_estimado_por_1k_usd | data_tabela_precos |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | typesafe/jev-1.13 | 1084 | 699 | 41.1 | 0.0318 | 0.0318 | 0 | 0.0294 | 0.0294 | 2026-11-30 |

**Por condição e primitivo:**

| condicao | primitivo | n | tokens_in_medio | tokens_out_medio | custo_medido_por_1k_usd | custo_estimado_por_1k_usd | custo_medido_total_usd |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | choice | 402 | 782 | 78.7 | 0.0328 | 0.0328 | 0.0132 |
| A | noul | 330 | 588 | 21 | 0.0247 | 0.0247 | 0.00815 |
| A | score | 332 | 714 | 17 | 0.03 | 0.03 | 0.00996 |
| A | score3 | 20 | 636 | 18 | 0.0267 | 0.0267 | 0.000534 |

**Conferência da soma por chamada com o uso acumulado na chave (`src/saldo.py`):**

| n | soma_custos_chamadas_usd | leitura_antes_usd | leitura_depois_usd | variacao_saldo_usd | divergencia_pct | fonte_saldo |
| --- | --- | --- | --- | --- | --- | --- |
| 1129 | 0.0525 | 0.00156 | 0.0541 | 0.0525 | 0 | GET /api/v1/key (usage) |

---

## 2. Calibração da confiança

![Gráfico de calibração da confiança](results/figures/calibracao.png)

**Calibração por faixa de confiança (condição A em escala completa; faixas com `n < 10` sinalizadas):**

| condicao | primitivo | faixa_confianca | n | alerta_n_menor_10 | confianca_media | taxa_acerto | taxa_acerto_tol1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | choice | <0,5 | 6 | SIM (<10) | 0.368 | 0.5 | — |
| A | choice | 0,5-0,8 | 61 | nao | 0.669 | 0.689 | — |
| A | choice | >0,8 | 179 | nao | 0.974 | 0.939 | — |
| A | noul | <0,5 | 150 | nao | 0.276 | 0.8 | — |
| A | noul | 0,5-0,8 | 96 | nao | 0.624 | 1 | — |
| A | noul | >0,8 | 0 | SIM (<10) | — | — | — |
| A | score | <0,5 | 17 | nao | 0.419 | 0.294 | 0.824 |
| A | score | 0,5-0,8 | 130 | nao | 0.686 | 0.485 | 0.954 |
| A | score | >0,8 | 99 | nao | 0.866 | 0.778 | 0.97 |

**AUROC e separação entre acertos e erros:**

| condicao | primitivo | criterio_acerto | n | n_acertos | n_erros | auroc | conf_media_acertos | conf_media_erros | diff_conf_acertos_menos_erros |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | choice | exato | 246 | 213 | 33 | 0.834 | 0.912 | 0.699 | 0.212 |
| A | noul | exato | 246 | 216 | 30 | 0.805 | 0.438 | 0.221 | 0.218 |
| A | score | exato | 246 | 145 | 101 | 0.713 | 0.779 | 0.684 | 0.0943 |
| A | score | erro_ate_1 | 246 | 234 | 12 | 0.636 | 0.743 | 0.672 | 0.0709 |

**Cruzamento com `hesitei` e `fronteira_proposital`:**

| cruzamento | grupo | condicao | primitivo | n | confianca_media | taxa_acerto |
| --- | --- | --- | --- | --- | --- | --- |
| hesitei | hesitei=0 | A | choice | 186 | 0.902 | 0.903 |
| hesitei | hesitei=1 | A | choice | 60 | 0.824 | 0.75 |
| hesitei | hesitei=0 | A | noul | 186 | 0.392 | 0.855 |
| hesitei | hesitei=1 | A | noul | 60 | 0.474 | 0.95 |
| hesitei | hesitei=0 | A | score | 186 | 0.734 | 0.624 |
| hesitei | hesitei=1 | A | score | 60 | 0.76 | 0.483 |
| hesitei | hesitei=0 | A | TODOS | 558 | 0.676 | 0.794 |
| hesitei | hesitei=1 | A | TODOS | 180 | 0.686 | 0.728 |
| fronteira_proposital | fronteira_proposital=0 | A | choice | 204 | 0.896 | 0.897 |
| fronteira_proposital | fronteira_proposital=1 | A | choice | 42 | 0.824 | 0.714 |
| fronteira_proposital | fronteira_proposital=0 | A | noul | 204 | 0.384 | 0.868 |
| fronteira_proposital | fronteira_proposital=1 | A | noul | 42 | 0.548 | 0.929 |
| fronteira_proposital | fronteira_proposital=0 | A | score | 204 | 0.737 | 0.578 |
| fronteira_proposital | fronteira_proposital=1 | A | score | 42 | 0.755 | 0.643 |
| fronteira_proposital | fronteira_proposital=0 | A | TODOS | 612 | 0.672 | 0.781 |
| fronteira_proposital | fronteira_proposital=1 | A | TODOS | 126 | 0.709 | 0.762 |

**Estabilidade entre as 3 repetições:**

| condicao | primitivo | n | itens_que_mudam | fracao_mudanca | dp_medio_confianca |
| --- | --- | --- | --- | --- | --- |
| A | choice | 82 | 0 | 0 | 0.00941 |
| A | noul | 82 | 0 | 0 | 0.0125 |
| A | score | 82 | 2 | 0.0244 | 0.0104 |

### Variações

**Viés de posição no Choice (3 permutações fixas, subconjunto de 20 itens):**

| condicao | n | n_itens | pct_chamadas_mudam_vs_base | pct_itens_alguma_mudanca | acuracia_base_subset | acuracia_embaralhada |
| --- | --- | --- | --- | --- | --- | --- |
| A | 60 | 20 | 0 | 0 | 0.95 | 0.95 |

**Curva de limiar do Noul (acertos × descartes sobre `max(p, 1 - p)`):**

![Curva de limiar do Noul](results/figures/limiar_noul.png)

| condicao | corte_prob | n | n_mantidos | n_descartados | taxa_descarte | taxa_acerto_mantidos |
| --- | --- | --- | --- | --- | --- | --- |
| A | 0.5 | 246 | 246 | 0 | 0 | 0.878 |
| A | 0.6 | 246 | 196 | 50 | 0.203 | 0.918 |
| A | 0.7 | 246 | 139 | 107 | 0.435 | 0.978 |
| A | 0.8 | 246 | 67 | 179 | 0.728 | 1 |
| A | 0.9 | 246 | 0 | 246 | 1 | — |

**Granularidade do Score (3 vs. 5 níveis no mesmo subconjunto de 20 itens):**

| condicao | escala | n | acuracia_exata | acuracia_tol1 | confianca_media |
| --- | --- | --- | --- | --- | --- |
| A | score_5_niveis (0-4) | 20 | 0.5 | 1 | 0.736 |
| A | score_3_niveis (0-2) | 20 | 0.75 | 1 | 0.625 |

**Checagem do alias `~typesafe/jev-latest` vs. `typesafe/jev-1.13`:**

| n | modelo_solicitado | modelos_retornados_alias | modelos_retornados_fixo | mesmo_snapshot | taxa_concordancia_decisao | acuracia_alias | acuracia_fixo_mesmo_subset |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | ~typesafe/jev-latest | typesafe/jev-1.14-20261014 | typesafe/jev-1.13-20260917 | False | 1 | 0.9 | 0.9 |

**Concordância entre rotuladores (`rotulador2_*`):**

| primitivo | n | acordo_simples | kappa_cohen |
| --- | --- | --- | --- |
| choice | 0 | — | nao_preenchido |
| score5 | 0 | — | nao_preenchido |
| score3 | 0 | — | nao_preenchido |
| noul | 0 | — | nao_preenchido |

---

## 3. A confiança significa alguma coisa?

Na condição A (`typesafe/jev-1.13`, 82 itens × 3 repetições), a confiança separou acertos de erros em todos os primitivos, com sinal mais forte em `choice` e `noul`:

- **choice (exato):** AUROC = `0.834`, confiança média `0.912` nos acertos vs. `0.699` nos erros (diferença de `0.212`, `n = 246`).
- **noul (exato):** AUROC = `0.805`, confiança média `0.438` nos acertos vs. `0.221` nos erros (diferença de `0.218`, `n = 246`).
- **score (exato):** AUROC = `0.713`, confiança média `0.779` nos acertos vs. `0.684` nos erros (diferença de `0.0943`, `n = 246`).
- **score (erro_ate_1):** AUROC = `0.636`, confiança média `0.743` nos acertos vs. `0.672` nos erros (diferença de `0.0709`, `n = 246`).

No agregado dos três primitivos, a confiança média do Jev pouco variou entre os itens em que houve hesitação na rotulagem (`hesitei=1`: `0.686`, `n=180`) e os demais (`hesitei=0`: `0.676`, `n=558`), o mesmo ocorrendo nos casos de fronteira (`fronteira_proposital=1`: `0.709`, `n=126` vs. `fronteira_proposital=0`: `0.672`, `n=612`). A queda de confiança nesses grupos aparece de forma clara apenas em `choice`.

A comparação direta com a confiança reportada por B (`openai/gpt-4.1-nano`, média `0.717` no piloto) e C (`openai/gpt-4.1`, média `0.913` no piloto) fica em aberto porque ambas rodaram apenas nos 5 itens iniciais (`n = 15` chamadas cada).

---

## 4. Reformulações das perguntas

Registro dos ajustes feitos ao traduzir a triagem do **CriaComp News** para os primitivos tipados (`Choice`, `Score`, `Noul`), junto aos principais padrões de erro observados nos resultados do Jev (`typesafe/jev-1.13`).

As três definições abaixo foram fechadas em `src/config.py` antes da execução das chamadas, preservando os domínios do gabarito manual. Como B e C rodaram apenas no piloto por limite de crédito, o diagnóstico em escala cobre somente a condição A.

### 1. `Choice` — separação de fronteiras entre categorias

- **Antes:** cinco rótulos curtos sem descrição (`geracao_texto`, `geracao_imagem_musica`, `avaliacao_criatividade`, `etica_direito_autoral`, `outro`).
- **Depois:** inclusão de definições exclusivas em `CHOICE_CRITERIA` (`src/config.py`): código e prompts entram em `geracao_texto`; vídeo, voz e áudio em `geracao_imagem_musica`; benchmarks e originalidade em `avaliacao_criatividade`; privacidade, segurança, trabalho e marcas d'água em `etica_direito_autoral`; hardware, negócios, saúde, robótica e agentes gerais em `outro`.
- **Motivo:** a API de `Choice` do Jev envia nome e descrição de cada opção juntos; sem descrições claras, temas híbridos (como vídeo generativo ou agentes de código) ficam ambíguos.
- **Erros remanescentes (Jev, rep. 1, 11 erros em 82 itens):** a troca mais frequente foi `avaliacao_criatividade` classificada como `geracao_imagem_musica` (3 casos, como `item_030` *"AI Video Model Comparison: Text to Video (9 Models)"* e `item_039` *"Will.i.am vê IA como chance de resgatar o lado humano da música"*), indicando disputa entre modalidade de mídia e caráter avaliativo.

### 2. `Score` — âncoras textuais para 0–4 e 0–2

- **Antes:** escala numérica sem descrições ("relevância para a disciplina, 0 a 4" e "0 a 2").
- **Depois:** cada nível recebeu uma âncora ordenada em `SCORE5_CRITERIA` e `SCORE3_CRITERIA`, diferenciando irrelevante (`0`), menção corporativa/genérica (`1`), referência lateral (`2`), alinhamento direto com ferramentas/avaliação/ética da disciplina (`3`) e pauta central de aula (`4`).
- **Motivo:** o primitivo `Score` do Jev requer uma lista ordenada de critérios textuais para estimar a distribuição de probabilidades; sem âncoras, os níveis intermediários (`1`, `2`, `3`) se confundem.
- **Erros remanescentes:** nos 82 itens, o Jev obteve 59,8% de acerto exato em 5 níveis, mas **95,1%** dentro de ±1 nível (apenas 4 desvios acima de 1 nível, como `item_027` AlphaGenome e `item_079` Nvidia/Hugging Face). No subconjunto de 20 itens da variação de granularidade, reduzir de 5 para 3 níveis elevou a acurácia exata de **50% para 75%** (mantendo 100% em ±1), sugerindo que boa parte do erro em 5 níveis vem da proximidade entre níveis adjacentes.

### 3. `Noul` — critério de corte para "levar para a aula"

- **Antes:** pergunta binária aberta ("vale levar para a aula? sim/não").
- **Depois:** inclusão do contexto da disciplina IF866 (`TASK_CONTEXT`) e definições explícitas para `true` e `false` em `NOUL_CRITERIA`, associando `true` a ganchos concretos de discussão (ferramentas, workflows, avaliação ou impactos éticos/culturais) e `false` a notícias redundantes, corporativas demais ou distantes da ementa.
- **Motivo:** perguntas de valor sem critério explícito escondem julgamentos subjetivos difíceis de auditar.
- **Erros remanescentes:** todos os 10 erros na repetição 1 (6 falsos positivos em notícias genéricas/corporativas, como Coreia do Sul, Jony Ive/OpenAI e Stanford empregos; 4 falsos negativos) ocorreram na zona de baixa certeza (`0,33 ≤ p ≤ 0,72`, confiança `≤ 0,44`). A partir de `max(p, 1-p) ≥ 0,80`, o acerto chegou a **100%** (`n = 67`), mostrando que os desacordos coincidem com os casos em que o próprio modelo sinaliza incerteza.

---

## 5. Barreiras e restrições

Problemas técnicos, limites de acesso e restrições de orçamento encontrados durante o desenvolvimento e a execução do experimento.

| Data (UTC) | Fase | Categoria | Evidência / erro | Impacto | Solução adotada |
|---|---|---|---|---|---|
| 2026-11-30 | Levantamento | Catálogo da API | `GET https://openrouter.ai/api/v1/models` lista apenas `typesafe/jev-router` e omite `typesafe/jev-1.13` | Impediu consulta automática do preço de A via `/models` | Preço e especificações de `typesafe/jev-1.13` obtidos na página do modelo (`openrouter.ai/typesafe/jev-1.13`) e no tutorial oficial (`jev-tutorial.md`). |
| 2026-11-30 | Levantamento | Permissão de endpoint | `GET https://openrouter.ai/api/v1/credits` exige uma *Management API key* e recusa chaves comuns de inferência | Não foi possível consultar saldo total direto com `OPENROUTER_API_KEY` | `src/saldo.py` consulta `GET /api/v1/key` (que retorna `usage` com a chave comum), aceita `OPENROUTER_MANAGEMENT_KEY` se configurada e permite registro manual do painel. |
| 2026-11-30 | Smoke test | Pré-reserva de créditos (HTTP 402) | `APIStatusError (402): This request requires more credits, or fewer max_tokens. You requested up to 65536 tokens, but can only afford 5000.` | Falha inicial na condição C (`openai/gpt-4.1`) quando `max_tokens` não estava limitado | Definido `max_tokens=128` nas chamadas de B e C (a saída JSON usa ~30 tokens). |
| 2026-11-30 | Execução em escala | Orçamento da conta | Conta em `is_free_tier: true` com crédito limitado; rodar B e C nos 82 itens com repetições excederia o saldo disponível | Condições B (`openai/gpt-4.1-nano`) e C (`openai/gpt-4.1`) não rodaram em escala completa | Condição A (`typesafe/jev-1.13` + alias `~typesafe/jev-latest`) executada nos 82 itens completos; B e C mantidas apenas com o piloto de 5 itens (15 chamadas por condição) como referência. |

---

## 6. Limitações

- **Tamanho da amostra por faixa:** com 82 itens no corpus, algumas faixas de confiança têm `n < 10`, reduzindo a precisão da taxa de acerto nesses recortes.
- **Execução parcial de B e C:** os dados de `openai/gpt-4.1-nano` e `openai/gpt-4.1` vêm apenas do piloto (`5` itens / `15` chamadas por condição), o que impede comparação estatística conclusiva de qualidade e calibração contra o Jev.
- **Rotulador único:** as colunas `rotulador2_*` não foram preenchidas (`n = 0`), sem teto de concordância inter-rotuladores (kappa de Cohen) para contextualizar itens ambíguos.
- **Overhead de rede e proxy:** todas as chamadas passaram pelo OpenRouter (`https://openrouter.ai/api/alpha/decisions`), então a latência medida no cliente inclui rede e roteamento do OpenRouter.
- **Deriva de alias:** o experimento principal fixou `typesafe/jev-1.13`; o alias `~typesafe/jev-latest` já resolvia para `typesafe/jev-1.14-20261014` no dia da execução e pode mudar em execuções futuras.

---

## 7. Reprodutibilidade

- **Gerado em:** 2026-11-30 23:12 UTC
- **Ambiente:** Python `3.12.3` em `Linux 7.0.0-43-generic`
- **Bibliotecas:** `requests==2.34.2`, `openai==3.60.0`, `python-dotenv==1.2.4`, `pandas==3.1.1`, `numpy==2.5.5`, `matplotlib==3.11.2`, `scikit-learn==1.9.1`
- **Parâmetros:** `SEED = 42`, `WARMUP_CALLS_PER_CONDITION = 5`, `REPETICOES_BASE = 3`, `CONCORRENCIA_WORKERS = 4`, preços consultados em `2026-11-30`
- **Modelos:** A = `typesafe/jev-1.13` (alias checado: `~typesafe/jev-latest`), B = `openai/gpt-4.1-nano`, C = `openai/gpt-4.1`

### Comandos

```bash
cd atividades/jev
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # preencher OPENROUTER_API_KEY

# Smoke test
python src/clients.py

# Piloto com 5 itens (A, B e C)
python src/saldo.py --momento antes_piloto
python src/run_experiment.py --mode pilot
python src/saldo.py --momento depois_piloto

# Execução completa da condição A
python src/saldo.py --momento antes_escala_A
python src/run_experiment.py --mode full --conditions A --workers 4 --reps-seq 3 --reps-conc 1
python src/saldo.py --momento depois_escala_A

# Métricas, gráficos e relatório
python src/metrics_cost_latency.py
python src/metrics_quality.py
python src/report.py
```
