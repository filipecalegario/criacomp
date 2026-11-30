"""Gera `RELATORIO.md` a partir das tabelas em `results/tables/`, `BARREIRAS.md` e `DIARIO_REFORMULACAO.md`."""

from __future__ import annotations

import platform
import sys
from datetime import datetime, timezone
from importlib.metadata import version as pkg_version
from pathlib import Path

import pandas as pd

from config import (
    BASE_DIR,
    CONCORRENCIA_WORKERS,
    JEV_ALIAS_MODEL,
    MODELS,
    PRICING_REFERENCE_DATE,
    REPETICOES_BASE,
    SEED,
    TABLES_DIR,
    WARMUP_CALLS_PER_CONDITION,
)
from metrics_cost_latency import fmt_sig, save_table


def read_csv_if_exists(stem: str) -> pd.DataFrame | None:
    p = TABLES_DIR / f"{stem}.csv"
    if not p.exists():
        return None
    return pd.read_csv(p)


def read_md_if_exists(stem: str) -> str:
    p = TABLES_DIR / f"{stem}.md"
    if not p.exists():
        return "_Tabela não gerada._"
    return p.read_text(encoding="utf-8").strip()


def build_summary_table() -> tuple[pd.DataFrame, str]:
    """Monta tabela única: latência (mediana/p95), custo por 1.000 decisões e concordância."""
    lat = read_csv_if_exists("latencia_por_condicao")
    cost = read_csv_if_exists("custo_por_condicao")
    agree = read_csv_if_exists("qualidade_concordancia")
    pilot_cl = read_csv_if_exists("piloto_custo_latencia_ABC")
    pilot_q = read_csv_if_exists("piloto_qualidade_ABC")

    rows = []
    # Condições presentes em escala completa
    full_conds = set(lat["condicao"].unique()) if lat is not None else set()
    for cond in ("A", "B", "C"):
        if cond in full_conds and lat is not None and cost is not None and agree is not None:
            l_seq = lat[(lat["condicao"] == cond) & (lat["modo_execucao"] == "sequencial")]
            l_row = l_seq.iloc[0] if not l_seq.empty else lat[lat["condicao"] == cond].iloc[0]
            c_row = cost[cost["condicao"] == cond].iloc[0]
            a_sub = agree[agree["condicao"] == cond]
            acc_choice = a_sub[a_sub["primitivo"] == "choice"]["acuracia_voto_majoritario"]
            acc_score = a_sub[a_sub["primitivo"] == "score"]["acuracia_voto_majoritario"]
            acc_score_t1 = a_sub[a_sub["primitivo"] == "score"]["acuracia_tol1_voto_maj"]
            acc_noul = a_sub[a_sub["primitivo"] == "noul"]["acuracia_voto_majoritario"]
            rows.append(
                {
                    "condicao": cond,
                    "modelo": MODELS[cond].model_id,
                    "escopo": "escala_completa (82 itens)",
                    "n": int(l_row["n"]),
                    "lat_mediana_s": float(l_row["mediana_s"]),
                    "lat_p95_s": float(l_row["p95_s"]),
                    "custo_por_1k_usd": float(c_row["custo_medido_por_1k_usd"]),
                    "acc_choice": float(acc_choice.iloc[0]) if not acc_choice.empty else float("nan"),
                    "acc_score_exata": float(acc_score.iloc[0]) if not acc_score.empty else float("nan"),
                    "acc_score_tol1": float(acc_score_t1.iloc[0]) if not acc_score_t1.empty else float("nan"),
                    "acc_noul": float(acc_noul.iloc[0]) if not acc_noul.empty else float("nan"),
                }
            )
        elif pilot_cl is not None and pilot_q is not None and cond in set(pilot_cl["condicao"].unique()):
            p_row = pilot_cl[pilot_cl["condicao"] == cond].iloc[0]
            q_sub = pilot_q[pilot_q["condicao"] == cond]
            acc_choice = q_sub[q_sub["primitivo"] == "choice"]["acuracia_media"]
            acc_score = q_sub[q_sub["primitivo"] == "score"]["acuracia_media"]
            acc_score_t1 = q_sub[q_sub["primitivo"] == "score"]["acuracia_tol1_media"]
            acc_noul = q_sub[q_sub["primitivo"] == "noul"]["acuracia_media"]
            rows.append(
                {
                    "condicao": cond,
                    "modelo": MODELS[cond].model_id,
                    "escopo": "piloto_apenas (5 itens)",
                    "n": int(p_row["n"]),
                    "lat_mediana_s": float(p_row["mediana_s"]),
                    "lat_p95_s": float(p_row["p95_s"]),
                    "custo_por_1k_usd": float(p_row["custo_medido_por_1k_usd"]),
                    "acc_choice": float(acc_choice.iloc[0]) if not acc_choice.empty else float("nan"),
                    "acc_score_exata": float(acc_score.iloc[0]) if not acc_score.empty else float("nan"),
                    "acc_score_tol1": float(acc_score_t1.iloc[0]) if not acc_score_t1.empty else float("nan"),
                    "acc_noul": float(acc_noul.iloc[0]) if not acc_noul.empty else float("nan"),
                }
            )

    summary_df = pd.DataFrame(rows)
    save_table(summary_df, "resumo_comparativo")
    return summary_df, read_md_if_exists("resumo_comparativo")


