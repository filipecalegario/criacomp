"""Análise de qualidade, calibração da confiança, AUROC, estabilidade e variações.

Cruza `results/raw/*.jsonl` com `data/itens.csv` e `data/gabarito.csv`, gerando
tabelas (CSV + Markdown) em `results/tables/` e `results/figures/calibracao.png`.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score, roc_auc_score

from config import (
    FIGURES_DIR,
    GABARITO_CSV,
    ITENS_CSV,
    MODELS,
    RAW_DIR,
    TABLES_DIR,
)
from metrics_cost_latency import fmt_sig, save_table


def normalize_noul_label(val: Any) -> bool | None:
    if pd.isna(val):
        return None
    s = str(val).strip().lower()
    if s in ("sim", "1", "true", "s", "yes"):
        return True
    if s in ("nao", "não", "0", "false", "n", "no"):
        return False
    return None


def extract_noul_prob(row: pd.Series) -> float | None:
    """Extrai P(sim) do Noul no Jev; para B/C converte (bool, confianca) em P(sim)."""
    raw = row.get("resposta_bruta")
    if row["condicao"] == "A" and isinstance(raw, dict):
        ans = (raw.get("answers") or {}).get("noul") or {}
        if ans.get("noul") is not None:
            return float(ans["noul"])
    # Fallback para B/C usando decisao + confianca verbalizada
    dec = row.get("decisao")
    conf = row.get("confianca")
    if dec is not None and pd.notna(conf):
        c = float(conf)
        return c if bool(dec) else (1.0 - c)
    return None


def load_ground_truth() -> pd.DataFrame:
    itens = pd.read_csv(ITENS_CSV)
    gab = pd.read_csv(GABARITO_CSV)
    merged = itens.merge(gab, on="id", how="inner")
    merged["fronteira_proposital"] = merged["fronteira_proposital"].astype(int)
    merged["hesitei"] = pd.to_numeric(merged["hesitei"], errors="coerce").fillna(0).astype(int)
    merged["score5_humano"] = pd.to_numeric(merged["score5_humano"], errors="coerce")
    merged["score3_humano"] = pd.to_numeric(merged["score3_humano"], errors="coerce")
    merged["noul_bool_humano"] = merged["noul_humano"].map(normalize_noul_label)
    return merged


def load_jsonl_group(*, pilot: bool = False) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for path in sorted(RAW_DIR.glob("*.jsonl")):
        is_pilot = path.stem.endswith("_piloto")
        if pilot and not is_pilot:
            continue
        if not pilot and is_pilot:
            continue
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("tentativa_intermediaria", False):
                    continue
                rows.append(rec)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["tem_erro"] = df["erro"].notna() & (df["erro"].astype(str).str.strip() != "")
    df["aquecimento"] = df["aquecimento"].fillna(False).astype(bool)
    return df


def evaluate_row(row: pd.Series) -> tuple[bool | None, bool | None]:
    """Retorna (acerto_exato, acerto_tol1) comparando decisao com o gabarito."""
    prim = row["primitivo"]
    dec = row["decisao"]
    if dec is None or (isinstance(dec, float) and math.isnan(dec)):
        return None, None

    if prim == "choice":
        truth = str(row["choice_humano"]).strip()
        ok = str(dec).strip() == truth
        return ok, ok
    if prim == "score":
        truth = int(row["score5_humano"])
        pred = int(dec)
        return pred == truth, abs(pred - truth) <= 1
    if prim == "score3":
        truth = int(row["score3_humano"])
        pred = int(dec)
        return pred == truth, abs(pred - truth) <= 1
    if prim == "noul":
        truth = bool(row["noul_bool_humano"])
        pred = bool(dec)
        ok = pred == truth
        return ok, ok
    return None, None


def enrich_with_truth(df: pd.DataFrame, gt: pd.DataFrame) -> pd.DataFrame:
    ok = df[(~df["tem_erro"]) & (~df["aquecimento"])].copy()
    merged = ok.merge(gt, left_on="item_id", right_on="id", how="inner")
    exacts, tol1s = [], []
    for _, row in merged.iterrows():
        ex, t1 = evaluate_row(row)
        exacts.append(ex)
        tol1s.append(t1)
    merged["acerto"] = exacts
    merged["acerto_tol1"] = tol1s
    merged["confianca_num"] = pd.to_numeric(merged["confianca"], errors="coerce")
    return merged


def majority_vote(values: list[Any]) -> Any:
    counts = Counter(values)
    # Em caso de empate (ex.: 3 valores distintos), retorna o primeiro mais frequente em ordem determinística
    return counts.most_common(1)[0][0]


def compute_agreement_table(df_base: pd.DataFrame) -> pd.DataFrame:
    """Concordância com o gabarito (acurácia média das repetições e voto majoritário)."""
    rows = []
    for (cond, prim), g in df_base.groupby(["condicao", "primitivo"], sort=True):
        n_obs = int(len(g))
        n_itens = int(g["item_id"].nunique())
        acc_mean = float(g["acerto"].astype(float).mean())
        acc_tol1_mean = float(g["acerto_tol1"].astype(float).mean())

        # Voto majoritário por item
        maj_hits = []
        maj_tol1_hits = []
        for _, ig in g.groupby("item_id"):
            vote = majority_vote(list(ig["decisao"]))
            sample = ig.iloc[0].copy()
            sample["decisao"] = vote
            ex, t1 = evaluate_row(sample)
            maj_hits.append(bool(ex))
            maj_tol1_hits.append(bool(t1))

        rows.append(
            {
                "condicao": cond,
                "modelo": MODELS[cond].model_id,
                "primitivo": prim,
                "n": n_obs,
                "n_itens": n_itens,
                "acuracia_media": acc_mean,
                "acuracia_voto_majoritario": float(np.mean(maj_hits)),
                "acuracia_tol1_media": acc_tol1_mean if prim == "score" else np.nan,
                "acuracia_tol1_voto_maj": float(np.mean(maj_tol1_hits)) if prim == "score" else np.nan,
                "confianca_media": float(g["confianca_num"].mean()),
            }
        )
    return pd.DataFrame(rows)


def assign_conf_bin(c: float) -> str:
    if c < 0.5:
        return "<0,5"
    if c <= 0.8:
        return "0,5-0,8"
    return ">0,8"


def compute_calibration_table(df_base: pd.DataFrame) -> pd.DataFrame:
    """Calibração por faixas (<0,5; 0,5-0,8; >0,8), destacando faixas com n < 10."""
    df_c = df_base.dropna(subset=["confianca_num", "acerto"]).copy()
    df_c["faixa_confianca"] = df_c["confianca_num"].map(assign_conf_bin)
    bins_order = ["<0,5", "0,5-0,8", ">0,8"]

    rows = []
    for (cond, prim), g in df_c.groupby(["condicao", "primitivo"], sort=True):
        for b in bins_order:
            sub = g[g["faixa_confianca"] == b]
            n = int(len(sub))
            rows.append(
                {
                    "condicao": cond,
                    "primitivo": prim,
                    "faixa_confianca": b,
                    "n": n,
                    "alerta_n_menor_10": "SIM (<10)" if n < 10 else "nao",
                    "confianca_media": float(sub["confianca_num"].mean()) if n > 0 else np.nan,
                    "taxa_acerto": float(sub["acerto"].astype(float).mean()) if n > 0 else np.nan,
                    "taxa_acerto_tol1": (
                        float(sub["acerto_tol1"].astype(float).mean())
                        if (n > 0 and prim == "score")
                        else np.nan
                    ),
                }
            )
    return pd.DataFrame(rows)


def compute_auroc_table(df_base: pd.DataFrame) -> pd.DataFrame:
    """AUROC da confiança separando acertos de erros e diferença de confiança média."""
    rows = []
    for (cond, prim), g in df_base.groupby(["condicao", "primitivo"], sort=True):
        sub = g.dropna(subset=["confianca_num", "acerto"]).copy()
        criteria_list = [("exato", "acerto")]
        if prim == "score":
            criteria_list.append(("erro_ate_1", "acerto_tol1"))

        for crit_name, col in criteria_list:
            y = sub[col].astype(int).values
            s = sub["confianca_num"].astype(float).values
            n = int(len(y))
            n_acertos = int(y.sum())
            n_erros = int(n - n_acertos)
            conf_ac = float(s[y == 1].mean()) if n_acertos > 0 else np.nan
            conf_er = float(s[y == 0].mean()) if n_erros > 0 else np.nan
            diff = (conf_ac - conf_er) if (n_acertos > 0 and n_erros > 0) else np.nan
            if n_acertos == 0 or n_erros == 0:
                auroc_val = "indefinido (apenas uma classe)"
            else:
                auroc_val = fmt_sig(float(roc_auc_score(y, s)), sig=3)

            rows.append(
                {
                    "condicao": cond,
                    "primitivo": prim,
                    "criterio_acerto": crit_name,
                    "n": n,
                    "n_acertos": n_acertos,
                    "n_erros": n_erros,
                    "auroc": auroc_val,
                    "conf_media_acertos": conf_ac,
                    "conf_media_erros": conf_er,
                    "diff_conf_acertos_menos_erros": diff,
                }
            )
    return pd.DataFrame(rows)


def compute_hesitation_border_table(df_base: pd.DataFrame) -> pd.DataFrame:
    """Cruzamento de confiança e acerto com `hesitei` e `fronteira_proposital`."""
    rows = []
    for col_flag in ("hesitei", "fronteira_proposital"):
        for (cond, prim, flag_val), g in df_base.groupby(["condicao", "primitivo", col_flag], sort=True):
            rows.append(
                {
                    "cruzamento": col_flag,
                    "grupo": f"{col_flag}={int(flag_val)}",
                    "condicao": cond,
                    "primitivo": prim,
                    "n": int(len(g)),
                    "confianca_media": float(g["confianca_num"].mean()),
                    "taxa_acerto": float(g["acerto"].astype(float).mean()),
                }
            )
        # Também agregado por condição (todos os primitivos juntos)
        for (cond, flag_val), g in df_base.groupby(["condicao", col_flag], sort=True):
            rows.append(
                {
                    "cruzamento": col_flag,
                    "grupo": f"{col_flag}={int(flag_val)}",
                    "condicao": cond,
                    "primitivo": "TODOS",
                    "n": int(len(g)),
                    "confianca_media": float(g["confianca_num"].mean()),
                    "taxa_acerto": float(g["acerto"].astype(float).mean()),
                }
            )
    return pd.DataFrame(rows)


def compute_stability_table(df_base: pd.DataFrame) -> pd.DataFrame:
    """Estabilidade entre as 3 repetições (fração que muda e DP médio da confiança)."""
    rows = []
    for (cond, prim), g in df_base.groupby(["condicao", "primitivo"], sort=True):
        changed = 0
        total_items = 0
        conf_stds = []
        for _, ig in g.groupby("item_id"):
            if len(ig) < 2:
                continue
            total_items += 1
            if ig["decisao"].nunique() > 1:
                changed += 1
            conf_stds.append(float(ig["confianca_num"].std(ddof=1)))
        rows.append(
            {
                "condicao": cond,
                "primitivo": prim,
                "n": total_items,
                "itens_que_mudam": changed,
                "fracao_mudanca": (changed / total_items) if total_items > 0 else np.nan,
                "dp_medio_confianca": float(np.mean(conf_stds)) if conf_stds else np.nan,
            }
        )
    return pd.DataFrame(rows)


def compute_variations_tables(df_full: pd.DataFrame, df_base_seq: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Variações: ordem embaralhada, limiar do Noul, Score 3 vs. 5 níveis e alias latest."""
    out: dict[str, pd.DataFrame] = {}

    # Viés de posição no Choice
    shuf = df_full[df_full["variante"].astype(str).str.startswith("ordem_embaralhada_")].copy()
    if not shuf.empty:
        base_choice_r1 = df_base_seq[(df_base_seq["primitivo"] == "choice") & (df_base_seq["repeticao"] == 1)][
            ["condicao", "item_id", "decisao", "confianca_num"]
        ].rename(columns={"decisao": "decisao_base", "confianca_num": "conf_base"})
        merged_shuf = shuf.merge(base_choice_r1, on=["condicao", "item_id"], how="inner")
        rows_pos = []
        for cond, g in merged_shuf.groupby("condicao", sort=True):
            n_pares = int(len(g))
            mudou_vs_base = (g["decisao"] != g["decisao_base"]).mean()
            # Fração de itens que mudam em pelo menos uma das 3 permutações
            any_change = []
            for _, ig in g.groupby("item_id"):
                vals = set(ig["decisao"]) | set(ig["decisao_base"])
                any_change.append(len(vals) > 1)
            rows_pos.append(
                {
                    "condicao": cond,
                    "n": n_pares,
                    "n_itens": int(g["item_id"].nunique()),
                    "pct_chamadas_mudam_vs_base": float(mudou_vs_base * 100.0),
                    "pct_itens_alguma_mudanca": float(np.mean(any_change) * 100.0),
                    "acuracia_base_subset": float(
                        df_base_seq[
                            (df_base_seq["condicao"] == cond)
                            & (df_base_seq["primitivo"] == "choice")
                            & (df_base_seq["repeticao"] == 1)
                            & (df_base_seq["item_id"].isin(g["item_id"].unique()))
                        ]["acerto"].astype(float).mean()
                    ),
                    "acuracia_embaralhada": float(g["acerto"].astype(float).mean()),
                }
            )
        out["variacao_ordem_choice"] = pd.DataFrame(rows_pos)

    # Curva de limiar do Noul (cortes 0.5 / 0.6 / 0.7 / 0.8 / 0.9 sobre max(p, 1-p))
    noul_df = df_base_seq[df_base_seq["primitivo"] == "noul"].copy()
    if not noul_df.empty:
        noul_df["p_sim"] = noul_df.apply(extract_noul_prob, axis=1)
        noul_df["p_classe_predita"] = noul_df["p_sim"].map(lambda p: max(p, 1.0 - p) if pd.notna(p) else np.nan)
        rows_thr = []
        for cond, g in noul_df.groupby("condicao", sort=True):
            n_total = int(len(g))
            for t in (0.5, 0.6, 0.7, 0.8, 0.9):
                kept = g[g["p_classe_predita"] >= t]
                n_kept = int(len(kept))
                n_disc = n_total - n_kept
                rows_thr.append(
                    {
                        "condicao": cond,
                        "corte_prob": t,
                        "n": n_total,
                        "n_mantidos": n_kept,
                        "n_descartados": n_disc,
                        "taxa_descarte": n_disc / n_total if n_total > 0 else np.nan,
                        "taxa_acerto_mantidos": float(kept["acerto"].astype(float).mean()) if n_kept > 0 else np.nan,
                    }
                )
        out["variacao_limiar_noul"] = pd.DataFrame(rows_thr)

    # Granularidade do Score (3 níveis vs. 5 níveis no mesmo subconjunto)
    sc3 = df_full[df_full["variante"] == "score3"].copy()
    if not sc3.empty:
        rows_sc = []
        for cond, g3 in sc3.groupby("condicao", sort=True):
            subset_ids = set(g3["item_id"].unique())
            g5 = df_base_seq[
                (df_base_seq["condicao"] == cond)
                & (df_base_seq["primitivo"] == "score")
                & (df_base_seq["repeticao"] == 1)
                & (df_base_seq["item_id"].isin(subset_ids))
            ]
            rows_sc.append(
                {
                    "condicao": cond,
                    "escala": "score_5_niveis (0-4)",
                    "n": int(len(g5)),
                    "acuracia_exata": float(g5["acerto"].astype(float).mean()),
                    "acuracia_tol1": float(g5["acerto_tol1"].astype(float).mean()),
                    "confianca_media": float(g5["confianca_num"].mean()),
                }
            )
            rows_sc.append(
                {
                    "condicao": cond,
                    "escala": "score_3_niveis (0-2)",
                    "n": int(len(g3)),
                    "acuracia_exata": float(g3["acerto"].astype(float).mean()),
                    "acuracia_tol1": float(g3["acerto_tol1"].astype(float).mean()),
                    "confianca_media": float(g3["confianca_num"].mean()),
                }
            )
        out["variacao_granularidade_score"] = pd.DataFrame(rows_sc)

    # Checagem de alias ~typesafe/jev-latest
    alias_df = df_full[df_full["variante"] == "alias_latest"].copy()
    if not alias_df.empty:
        base_a = df_base_seq[
            (df_base_seq["condicao"] == "A")
            & (df_base_seq["primitivo"] == "choice")
            & (df_base_seq["repeticao"] == 1)
        ][["item_id", "modelo_retornado", "decisao", "confianca_num"]].rename(
            columns={
                "modelo_retornado": "modelo_jev_1_13",
                "decisao": "decisao_jev_1_13",
                "confianca_num": "conf_jev_1_13",
            }
        )
        m_al = alias_df.merge(base_a, on="item_id", how="inner")
        out["variacao_alias_latest"] = pd.DataFrame(
            [
                {
                    "n": int(len(m_al)),
                    "modelo_solicitado": "~typesafe/jev-latest",
                    "modelos_retornados_alias": ", ".join(sorted(m_al["modelo_retornado"].dropna().unique())),
                    "modelos_retornados_fixo": ", ".join(sorted(m_al["modelo_jev_1_13"].dropna().unique())),
                    "mesmo_snapshot": bool(
                        set(m_al["modelo_retornado"].dropna()) == set(m_al["modelo_jev_1_13"].dropna())
                    ),
                    "taxa_concordancia_decisao": float((m_al["decisao"] == m_al["decisao_jev_1_13"]).mean()),
                    "acuracia_alias": float(m_al["acerto"].astype(float).mean()),
                    "acuracia_fixo_mesmo_subset": float(
                        df_base_seq[
                            (df_base_seq["condicao"] == "A")
                            & (df_base_seq["primitivo"] == "choice")
                            & (df_base_seq["repeticao"] == 1)
                            & (df_base_seq["item_id"].isin(m_al["item_id"].unique()))
                        ]["acerto"].astype(float).mean()
                    ),
                }
            ]
        )

    return out


