"""Execução do experimento Jev vs. LLM comum com append-only JSONL, retomada e retries.

Modos disponíveis:
- `estimate`: calcula e imprime o número de chamadas e custo estimado (sem fazer chamadas)
- `pilot`: executa um piloto com 5 itens (1 repetição, modo sequencial) nas condições A, B e C
- `full`: executa o experimento completo (sequencial + concorrente + variações + alias check)
- `variations`: executa apenas as variações (ordem embaralhada, score3, alias ~typesafe/jev-latest)
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from clients import call_decision
from config import (
    CONCORRENCIA_WORKERS,
    ITENS_CSV,
    JEV_ALIAS_MODEL,
    MAX_RETRIES,
    MODELS,
    RAW_DIR,
    REPETICOES_BASE,
    RESULTS_DIR,
    SEED,
    WARMUP_CALLS_PER_CONDITION,
    get_choice_permutations,
)

BASE_PRIMITIVES = ["choice", "score", "noul"]
WALLCLOCK_LOG = RESULTS_DIR / "passadas_wallclock.jsonl"


def load_items() -> list[dict[str, Any]]:
    with ITENS_CSV.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def raw_path_for(condicao: str, *, pilot: bool = False) -> Path:
    suffix = "_piloto" if pilot else ""
    return RAW_DIR / f"{condicao}{suffix}.jsonl"


def record_key(rec: dict[str, Any]) -> tuple[Any, ...]:
    """Chave única para retomada (pula chamadas já concluídas com sucesso ou falha definitiva)."""
    return (
        rec.get("condicao"),
        rec.get("modelo_solicitado"),
        rec.get("item_id"),
        rec.get("primitivo"),
        rec.get("repeticao"),
        rec.get("variante"),
        rec.get("modo_execucao"),
        bool(rec.get("aquecimento")),
    )


def load_completed_keys(path: Path) -> set[tuple[Any, ...]]:
    keys: set[tuple[Any, ...]] = set()
    if not path.exists():
        return keys
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            # Pula se foi concluída sem erro, ou se esgotou retries e não é uma tentativa intermediária
            if not rec.get("tentativa_intermediaria", False):
                keys.add(record_key(rec))
    return keys


def is_retryable(res: dict[str, Any]) -> bool:
    status = res.get("status_http")
    erro = (res.get("erro") or "").lower()
    if status == 402:
        return False  # Sem crédito: não faz sentido insistir em loop
    if status in (429, 500, 502, 503, 504):
        return True
    if status is None and erro:
        return True  # Erro de rede/timeout
    return False


def execute_with_retries(
    *,
    condicao: str,
    item: dict[str, Any],
    primitivo: str,
    repeticao: int,
    variante: str,
    modo_execucao: str,
    aquecimento: bool,
    model_override: str | None = None,
    choice_order: list[str] | None = None,
    writer_lock: threading.Lock,
    out_path: Path,
) -> dict[str, Any]:
    """Executa uma chamada com até MAX_RETRIES tentativas e backoff exponencial.

    Registra cada tentativa intermediária com erro e a tentativa final em `out_path`.
    """
    last_record: dict[str, Any] = {}
    for tentativa in range(1, MAX_RETRIES + 1):
        res = call_decision(
            condicao,
            item,
            primitivo,
            model_override=model_override,
            choice_order=choice_order,
        )
        res["repeticao"] = repeticao
        res["variante"] = variante
        res["modo_execucao"] = modo_execucao
        res["aquecimento"] = aquecimento
        res["tentativa"] = tentativa

        will_retry = bool(res.get("erro")) and tentativa < MAX_RETRIES and is_retryable(res)
        res["tentativa_intermediaria"] = will_retry

        with writer_lock:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with out_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(res, ensure_ascii=False) + "\n")

        last_record = res
        if not will_retry:
            break
        backoff = 2 ** (tentativa - 1)
        time.sleep(backoff)

    return last_record


def build_base_jobs(
    items: list[dict[str, Any]],
    *,
    repeticoes: int,
    modo_execucao: str,
    include_warmup: bool = True,
) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    if include_warmup:
        for idx in range(min(WARMUP_CALLS_PER_CONDITION, len(items))):
            jobs.append(
                {
                    "item": items[idx],
                    "primitivo": BASE_PRIMITIVES[idx % len(BASE_PRIMITIVES)],
                    "repeticao": 0,
                    "variante": "warmup",
                    "modo_execucao": modo_execucao,
                    "aquecimento": True,
                    "model_override": None,
                    "choice_order": None,
                }
            )
    for rep in range(1, repeticoes + 1):
        for item in items:
            for prim in BASE_PRIMITIVES:
                jobs.append(
                    {
                        "item": item,
                        "primitivo": prim,
                        "repeticao": rep,
                        "variante": "base",
                        "modo_execucao": modo_execucao,
                        "aquecimento": False,
                        "model_override": None,
                        "choice_order": None,
                    }
                )
    return jobs


def select_variation_subset(items: list[dict[str, Any]], n: int = 20) -> list[dict[str, Any]]:
    """Seleciona subconjunto estratificado/determinístico de ~20 itens (incluindo fronteira)."""
    rng = random.Random(SEED)
    fronteira = [it for it in items if str(it.get("fronteira_proposital")) == "1"]
    normais = [it for it in items if str(it.get("fronteira_proposital")) != "1"]
    rng.shuffle(fronteira)
    rng.shuffle(normais)
    n_front = min(len(fronteira), max(5, n // 3))
    chosen = fronteira[:n_front] + normais[: max(0, n - n_front)]
    chosen.sort(key=lambda x: x["id"])
    return chosen


def build_variation_jobs(
    items: list[dict[str, Any]],
    condicao: str,
    *,
    n_subset: int = 20,
    n_alias: int = 10,
) -> list[dict[str, Any]]:
    subset = select_variation_subset(items, n=n_subset)
    perms = get_choice_permutations(SEED)
    jobs: list[dict[str, Any]] = []

    # 1. Viés de posição no Choice (3 permutações fixas)
    for perm_name, perm_keys in perms.items():
        for item in subset:
            jobs.append(
                {
                    "item": item,
                    "primitivo": "choice",
                    "repeticao": 1,
                    "variante": perm_name,
                    "modo_execucao": "sequencial",
                    "aquecimento": False,
                    "model_override": None,
                    "choice_order": perm_keys,
                }
            )

    # 2. Granularidade do Score (3 níveis vs. 5 níveis)
    for item in subset:
        jobs.append(
            {
                "item": item,
                "primitivo": "score3",
                "repeticao": 1,
                "variante": "score3",
                "modo_execucao": "sequencial",
                "aquecimento": False,
                "model_override": None,
                "choice_order": None,
            }
        )

    # 3. Checagem de alias (~typesafe/jev-latest) apenas na condição A
    if condicao == "A":
        for item in subset[:n_alias]:
            jobs.append(
                {
                    "item": item,
                    "primitivo": "choice",
                    "repeticao": 1,
                    "variante": "alias_latest",
                    "modo_execucao": "sequencial",
                    "aquecimento": False,
                    "model_override": JEV_ALIAS_MODEL,
                    "choice_order": None,
                }
            )

    return jobs


def run_job_list(
    condicao: str,
    jobs: list[dict[str, Any]],
    *,
    out_path: Path,
    workers: int,
    passada_label: str,
) -> dict[str, Any]:
    completed = load_completed_keys(out_path)
    pending: list[dict[str, Any]] = []
    for j in jobs:
        key = (
            condicao,
            j["model_override"] or MODELS[condicao].model_id,
            j["item"]["id"],
            j["primitivo"],
            j["repeticao"],
            j["variante"],
            j["modo_execucao"],
            bool(j["aquecimento"]),
        )
        if key not in completed:
            pending.append(j)

    skipped = len(jobs) - len(pending)
    print(
        f"[{condicao} | {passada_label}] total={len(jobs)} | pulados={skipped} | "
        f"pendentes={len(pending)} | workers={workers}"
    )

    if not pending:
        return {"condicao": condicao, "passada": passada_label, "executados": 0, "erros": 0, "wall_s": 0.0}

    writer_lock = threading.Lock()
    ok_count = 0
    err_count = 0
    err_402 = 0
    t_wall0 = time.perf_counter()

    if workers <= 1:
        for idx, j in enumerate(pending, start=1):
            rec = execute_with_retries(
                condicao=condicao,
                item=j["item"],
                primitivo=j["primitivo"],
                repeticao=j["repeticao"],
                variante=j["variante"],
                modo_execucao=j["modo_execucao"],
                aquecimento=j["aquecimento"],
                model_override=j["model_override"],
                choice_order=j["choice_order"],
                writer_lock=writer_lock,
                out_path=out_path,
            )
            if rec.get("erro"):
                err_count += 1
                if rec.get("status_http") == 402:
                    err_402 += 1
                    print(f"  [!] HTTP 402 em {condicao}: interrompendo passada para evitar desperdício.")
                    break
            else:
                ok_count += 1
            if idx % 25 == 0 or idx == len(pending):
                print(f"  [{condicao} | {passada_label}] progresso {idx}/{len(pending)} (ok={ok_count}, err={err_count})")
    else:
        # Executa primeiro eventuais aquecimentos sequencialmente, depois concorrentes no pool
        warmups = [j for j in pending if j["aquecimento"]]
        main_jobs = [j for j in pending if not j["aquecimento"]]
        for j in warmups:
            rec = execute_with_retries(
                condicao=condicao,
                item=j["item"],
                primitivo=j["primitivo"],
                repeticao=j["repeticao"],
                variante=j["variante"],
                modo_execucao=j["modo_execucao"],
                aquecimento=j["aquecimento"],
                model_override=j["model_override"],
                choice_order=j["choice_order"],
                writer_lock=writer_lock,
                out_path=out_path,
            )
            if rec.get("erro"):
                err_count += 1
                if rec.get("status_http") == 402:
                    err_402 += 1
                    break
            else:
                ok_count += 1

        # Reinicia relógio de parede após aquecimento para throughput limpo
        t_wall0 = time.perf_counter()
        if err_402 == 0 and main_jobs:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(
                        execute_with_retries,
                        condicao=condicao,
                        item=j["item"],
                        primitivo=j["primitivo"],
                        repeticao=j["repeticao"],
                        variante=j["variante"],
                        modo_execucao=j["modo_execucao"],
                        aquecimento=j["aquecimento"],
                        model_override=j["model_override"],
                        choice_order=j["choice_order"],
                        writer_lock=writer_lock,
                        out_path=out_path,
                    )
                    for j in main_jobs
                ]
                done_n = 0
                for fut in as_completed(futures):
                    rec = fut.result()
                    done_n += 1
                    if rec.get("erro"):
                        err_count += 1
                    else:
                        ok_count += 1
                    if done_n % 25 == 0 or done_n == len(main_jobs):
                        print(
                            f"  [{condicao} | {passada_label}] concorrente {done_n}/{len(main_jobs)} "
                            f"(ok={ok_count}, err={err_count})"
                        )

    wall_s = time.perf_counter() - t_wall0
    summary = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "condicao": condicao,
        "passada": passada_label,
        "workers": workers,
        "ok": ok_count,
        "erros": err_count,
        "wall_s": round(wall_s, 4),
        "throughput_dec_s": round(ok_count / wall_s, 4) if wall_s > 0 else 0.0,
    }
    WALLCLOCK_LOG.parent.mkdir(parents=True, exist_ok=True)
    with WALLCLOCK_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(summary, ensure_ascii=False) + "\n")
    return summary


def estimate_cost(
    n_items: int,
    *,
    reps_seq: int = REPETICOES_BASE,
    reps_conc: int = 1,
    n_var: int = 20,
    n_alias: int = 10,
    pilot_dir: Path | None = RAW_DIR,
) -> None:
    """Calcula estimativa de chamadas e custo usando médias do piloto (se existir) ou fallback."""
    # Fallback conservador baseado no smoke test
    avg_tokens: dict[str, tuple[float, float]] = {
        "A": (665.0, 40.0),
        "B": (590.0, 30.0),
        "C": (590.0, 30.0),
    }

    if pilot_dir is not None:
        for cond in ("A", "B", "C"):
            p = raw_path_for(cond, pilot=True)
            if p.exists():
                ins, outs = [], []
                with p.open(encoding="utf-8") as f:
                    for line in f:
                        rec = json.loads(line)
                        if not rec.get("erro") and rec.get("tokens_entrada") is not None:
                            ins.append(rec["tokens_entrada"])
                            outs.append(rec.get("tokens_saida") or 0)
                if ins:
                    avg_tokens[cond] = (sum(ins) / len(ins), sum(outs) / len(outs))

    print(f"\n=== Estimativa de chamadas e custo (n_itens={n_items}, reps_seq={reps_seq}, reps_conc={reps_conc}, n_var={n_var}) ===")
    total_calls_all = 0
    total_usd_all = 0.0
    for cond in ("A", "B", "C"):
        cfg = MODELS[cond]
        n_seq = WARMUP_CALLS_PER_CONDITION + n_items * len(BASE_PRIMITIVES) * reps_seq
        n_conc = (WARMUP_CALLS_PER_CONDITION + n_items * len(BASE_PRIMITIVES) * reps_conc) if reps_conc > 0 else 0
        n_variations = n_var * 3 + n_var + (n_alias if cond == "A" else 0)
        n_total = n_seq + n_conc + n_variations
        in_avg, out_avg = avg_tokens[cond]
        cost_call = (in_avg * cfg.prompt_price_per_1m + out_avg * cfg.completion_price_per_1m) / 1_000_000.0
        cost_total = n_total * cost_call
        total_calls_all += n_total
        total_usd_all += cost_total
        print(
            f"Condição {cond} ({cfg.model_id:20s}): {n_total:4d} chamadas "
            f"(seq={n_seq}, conc={n_conc}, var={n_variations}) | "
            f"tokens médios={in_avg:.0f} in / {out_avg:.0f} out | "
            f"custo/1k=${cost_call * 1000:.4f} | total estimado=${cost_total:.4f}"
        )
    print(f"TOTAL GERAL: {total_calls_all} chamadas | Custo estimado: ${total_usd_all:.4f} USD\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Runner do experimento Jev vs. LLM comum.")
    parser.add_argument(
        "--mode",
        choices=["estimate", "pilot", "full", "variations"],
        required=True,
        help="Modo de execução.",
    )
    parser.add_argument(
        "--conditions",
        nargs="+",
        default=["A", "B", "C"],
        choices=["A", "B", "C"],
        help="Condições a executar.",
    )
    parser.add_argument("--workers", type=int, default=CONCORRENCIA_WORKERS, help="Workers no modo concorrente.")
    parser.add_argument("--reps-seq", type=int, default=REPETICOES_BASE, help="Repetições na passada sequencial.")
    parser.add_argument("--reps-conc", type=int, default=1, help="Repetições na passada concorrente.")
    parser.add_argument("--pilot-items", type=int, default=5, help="Número de itens no piloto.")
    args = parser.parse_args()

    items = load_items()

    if args.mode == "estimate":
        estimate_cost(len(items), reps_seq=args.reps_seq, reps_conc=args.reps_conc)
        return 0

    if args.mode == "pilot":
        pilot_items = items[: args.pilot_items]
        print(f"=== PILOTO com {len(pilot_items)} itens (1 repetição, sequencial) ===")
        for cond in args.conditions:
            out_path = raw_path_for(cond, pilot=True)
            jobs = build_base_jobs(pilot_items, repeticoes=1, modo_execucao="sequencial", include_warmup=False)
            summary = run_job_list(cond, jobs, out_path=out_path, workers=1, passada_label="piloto_seq")
            print("Resumo piloto:", summary)
        estimate_cost(len(items), reps_seq=args.reps_seq, reps_conc=args.reps_conc)
        return 0

    if args.mode == "full":
        for cond in args.conditions:
            out_path = raw_path_for(cond, pilot=False)
            # Passada 1: sequencial
            jobs_seq = build_base_jobs(items, repeticoes=args.reps_seq, modo_execucao="sequencial", include_warmup=True)
            run_job_list(cond, jobs_seq, out_path=out_path, workers=1, passada_label="base_sequencial")
            # Passada 2: concorrente
            if args.reps_conc > 0:
                jobs_conc = build_base_jobs(items, repeticoes=args.reps_conc, modo_execucao="concorrente", include_warmup=True)
                run_job_list(cond, jobs_conc, out_path=out_path, workers=args.workers, passada_label="base_concorrente")
            # Passada 3: variações
            jobs_var = build_variation_jobs(items, cond)
            run_job_list(cond, jobs_var, out_path=out_path, workers=1, passada_label="variacoes")
        return 0

    if args.mode == "variations":
        for cond in args.conditions:
            out_path = raw_path_for(cond, pilot=False)
            jobs_var = build_variation_jobs(items, cond)
            run_job_list(cond, jobs_var, out_path=out_path, workers=1, passada_label="variacoes")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
