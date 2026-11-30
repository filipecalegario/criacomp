"""Cálculo de métricas e gráficos de latência e custo a partir de results/raw/*.jsonl.

Gera tabelas em CSV e Markdown em `results/tables/` e o gráfico `results/figures/latencia.png`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

from config import (
    BASE_DIR,
    FIGURES_DIR,
    MODELS,
    OPENROUTER_GENERATION_URL,
    PRICING_REFERENCE_DATE,
    RAW_DIR,
    RESULTS_DIR,
    TABLES_DIR,
)

load_dotenv(BASE_DIR / ".env", override=False)

GEN_CACHE_PATH = RESULTS_DIR / "generation_cost_cache.json"
WALLCLOCK_LOG = RESULTS_DIR / "passadas_wallclock.jsonl"
SALDO_LOG = RESULTS_DIR / "saldo_snapshots.jsonl"


def fmt_sig(val: Any, sig: int = 3) -> str:
    """Formata número com 2–3 algarismos significativos sem falsa precisão."""
    if val is None or (isinstance(val, float) and (math.isnan(val) or math.isinf(val))):
        return "—"
    if isinstance(val, (int, np.integer)):
        return str(int(val))
    f = float(val)
    if f == 0.0:
        return "0"
    return f"{f:.{sig}g}"


def save_table(df: pd.DataFrame, stem: str, *, sig: int = 3) -> tuple[Path, Path]:
    """Salva DataFrame em CSV (valores numéricos completos) e Markdown (formatado)."""
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = TABLES_DIR / f"{stem}.csv"
    md_path = TABLES_DIR / f"{stem}.md"
    df.to_csv(csv_path, index=False)

    display_df = df.copy()
    for col in display_df.columns:
        if pd.api.types.is_float_dtype(display_df[col]):
            display_df[col] = display_df[col].map(lambda x: fmt_sig(x, sig=sig))
    headers = list(display_df.columns)
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for _, row in display_df.iterrows():
        lines.append("| " + " | ".join(str(row[h]) for h in headers) + " |")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path, md_path


def load_generation_cache() -> dict[str, Any]:
    if GEN_CACHE_PATH.exists():
        return json.loads(GEN_CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def save_generation_cache(cache: dict[str, Any]) -> None:
    GEN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    GEN_CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def fetch_generation_cost(gen_id: str, cache: dict[str, Any]) -> float | None:
    """Consulta GET /api/v1/generation?id=<gen_id> com cache em disco."""
    if gen_id in cache:
        val = cache[gen_id].get("total_cost")
        return float(val) if val is not None else None

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        r = requests.get(
            OPENROUTER_GENERATION_URL,
            params={"id": gen_id},
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=15,
        )
        if r.ok:
            data = r.json().get("data", {})
            cache[gen_id] = data
            val = data.get("total_cost")
            return float(val) if val is not None else None
    except Exception:
        return None
    return None


def load_raw_records(*, include_pilot: bool = False) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for path in sorted(RAW_DIR.glob("*.jsonl")):
        is_pilot_file = path.stem.endswith("_piloto")
        if include_pilot and not is_pilot_file:
            continue
        if not include_pilot and is_pilot_file:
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
    # Completa custo medido via endpoint /api/v1/generation somente quando necessário
    cache = load_generation_cache()
    cache_dirty = False
    measured_costs: list[float | None] = []
    estimated_costs: list[float | None] = []

    for _, row in df.iterrows():
        cond = row["condicao"]
        cfg = MODELS[cond]
        in_tok = row.get("tokens_entrada")
        out_tok = row.get("tokens_saida")
        if pd.notna(in_tok):
            out_val = 0.0 if pd.isna(out_tok) else float(out_tok)
            est = (float(in_tok) * cfg.prompt_price_per_1m + out_val * cfg.completion_price_per_1m) / 1_000_000.0
        else:
            est = None
        estimated_costs.append(est)

        c = row.get("custo_reportado_usd")
        if pd.notna(c):
            measured_costs.append(float(c))
        elif pd.isna(row.get("erro")) and pd.notna(row.get("generation_id")):
            fetched = fetch_generation_cost(str(row["generation_id"]), cache)
            cache_dirty = True
            measured_costs.append(fetched)
        else:
            measured_costs.append(None)

    if cache_dirty:
        save_generation_cache(cache)

    df["custo_medido_usd"] = measured_costs
    df["custo_estimado_usd"] = estimated_costs
    df["tem_erro"] = df["erro"].notna() & (df["erro"].astype(str).str.strip() != "")
    df["aquecimento"] = df["aquecimento"].fillna(False).astype(bool)
    return df


def compute_latency_tables(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Calcula latência (1) por condição × modo e (2) por condição × primitivo × modo."""
    non_warm = df[~df["aquecimento"]].copy()

    def agg_group(sub: pd.DataFrame) -> dict[str, Any]:
        erros = int(sub["tem_erro"].sum())
        ok = sub[~sub["tem_erro"]]["latencia_s"].dropna().astype(float)
        if len(ok) == 0:
            return {
                "n": 0,
                "erros": erros,
                "media_s": np.nan,
                "mediana_s": np.nan,
                "p95_s": np.nan,
                "p99_s": np.nan,
                "min_s": np.nan,
                "max_s": np.nan,
                "dp_s": np.nan,
            }
        return {
            "n": int(len(ok)),
            "erros": erros,
            "media_s": float(ok.mean()),
            "mediana_s": float(ok.median()),
            "p95_s": float(np.percentile(ok, 95)),
            "p99_s": float(np.percentile(ok, 99)),
            "min_s": float(ok.min()),
            "max_s": float(ok.max()),
            "dp_s": float(ok.std(ddof=1)) if len(ok) > 1 else 0.0,
        }

    # Por condição e modo de execução
    rows_cond = []
    for (cond, modo), g in non_warm.groupby(["condicao", "modo_execucao"], sort=True):
        stats = agg_group(g)
        rows_cond.append({"condicao": cond, "modelo": MODELS[cond].model_id, "modo_execucao": modo, **stats})
    df_cond = pd.DataFrame(rows_cond)

    # Por condição, primitivo e modo de execução
    rows_prim = []
    for (cond, prim, modo), g in non_warm.groupby(["condicao", "primitivo", "modo_execucao"], sort=True):
        stats = agg_group(g)
        rows_prim.append({"condicao": cond, "primitivo": prim, "modo_execucao": modo, **stats})
    df_prim = pd.DataFrame(rows_prim)

    return df_cond, df_prim