def compute_inter_annotator(gt: pd.DataFrame) -> pd.DataFrame:
    """Concordância entre rotulador 1 e rotulador 2 (se preenchido)."""
    pairs = [
        ("choice", "choice_humano", "rotulador2_choice"),
        ("score5", "score5_humano", "rotulador2_score5"),
        ("score3", "score3_humano", "rotulador2_score3"),
        ("noul", "noul_humano", "rotulador2_noul"),
    ]
    rows = []
    for prim, c1, c2 in pairs:
        if c2 not in gt.columns:
            rows.append({"primitivo": prim, "n": 0, "acordo_simples": np.nan, "kappa_cohen": "nao_preenchido"})
            continue
        sub = gt[[c1, c2]].dropna()
        sub = sub[(sub[c1].astype(str).str.strip() != "") & (sub[c2].astype(str).str.strip() != "")]
        n = int(len(sub))
        if n == 0:
            rows.append({"primitivo": prim, "n": 0, "acordo_simples": np.nan, "kappa_cohen": "nao_preenchido"})
        else:
            y1 = sub[c1].astype(str).str.strip()
            y2 = sub[c2].astype(str).str.strip()
            acordo = float((y1 == y2).mean())
            kappa = fmt_sig(float(cohen_kappa_score(y1, y2)), sig=3) if y1.nunique() > 1 or y2.nunique() > 1 else "indefinido"
            rows.append({"primitivo": prim, "n": n, "acordo_simples": acordo, "kappa_cohen": kappa})
    return pd.DataFrame(rows)