def build_confidence_paragraph() -> str:
    """Resume os resultados de calibração, AUROC e dificuldade humana."""
    auroc = read_csv_if_exists("qualidade_auroc")
    hb = read_csv_if_exists("qualidade_hesitei_fronteira")
    pilot_q = read_csv_if_exists("piloto_qualidade_ABC")

    if auroc is None or auroc.empty:
        return "Dados insuficientes para avaliar a calibração da confiança."

    a_rows = auroc[auroc["condicao"] == "A"]
    bullets = []
    for _, r in a_rows.iterrows():
        bullets.append(
            f"- **{r['primitivo']} ({r['criterio_acerto']}):** AUROC = `{r['auroc']}`, "
            f"confiança média `{fmt_sig(r['conf_media_acertos'])}` nos acertos vs. "
            f"`{fmt_sig(r['conf_media_erros'])}` nos erros "
            f"(diferença de `{fmt_sig(r['diff_conf_acertos_menos_erros'])}`, `n = {int(r['n'])}`)."
        )
    auroc_block = "\n".join(bullets)

    hb_text = ""
    if hb is not None and not hb.empty:
        h_all = hb[(hb["condicao"] == "A") & (hb["primitivo"] == "TODOS")]
        h0 = h_all[h_all["grupo"] == "hesitei=0"]
        h1 = h_all[h_all["grupo"] == "hesitei=1"]
        f0 = h_all[h_all["grupo"] == "fronteira_proposital=0"]
        f1 = h_all[h_all["grupo"] == "fronteira_proposital=1"]
        if not h0.empty and not h1.empty and not f0.empty and not f1.empty:
            hb_text = (
                f"\n\nNo agregado dos três primitivos, a confiança média do Jev pouco variou "
                f"entre os itens em que houve hesitação na rotulagem (`hesitei=1`: "
                f"`{fmt_sig(h1.iloc[0]['confianca_media'])}`, `n={int(h1.iloc[0]['n'])}`) e os demais "
                f"(`hesitei=0`: `{fmt_sig(h0.iloc[0]['confianca_media'])}`, `n={int(h0.iloc[0]['n'])}`), "
                f"o mesmo ocorrendo nos casos de fronteira (`fronteira_proposital=1`: "
                f"`{fmt_sig(f1.iloc[0]['confianca_media'])}`, `n={int(f1.iloc[0]['n'])}` vs. "
                f"`fronteira_proposital=0`: `{fmt_sig(f0.iloc[0]['confianca_media'])}`, `n={int(f0.iloc[0]['n'])}`). "
                f"A queda de confiança nesses grupos aparece de forma clara apenas em `choice`."
            )

    bc_note = ""
    if not set(["B", "C"]).issubset(set(auroc["condicao"].unique())):
        if pilot_q is not None and not pilot_q.empty:
            b_conf = pilot_q[pilot_q["condicao"] == "B"]["confianca_media"].mean()
            c_conf = pilot_q[pilot_q["condicao"] == "C"]["confianca_media"].mean()
            bc_note = (
                f"\n\nA comparação direta com a confiança reportada por B (`openai/gpt-4.1-nano`, "
                f"média `{fmt_sig(b_conf)}` no piloto) e C (`openai/gpt-4.1`, média `{fmt_sig(c_conf)}` no piloto) "
                f"fica em aberto porque ambas rodaram apenas nos 5 itens iniciais (`n = 15` chamadas cada)."
            )
        else:
            bc_note = "\n\nNão houve execução em escala de B e C para comparação direta."

    return (
        "Na condição A (`typesafe/jev-1.13`, 82 itens × 3 repetições), a confiança separou "
        "acertos de erros em todos os primitivos, com sinal mais forte em `choice` e `noul`:\n\n"
        f"{auroc_block}{hb_text}{bc_note}"
    )