def compute_throughput_table() -> pd.DataFrame:
    if not WALLCLOCK_LOG.exists():
        return pd.DataFrame()
    records = []
    with WALLCLOCK_LOG.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(records)
    # Filtra passadas concorrentes (exclui piloto)
    conc = df[df["passada"].astype(str).str.contains("concorrente", case=False, na=False)].copy()
    if conc.empty:
        return pd.DataFrame()
    rows = []
    for cond, g in conc.groupby("condicao", sort=True):
        n_ok = int(g["ok"].sum())
        n_err = int(g["erros"].sum())
        wall = float(g["wall_s"].sum())
        workers = int(g["workers"].iloc[-1])
        rows.append(
            {
                "condicao": cond,
                "modelo": MODELS[cond].model_id,
                "workers": workers,
                "n": n_ok,
                "erros": n_err,
                "tempo_parede_s": wall,
                "throughput_dec_s": (n_ok / wall) if wall > 0 else np.nan,
            }
        )
    return pd.DataFrame(rows)


def compute_cost_tables(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Calcula custos por condição e por condição × primitivo."""
    ok = df[~df["tem_erro"]].copy()

    rows_cond = []
    for cond, g in ok.groupby("condicao", sort=True):
        cfg = MODELS[cond]
        n = int(len(g))
        medido_total = float(g["custo_medido_usd"].dropna().sum())
        estimado_total = float(g["custo_estimado_usd"].dropna().sum())
        div_pct = ((medido_total - estimado_total) / estimado_total * 100.0) if estimado_total > 0 else np.nan
        medido_1k = (medido_total / n * 1000.0) if n > 0 else np.nan
        estimado_1k = (estimado_total / n * 1000.0) if n > 0 else np.nan
        rows_cond.append(
            {
                "condicao": cond,
                "modelo": cfg.model_id,
                "n": n,
                "tokens_in_medio": float(g["tokens_entrada"].dropna().mean()) if g["tokens_entrada"].notna().any() else np.nan,
                "tokens_out_medio": float(g["tokens_saida"].dropna().mean()) if g["tokens_saida"].notna().any() else np.nan,
                "custo_medido_total_usd": medido_total,
                "custo_estimado_total_usd": estimado_total,
                "divergencia_pct": div_pct,
                "custo_medido_por_1k_usd": medido_1k,
                "custo_estimado_por_1k_usd": estimado_1k,
                "data_tabela_precos": PRICING_REFERENCE_DATE,
            }
        )
    df_cond = pd.DataFrame(rows_cond)

    rows_prim = []
    for (cond, prim), g in ok.groupby(["condicao", "primitivo"], sort=True):
        n = int(len(g))
        medido_total = float(g["custo_medido_usd"].dropna().sum())
        estimado_total = float(g["custo_estimado_usd"].dropna().sum())
        rows_prim.append(
            {
                "condicao": cond,
                "primitivo": prim,
                "n": n,
                "tokens_in_medio": float(g["tokens_entrada"].dropna().mean()) if g["tokens_entrada"].notna().any() else np.nan,
                "tokens_out_medio": float(g["tokens_saida"].dropna().mean()) if g["tokens_saida"].notna().any() else np.nan,
                "custo_medido_por_1k_usd": (medido_total / n * 1000.0) if n > 0 else np.nan,
                "custo_estimado_por_1k_usd": (estimado_total / n * 1000.0) if n > 0 else np.nan,
                "custo_medido_total_usd": medido_total,
            }
        )
    df_prim = pd.DataFrame(rows_prim)
    return df_cond, df_prim


def compute_balance_reconciliation(df_all: pd.DataFrame) -> pd.DataFrame:
    """Compara a soma dos custos medidos por chamada com a variação do uso/saldo em saldo_snapshots.jsonl."""
    # Soma todos os raw files (incluindo piloto se presente) para conciliar com o uso acumulado na chave
    all_rows = []
    for path in sorted(RAW_DIR.glob("*.jsonl")):
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    all_rows.append(json.loads(line))
    soma_raw = sum(float(r["custo_reportado_usd"]) for r in all_rows if r.get("custo_reportado_usd") is not None)
    n_calls_raw = sum(1 for r in all_rows if r.get("custo_reportado_usd") is not None)

    snaps = []
    if SALDO_LOG.exists():
        with SALDO_LOG.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    snaps.append(json.loads(line))

    uso_antes = np.nan
    uso_depois = np.nan
    variacao_saldo = np.nan
    fonte_saldo = "indisponivel"
    if len(snaps) >= 2:
        first, last = snaps[0], snaps[-1]
        k0 = (first.get("key_endpoint") or {}).get("usage")
        k1 = (last.get("key_endpoint") or {}).get("usage")
        if k0 is not None and k1 is not None:
            uso_antes = float(k0)
            uso_depois = float(k1)
            variacao_saldo = uso_depois - uso_antes
            fonte_saldo = "GET /api/v1/key (usage)"
        elif first.get("painel_saldo_usd") is not None and last.get("painel_saldo_usd") is not None:
            uso_antes = float(first["painel_saldo_usd"])
            uso_depois = float(last["painel_saldo_usd"])
            variacao_saldo = uso_antes - uso_depois
            fonte_saldo = "painel_manual"

    diff_pct = (
        ((soma_raw - variacao_saldo) / variacao_saldo * 100.0)
        if pd.notna(variacao_saldo) and variacao_saldo > 0
        else np.nan
    )
    return pd.DataFrame(
        [
            {
                "n": n_calls_raw,
                "soma_custos_chamadas_usd": soma_raw,
                "leitura_antes_usd": uso_antes,
                "leitura_depois_usd": uso_depois,
                "variacao_saldo_usd": variacao_saldo,
                "divergencia_pct": diff_pct,
                "fonte_saldo": fonte_saldo,
            }
        ]
    )


def plot_latency(df: pd.DataFrame) -> Path | None:
    non_warm = df[(~df["aquecimento"]) & (~df["tem_erro"])].copy()
    if non_warm.empty:
        return None

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig_path = FIGURES_DIR / "latencia.png"

    modos = sorted(non_warm["modo_execucao"].unique())
    conds = [c for c in ("A", "B", "C") if c in non_warm["condicao"].unique()]

    fig, axes = plt.subplots(1, len(modos), figsize=(6 * len(modos), 4.8), squeeze=False)
    for ax, modo in zip(axes[0], modos):
        sub_m = non_warm[non_warm["modo_execucao"] == modo]
        data = [sub_m[sub_m["condicao"] == c]["latencia_s"].astype(float).values for c in conds]
        labels = [f"{c}\n({MODELS[c].model_id.split('/')[-1]})\nn={len(d)}" for c, d in zip(conds, data)]
        bp = ax.boxplot(data, tick_labels=labels, patch_artist=True, showfliers=True)
        colors = ["#2b7bba", "#f28e2b", "#59a14f"]
        for patch, color in zip(bp["boxes"], colors[: len(conds)]):
            patch.set_facecolor(color)
            patch.set_alpha(0.65)
        ax.set_title(f"Latência — modo {modo}")
        ax.set_ylabel("Latência cliente (s)")
        ax.grid(axis="y", linestyle="--", alpha=0.4)

    fig.suptitle("Distribuição de latência por condição (sem aquecimento/erros)", fontsize=12)
    fig.tight_layout()
    fig.savefig(fig_path, dpi=150)
    plt.close(fig)
    return fig_path


def plot_pilot_cost_latency(p_merged: pd.DataFrame) -> Path | None:
    """Comparativo visual de custo × latência entre A, B e C no piloto (n=15 chamadas/condição)."""
    if p_merged is None or p_merged.empty:
        return None

    order = [c for c in ("A", "B", "C") if c in set(p_merged["condicao"].unique())]
    if len(order) < 2:
        return None

    sub = p_merged.set_index("condicao").loc[order].reset_index()
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig_path = FIGURES_DIR / "custo_latencia_piloto_ABC.png"

    colors = {"A": "#2b7bba", "B": "#f28e2b", "C": "#59a14f"}
    short_names = {
        "A": "A: Jev 1.13",
        "B": "B: GPT-4.1-nano",
        "C": "C: GPT-4.1",
    }
    x = np.arange(len(sub))
    labels = [f"{short_names.get(c, c)}\n(n={int(n)})" for c, n in zip(sub["condicao"], sub["n"])]
    bar_colors = [colors.get(c, "#888888") for c in sub["condicao"]]

    meds = sub["mediana_s"].astype(float).values
    p95s = sub["p95_s"].astype(float).values
    costs = sub["custo_medido_por_1k_usd"].astype(float).values
    base_cost = costs[0] if costs[0] > 0 else np.nan
    base_med = meds[0] if meds[0] > 0 else np.nan

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(15.5, 4.9))

    # Painel 1: Latência mediana vs. p95
    w = 0.34
    b1 = ax1.bar(x - w / 2, meds, width=w, color=bar_colors, alpha=0.88, edgecolor="black", label="Mediana (s)")
    b2 = ax1.bar(
        x + w / 2,
        p95s,
        width=w,
        color=bar_colors,
        alpha=0.45,
        edgecolor="black",
        hatch="//",
        label="p95 (s)",
    )
    for bar, val in zip(b1, meds):
        ax1.text(
            bar.get_x() + bar.get_width() / 2,
            val + 0.05,
            f"{val:.2f}s",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
        )
    for bar, val in zip(b2, p95s):
        ax1.text(
            bar.get_x() + bar.get_width() / 2,
            val + 0.05,
            f"{val:.2f}s",
            ha="center",
            va="bottom",
            fontsize=8,
        )
    from matplotlib.patches import Patch

    ax1.set_title("Latência no piloto (mediana e p95)")
    ax1.set_ylabel("Latência cliente (s)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.5)
    ax1.set_ylim(0, max(p95s) * 1.22)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.legend(
        handles=[
            Patch(facecolor="#666666", alpha=0.85, edgecolor="black", label="Mediana (s)"),
            Patch(facecolor="#666666", alpha=0.35, edgecolor="black", hatch="//", label="p95 (s)"),
        ],
        loc="upper left",
        frameon=True,
        facecolor="white",
        fontsize=8.5,
    )

    # Painel 2: Custo por 1.000 decisões (escala log)
    b_cost = ax2.bar(x, costs, width=0.52, color=bar_colors, alpha=0.85, edgecolor="black")
    ax2.set_yscale("log")
    for bar, val in zip(b_cost, costs):
        mult = val / base_cost if pd.notna(base_cost) else np.nan
        lbl = f"${val:.3f}\n({mult:.1f}×)" if val < 0.1 else f"${val:.2f}\n({mult:.1f}×)"
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            val * 1.18,
            lbl,
            ha="center",
            va="bottom",
            fontsize=8.2,
            fontweight="bold",
        )
    ax2.set_title("Custo por 1.000 decisões (escala log)")
    ax2.set_ylabel("Custo medido por 1.000 decisões (USD)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.5)
    ax2.set_ylim(min(costs) * 0.45, max(costs) * 3.2)
    ax2.grid(axis="y", which="both", linestyle="--", alpha=0.35)

    # Painel 3: Trade-off 2D Latência mediana × Custo/1k (log)
    for idx, row in sub.iterrows():
        c = row["condicao"]
        m_val = float(row["mediana_s"])
        c_val = float(row["custo_medido_por_1k_usd"])
        ax3.scatter(
            m_val,
            c_val,
            s=170,
            color=colors.get(c, "#888888"),
            edgecolor="black",
            linewidth=1.1,
            zorder=4,
        )
        if c == "A":
            offset = (10, 12)
            ha = "left"
        elif c == "B":
            offset = (-10, 12)
            ha = "right"
        else:
            offset = (-10, -24)
            ha = "right"
        mult_c = c_val / base_cost if pd.notna(base_cost) else 1.0
        mult_l = m_val / base_med if pd.notna(base_med) else 1.0
        tag = (
            f"{short_names.get(c, c)}\n{m_val:.2f}s | ${c_val:.3f}/1k"
            if c == "A"
            else f"{short_names.get(c, c)}\n{mult_l:.1f}× lat. | {mult_c:.1f}× custo"
        )
        ax3.annotate(
            tag,
            xy=(m_val, c_val),
            xytext=offset,
            textcoords="offset points",
            ha=ha,
            va="bottom" if offset[1] > 0 else "top",
            fontsize=8,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#cccccc", alpha=0.9),
        )

    ax3.set_yscale("log")
    ax3.set_title("Trade-off Latência × Custo (piloto)")
    ax3.set_xlabel("Latência mediana (s)")
    ax3.set_ylabel("Custo por 1.000 decisões (USD, log)")
    ax3.set_xlim(0.25, max(meds) * 1.25)
    ax3.set_ylim(min(costs) * 0.45, max(costs) * 3.0)
    ax3.grid(True, which="both", linestyle="--", alpha=0.35)
    ax3.annotate(
        "← mais rápido e mais barato",
        xy=(0.28, min(costs) * 0.55),
        fontsize=7.8,
        color="#2b7bba",
        style="italic",
    )

    fig.suptitle(
        "Comparativo Custo × Latência no Piloto (A vs. B vs. C — 5 itens, n=15 chamadas sequenciais/condição)",
        fontsize=12,
        y=1.02,
    )
    fig.tight_layout()
    fig.savefig(fig_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return fig_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Calcula métricas de custo e latência.")
    parser.add_argument("--pilot", action="store_true", help="Analisar arquivos *_piloto.jsonl")
    args = parser.parse_args()

    df = load_raw_records(include_pilot=args.pilot)
    if df.empty:
        print("Nenhum registro encontrado em results/raw/.")
        return 1

    lat_cond, lat_prim = compute_latency_tables(df)
    save_table(lat_cond, "latencia_por_condicao")
    save_table(lat_prim, "latencia_por_primitivo")

    tp_df = compute_throughput_table()
    if not tp_df.empty:
        save_table(tp_df, "throughput_concorrente")

    cost_cond, cost_prim = compute_cost_tables(df)
    save_table(cost_cond, "custo_por_condicao")
    save_table(cost_prim, "custo_por_primitivo")

    saldo_df = compute_balance_reconciliation(df)
    save_table(saldo_df, "conferencia_saldo")

    fig_path = plot_latency(df)

    # Se existirem arquivos de piloto (*_piloto.jsonl), gera também tabela e gráfico comparativos do piloto (A, B, C)
    pilot_fig_path = None
    if not args.pilot:
        df_p = load_raw_records(include_pilot=True)
        if not df_p.empty:
            p_lat, _ = compute_latency_tables(df_p)
            p_cost, _ = compute_cost_tables(df_p)
            p_merged = p_lat.merge(
                p_cost[
                    [
                        "condicao",
                        "tokens_in_medio",
                        "tokens_out_medio",
                        "custo_medido_total_usd",
                        "custo_medido_por_1k_usd",
                        "custo_estimado_por_1k_usd",
                        "divergencia_pct",
                    ]
                ],
                on="condicao",
                how="left",
            )
            save_table(p_merged, "piloto_custo_latencia_ABC")
            pilot_fig_path = plot_pilot_cost_latency(p_merged)

    print("Tabelas de latência e custo salvas em:", TABLES_DIR)
    if fig_path:
        print("Gráfico salvo em:", fig_path)
    if pilot_fig_path:
        print("Gráfico comparativo do piloto salvo em:", pilot_fig_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
