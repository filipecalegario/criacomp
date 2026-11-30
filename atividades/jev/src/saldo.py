"""Registro e conferência de saldo/uso da conta OpenRouter antes e depois do experimento.

Tenta consultar:
1. GET /api/v1/credits (requer OPENROUTER_MANAGEMENT_KEY)
2. GET /api/v1/key (aceita OPENROUTER_API_KEY padrão)
Se nenhum retornar saldo total da conta, permite registrar os valores do painel manualmente.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from config import (
    BASE_DIR,
    OPENROUTER_CREDITS_URL,
    OPENROUTER_KEY_URL,
    RESULTS_DIR,
)

load_dotenv(BASE_DIR / ".env", override=False)

SALDO_LOG = RESULTS_DIR / "saldo_snapshots.jsonl"


def fetch_key_info(api_key: str) -> dict[str, Any] | None:
    try:
        r = requests.get(
            OPENROUTER_KEY_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=15,
        )
        if r.ok:
            data = r.json().get("data", r.json())
            return {
                k: data.get(k)
                for k in (
                    "limit",
                    "limit_remaining",
                    "usage",
                    "usage_daily",
                    "usage_weekly",
                    "usage_monthly",
                    "is_free_tier",
                )
            }
        return {"http_status": r.status_code, "error": r.text[:200]}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def fetch_credits_info(mgmt_key: str) -> dict[str, Any] | None:
    try:
        r = requests.get(
            OPENROUTER_CREDITS_URL,
            headers={"Authorization": f"Bearer {mgmt_key}"},
            timeout=15,
        )
        if r.ok:
            return r.json().get("data", r.json())
        return {"http_status": r.status_code, "error": r.text[:200]}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def record_snapshot(
    momento: str,
    *,
    painel_saldo_usd: float | None = None,
    painel_uso_usd: float | None = None,
    nota: str = "",
) -> dict[str, Any]:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    mgmt_key = os.getenv("OPENROUTER_MANAGEMENT_KEY", "").strip()

    snap: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "momento": momento,
        "key_endpoint": fetch_key_info(api_key) if api_key else None,
        "credits_endpoint": fetch_credits_info(mgmt_key) if mgmt_key else None,
        "painel_saldo_usd": painel_saldo_usd,
        "painel_uso_usd": painel_uso_usd,
        "nota": nota,
    }

    SALDO_LOG.parent.mkdir(parents=True, exist_ok=True)
    with SALDO_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(snap, ensure_ascii=False) + "\n")
    return snap


def main() -> int:
    parser = argparse.ArgumentParser(description="Registra snapshot de saldo/uso no OpenRouter.")
    parser.add_argument("--momento", required=True, help="Rótulo do snapshot (ex.: antes_piloto, antes_escala, depois_escala)")
    parser.add_argument("--painel-saldo", type=float, default=None, help="Saldo em USD lido manualmente no painel do OpenRouter")
    parser.add_argument("--painel-uso", type=float, default=None, help="Uso acumulado em USD lido manualmente no painel")
    parser.add_argument("--nota", default="", help="Observação opcional")
    args = parser.parse_args()

    snap = record_snapshot(
        args.momento,
        painel_saldo_usd=args.painel_saldo,
        painel_uso_usd=args.painel_uso,
        nota=args.nota,
    )
    print(json.dumps(snap, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