def extract_section_markdown(path: Path) -> str:
    if not path.exists():
        return "_Arquivo não encontrado._"
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    shifted = [("#" + ln if ln.startswith("## ") else ln) for ln in lines]
    return "\n".join(shifted).strip()


def get_library_versions() -> dict[str, str]:
    pkgs = ["requests", "openai", "python-dotenv", "pandas", "numpy", "matplotlib", "scikit-learn"]
    out = {}
    for p in pkgs:
        try:
            out[p] = pkg_version(p)
        except Exception:
            out[p] = "desconhecida"
    return out


def main() -> int:
    _, summary_md = build_summary_table()
    lat_cond_md = read_md_if_exists("latencia_por_condicao")
    lat_prim_md = read_md_if_exists("latencia_por_primitivo")
    tp_md = read_md_if_exists("throughput_concorrente")
    cost_cond_md = read_md_if_exists("custo_por_condicao")
    cost_prim_md = read_md_if_exists("custo_por_primitivo")
    saldo_md = read_md_if_exists("conferencia_saldo")
    cal_md = read_md_if_exists("qualidade_calibracao")
    auroc_md = read_md_if_exists("qualidade_auroc")
    hb_md = read_md_if_exists("qualidade_hesitei_fronteira")
    stab_md = read_md_if_exists("qualidade_estabilidade")
    pos_md = read_md_if_exists("variacao_ordem_choice")
    noul_md = read_md_if_exists("variacao_limiar_noul")
    sc_md = read_md_if_exists("variacao_granularidade_score")
    alias_md = read_md_if_exists("variacao_alias_latest")
    ia_md = read_md_if_exists("qualidade_inter_rotuladores")

    conf_para = build_confidence_paragraph()
    barreiras_body = extract_section_markdown(BASE_DIR / "BARREIRAS.md")
    diario_body = extract_section_markdown(BASE_DIR / "DIARIO_REFORMULACAO.md")

    libs = get_library_versions()
    libs_str = ", ".join(f"`{k}=={v}`" for k, v in libs.items())
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    report = f"""# Relatório do Experimento: Jev vs. LLMs (CriaComp News)

Gerado por `src/report.py` em **{now_utc}** a partir das tabelas de `src/metrics_cost_latency.py` e `src/metrics_quality.py`.

---

## 1. Resumo comparativo (latência, custo e concordância)

{summary_md}

> **Escopo:** a condição **A** (`typesafe/jev-1.13`) rodou nos 82 itens completos (3 repetições sequenciais, 1 concorrente com {CONCORRENCIA_WORKERS} workers, variações e checagem do alias `{JEV_ALIAS_MODEL}`). Por limite de crédito na conta (ver seção 5), **B** (`openai/gpt-4.1-nano`) e **C** (`openai/gpt-4.1`) ficaram restritas ao smoke test e ao piloto de 5 itens (`n = 15` chamadas por condição).

### Latência detalhada (sem aquecimento nem erros)

**Por condição e modo de execução:**

{lat_cond_md}

**Por condição, primitivo e modo de execução:**

{lat_prim_md}

**Throughput no modo concorrente:**

{tp_md}

![Distribuição de latência por condição](results/figures/latencia.png)

![Comparativo custo × latência no piloto (A vs. B vs. C)](results/figures/custo_latencia_piloto_ABC.png)

### Custo e conferência de saldo

**Por condição (preços consultados em {PRICING_REFERENCE_DATE}):**

{cost_cond_md}

**Por condição e primitivo:**

{cost_prim_md}

**Conferência da soma por chamada com o uso acumulado na chave (`src/saldo.py`):**

{saldo_md}

---

## 2. Calibração da confiança

![Gráfico de calibração da confiança](results/figures/calibracao.png)

**Calibração por faixa de confiança (condição A em escala completa; faixas com `n < 10` sinalizadas):**

{cal_md}

**AUROC e separação entre acertos e erros:**

{auroc_md}

**Cruzamento com `hesitei` e `fronteira_proposital`:**

{hb_md}

**Estabilidade entre as 3 repetições:**

{stab_md}

### Variações

**Viés de posição no Choice (3 permutações fixas, subconjunto de 20 itens):**

{pos_md}

**Curva de limiar do Noul (acertos × descartes sobre `max(p, 1 - p)`):**

![Curva de limiar do Noul](results/figures/limiar_noul.png)

{noul_md}

**Granularidade do Score (3 vs. 5 níveis no mesmo subconjunto de 20 itens):**

{sc_md}

**Checagem do alias `{JEV_ALIAS_MODEL}` vs. `typesafe/jev-1.13`:**

{alias_md}

**Concordância entre rotuladores (`rotulador2_*`):**

{ia_md}

---

## 3. A confiança significa alguma coisa?

{conf_para}

---

## 4. Reformulações das perguntas

{diario_body}

---

## 5. Barreiras e restrições

{barreiras_body}

---

## 6. Limitações

- **Tamanho da amostra por faixa:** com 82 itens no corpus, algumas faixas de confiança têm `n < 10`, reduzindo a precisão da taxa de acerto nesses recortes.
- **Execução parcial de B e C:** os dados de `openai/gpt-4.1-nano` e `openai/gpt-4.1` vêm apenas do piloto (`5` itens / `15` chamadas por condição), o que impede comparação estatística conclusiva de qualidade e calibração contra o Jev.
- **Rotulador único:** as colunas `rotulador2_*` não foram preenchidas (`n = 0`), sem teto de concordância inter-rotuladores (kappa de Cohen) para contextualizar itens ambíguos.
- **Overhead de rede e proxy:** todas as chamadas passaram pelo OpenRouter (`https://openrouter.ai/api/alpha/decisions`), então a latência medida no cliente inclui rede e roteamento do OpenRouter.
- **Deriva de alias:** o experimento principal fixou `typesafe/jev-1.13`; o alias `~typesafe/jev-latest` já resolvia para `typesafe/jev-1.14-20261014` no dia da execução e pode mudar em execuções futuras.

---

## 7. Reprodutibilidade

- **Gerado em:** {now_utc}
- **Ambiente:** Python `{sys.version.split()[0]}` em `{platform.system()} {platform.release()}`
- **Bibliotecas:** {libs_str}
- **Parâmetros:** `SEED = {SEED}`, `WARMUP_CALLS_PER_CONDITION = {WARMUP_CALLS_PER_CONDITION}`, `REPETICOES_BASE = {REPETICOES_BASE}`, `CONCORRENCIA_WORKERS = {CONCORRENCIA_WORKERS}`, preços consultados em `{PRICING_REFERENCE_DATE}`
- **Modelos:** A = `{MODELS['A'].model_id}` (alias checado: `{JEV_ALIAS_MODEL}`), B = `{MODELS['B'].model_id}`, C = `{MODELS['C'].model_id}`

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
python src/run_experiment.py --mode full --conditions A --workers {CONCORRENCIA_WORKERS} --reps-seq {REPETICOES_BASE} --reps-conc 1
python src/saldo.py --momento depois_escala_A

# Métricas, gráficos e relatório
python src/metrics_cost_latency.py
python src/metrics_quality.py
python src/report.py
```
"""

    out_path = BASE_DIR / "RELATORIO.md"
    out_path.write_text(report, encoding="utf-8")
    print("Relatório gerado em:", out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