def plot_calibration(cal_df: pd.DataFrame, cal_pilot_bc: pd.DataFrame | None = None) -> Path:
    """Gráfico de calibração (acerto por faixa de confiança) com n anotado."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig_path = FIGURES_DIR / "calibracao.png"

    bins = ["<0,5", "0,5-0,8", ">0,8"]
    x_pos = np.arange(len(bins))
    prims = ["choice", "score", "noul"]

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8), sharey=True)
    colors = {"A": "#2b7bba", "B": "#f28e2b", "C": "#59a14f"}
    labels_map = {
        "A": "A: Jev 1.13 (escala completa)",
        "B": "B: GPT-4.1-nano (piloto n=5)",
        "C": "C: GPT-4.1 (piloto n=5)",
    }

    combined = cal_df.copy()
    if cal_pilot_bc is not None and not cal_pilot_bc.empty:
        bc_only = cal_pilot_bc[cal_pilot_bc["condicao"].isin(["B", "C"])]
        if not bc_only.empty:
            combined = pd.concat([combined, bc_only], ignore_index=True)

    for ax, prim in zip(axes, prims):
        sub_p = combined[combined["primitivo"] == prim]
        conds = [c for c in ("A", "B", "C") if c in sub_p["condicao"].unique()]
        width = 0.25 if len(conds) > 1 else 0.45
        offsets = np.linspace(-(len(conds) - 1) * width / 2, (len(conds) - 1) * width / 2, len(conds))

        for cond, off in zip(conds, offsets):
            sub_c = sub_p[sub_p["condicao"] == cond].set_index("faixa_confianca").reindex(bins)
            vals = sub_c["taxa_acerto"].fillna(0.0).values
            ns = sub_c["n"].fillna(0).astype(int).values
            bars = ax.bar(
                x_pos + off,
                vals,
                width=width,
                color=colors[cond],
                alpha=0.8 if cond == "A" else 0.55,
                edgecolor="black" if cond == "A" else "gray",
                hatch="" if cond == "A" else "//",
                label=labels_map[cond],
            )
            for bar, v, n in zip(bars, vals, ns):
                if n > 0:
                    tag = f"{v:.2f}\n(n={n}{'*' if n < 10 else ''})"
                    ax.text(
                        bar.get_x() + bar.get_width() / 2,
                        min(1.03, v + 0.02),
                        tag,
                        ha="center",
                        va="bottom",
                        fontsize=7.5,
                    )

        ax.set_title(f"Primitivo: {prim}")
        ax.set_xticks(x_pos)
        ax.set_xticklabels(bins)
        ax.set_xlabel("Faixa de confiança")
        ax.set_ylim(0, 1.18)
        ax.grid(axis="y", linestyle="--", alpha=0.4)

    axes[0].set_ylabel("Taxa de acerto (exata)")
    handles, labels = axes[0].get_legend_handles_labels()
    if handles:
        fig.legend(handles, labels, loc="upper center", ncol=len(handles), frameon=False, bbox_to_anchor=(0.5, 0.99))
    fig.suptitle("Calibração da confiança por faixa e primitivo (* indica n < 10)", y=1.04, fontsize=12)
    fig.tight_layout()
    fig.savefig(fig_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig_path


def plot_noul_threshold(thr_df: pd.DataFrame) -> Path | None:
    """Gráfico da curva de limiar do Noul: taxa de acerto nos mantidos × taxa de descarte."""
    if thr_df is None or thr_df.empty:
        return None
    sub = thr_df[thr_df["condicao"] == "A"].sort_values("corte_prob").copy()
    if sub.empty:
        return None

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig_path = FIGURES_DIR / "limiar_noul.png"

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.8))

    cortes = sub["corte_prob"].astype(float).values
    descarte_pct = sub["taxa_descarte"].astype(float).values * 100.0
    acerto_pct = sub["taxa_acerto_mantidos"].astype(float).values * 100.0
    mantidos = sub["n_mantidos"].astype(int).values
    n_total = int(sub["n"].iloc[0])

    # Painel 1: Acerto e descarte por corte de probabilidade
    valid_mask = ~np.isnan(acerto_pct)
    ax1.plot(
        cortes[valid_mask],
        acerto_pct[valid_mask],
        marker="o",
        linewidth=2.2,
        markersize=7,
        color="#2b7bba",
        label="Taxa de acerto nos mantidos (%)",
    )
    ax1.plot(
        cortes,
        descarte_pct,
        marker="s",
        linewidth=2.0,
        markersize=6.5,
        linestyle="--",
        color="#f28e2b",
        label="Taxa de descarte (%)",
    )

    for c, acc, n_m in zip(cortes[valid_mask], acerto_pct[valid_mask], mantidos[valid_mask]):
        ax1.annotate(
            f"{acc:.1f}%\n(n={n_m})",
            xy=(c, acc),
            xytext=(0, 6.0),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=8,
            color="#1f5a8a",
            fontweight="bold" if acc >= 99.9 else "normal",
        )

    for c, desc in zip(cortes, descarte_pct):
        if desc >= 99.9:
            offset_y = 7.0
            va = "bottom"
        elif abs(c - 0.8) < 1e-6:
            offset_y = -12.0
            va = "top"
        else:
            offset_y = 7.0
            va = "bottom"
        ax1.annotate(
            f"{desc:.1f}%",
            xy=(c, desc),
            xytext=(0, offset_y),
            textcoords="offset points",
            ha="center",
            va=va,
            fontsize=8,
            color="#b86514",
        )

    # Anota corte 0.9 sem mantidos
    if np.any(~valid_mask):
        c_empty = cortes[~valid_mask][0]
        ax1.annotate(
            "sem mantidos\n(n=0)",
            xy=(c_empty, 100.0),
            xytext=(0, -14),
            textcoords="offset points",
            ha="center",
            va="top",
            fontsize=7.5,
            color="#555555",
            style="italic",
        )

    ax1.set_title("Acerto e descarte por limiar de probabilidade")
    ax1.set_xlabel("Corte de probabilidade  max(p, 1 - p)")
    ax1.set_ylabel("Percentual (%)")
    ax1.set_xticks(cortes)
    ax1.set_xticklabels([f"≥ {c:.1f}" for c in cortes])
    ax1.set_xlim(0.45, 0.95)
    ax1.set_ylim(-6, 118)
    ax1.grid(True, linestyle="--", alpha=0.4)
    ax1.legend(loc="lower right", frameon=True, facecolor="white", framealpha=0.95, fontsize=8.5)

    # Painel 2: Curva de abstenção (Descarte × Acerto nos mantidos)
    ax2.plot(
        descarte_pct[valid_mask],
        acerto_pct[valid_mask],
        marker="o",
        linewidth=2.4,
        markersize=8,
        color="#2b7bba",
    )
    ax2.fill_between(
        descarte_pct[valid_mask],
        85.0,
        acerto_pct[valid_mask],
        color="#2b7bba",
        alpha=0.10,
    )

    label_offsets = {
        0.5: (8, -14),
        0.6: (8, -14),
        0.7: (-6, 8),
        0.8: (-24, -18),
    }
    for c, desc, acc, n_m in zip(
        cortes[valid_mask], descarte_pct[valid_mask], acerto_pct[valid_mask], mantidos[valid_mask]
    ):
        dx, dy = label_offsets.get(round(float(c), 1), (6, 6))
        ax2.annotate(
            f"≥ {c:.1f}\n{acc:.1f}% (n={n_m})",
            xy=(desc, acc),
            xytext=(dx, dy),
            textcoords="offset points",
            ha="left" if dx >= 0 else "center",
            va="bottom" if dy >= 0 else "top",
            fontsize=8,
            fontweight="bold" if acc >= 99.9 else "normal",
            bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor="#cccccc", alpha=0.85),
        )

    ax2.axhline(100.0, color="#59a14f", linestyle=":", linewidth=1.2, alpha=0.8)
    ax2.set_title("Fronteira de abstenção (descarte × acerto)")
    ax2.set_xlabel("Taxa de descarte (%)")
    ax2.set_ylabel("Taxa de acerto nos mantidos (%)")
    ax2.set_xlim(-5, 86)
    ax2.set_ylim(85.0, 102.5)
    ax2.grid(True, linestyle="--", alpha=0.4)

    fig.suptitle(
        f"Curva de limiar do Noul — Condição A (typesafe/jev-1.13, n={n_total} observações)",
        fontsize=12,
        y=1.02,
    )
    fig.tight_layout()
    fig.savefig(fig_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig_path


def main() -> int:
    gt = load_ground_truth()
    df_raw = load_jsonl_group(pilot=False)
    if df_raw.empty:
        print("Nenhum arquivo de execução principal encontrado em results/raw/.")
        return 1

    df_full = enrich_with_truth(df_raw, gt)
    # Passada principal: variante == "base" e modo == "sequencial" (3 repetições completas)
    df_base_seq = df_full[(df_full["variante"] == "base") & (df_full["modo_execucao"] == "sequencial")].copy()

    # Concordância
    agree_df = compute_agreement_table(df_base_seq)
    save_table(agree_df, "qualidade_concordancia")

    # Calibração
    cal_df = compute_calibration_table(df_base_seq)
    save_table(cal_df, "qualidade_calibracao")

    # Piloto B e C (referência quando B/C não rodam em escala)
    cal_pilot_bc = None
    df_pilot_raw = load_jsonl_group(pilot=True)
    if not df_pilot_raw.empty:
        df_pilot = enrich_with_truth(df_pilot_raw, gt)
        pilot_agree = compute_agreement_table(df_pilot)
        save_table(pilot_agree, "piloto_qualidade_ABC")
        if not set(["B", "C"]).issubset(set(df_base_seq["condicao"].unique())):
            cal_pilot_bc = compute_calibration_table(df_pilot)
            save_table(cal_pilot_bc, "piloto_calibracao_ABC")

    # Gráfico de calibração
    plot_calibration(cal_df, cal_pilot_bc)

    # AUROC
    auroc_df = compute_auroc_table(df_base_seq)
    save_table(auroc_df, "qualidade_auroc")

    # Hesitei e fronteira_proposital
    hb_df = compute_hesitation_border_table(df_base_seq)
    save_table(hb_df, "qualidade_hesitei_fronteira")

    # Estabilidade
    stab_df = compute_stability_table(df_base_seq)
    save_table(stab_df, "qualidade_estabilidade")

    # Variações
    var_tables = compute_variations_tables(df_full, df_base_seq)
    for stem, vdf in var_tables.items():
        save_table(vdf, stem)

    noul_fig = plot_noul_threshold(var_tables.get("variacao_limiar_noul"))

    # Inter-rotuladores
    ia_df = compute_inter_annotator(gt)
    save_table(ia_df, "qualidade_inter_rotuladores")

    print("Tabelas de qualidade salvas em:", TABLES_DIR)
    print("Gráfico de calibração salvo em:", FIGURES_DIR / "calibracao.png")
    if noul_fig:
        print("Gráfico de limiar do Noul salvo em:", noul_fig)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
