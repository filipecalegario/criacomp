"""Clientes para as condições A (Jev), B (LLM pequeno) e C (LLM maior) no OpenRouter.

- Condição A: `requests` chamando `POST https://openrouter.ai/api/alpha/decisions`
- Condições B e C: SDK `openai` apontando para `https://openrouter.ai/api/v1`
  com `temperature=0` e Structured Outputs (JSON Schema estrito).
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any

import requests
from dotenv import load_dotenv
from openai import APIStatusError, OpenAI

from config import (
    BASE_DIR,
    MODELS,
    OPENROUTER_API_V1_BASE,
    OPENROUTER_DECISIONS_URL,
    SEED,
    build_jev_question,
    build_llm_messages_and_schema,
    format_item_state,
)

# Carrega .env local do experimento (sem sobrescrever variáveis já exportadas)
load_dotenv(BASE_DIR / ".env", override=False)


def _get_api_key() -> str:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY não encontrada. Configure atividades/jev/.env ou a variável de ambiente."
        )
    return api_key


def _extra_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    site_url = os.getenv("OPENROUTER_SITE_URL", "").strip()
    app_name = os.getenv("OPENROUTER_APP_NAME", "").strip()
    if site_url:
        headers["HTTP-Referer"] = site_url
    if app_name:
        headers["X-Title"] = app_name
    return headers


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp_01(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, f))


def _parse_jev_answer(primitivo: str, answer: dict[str, Any]) -> tuple[Any, float | None]:
    """Extrai (decisao, confianca) da resposta do Jev conforme NOTAS.md."""
    if primitivo == "choice":
        return answer.get("choice"), _clamp_01(answer.get("confidence"))

    if primitivo in ("score", "score3"):
        max_level = 2 if primitivo == "score3" else 4
        raw_score = answer.get("score")
        decisao = None
        if raw_score is not None:
            decisao = max(0, min(max_level, int(round(float(raw_score)))))
        return decisao, _clamp_01(answer.get("confidence"))

    if primitivo == "noul":
        p = answer.get("noul")
        if p is None:
            return None, None
        p_float = _clamp_01(p)
        assert p_float is not None
        decisao = p_float >= 0.5
        # Fórmula oficial de docs.typesafe.ai/confidence.md para escala [0, 1] equivalente a Choice: |2p - 1|
        confianca = abs(2.0 * p_float - 1.0)
        return decisao, _clamp_01(confianca)

    raise ValueError(f"Primitivo desconhecido: {primitivo}")


def call_condition_a(
    item: dict[str, Any],
    primitivo: str,
    *,
    model_override: str | None = None,
    choice_order: list[str] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Executa uma chamada à condição A (Jev via POST /api/alpha/decisions)."""
    api_key = _get_api_key()
    model_id = model_override or MODELS["A"].model_id
    state = format_item_state(item)
    question = build_jev_question(primitivo, choice_order=choice_order)
    payload = {
        "model": model_id,
        "state": state,
        "questions": {primitivo: question},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        **_extra_headers(),
    }

    t0 = time.perf_counter()
    status_http: int | None = None
    erro: str | None = None
    raw_body: Any = None
    modelo_retornado: str | None = None
    decisao: Any = None
    confianca: float | None = None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    custo_reportado_usd: float | None = None
    generation_id: str | None = None

    try:
        resp = requests.post(
            OPENROUTER_DECISIONS_URL,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
        latencia_s = time.perf_counter() - t0
        status_http = resp.status_code
        try:
            raw_body = resp.json()
        except ValueError:
            raw_body = resp.text

        if resp.ok and isinstance(raw_body, dict):
            generation_id = raw_body.get("id")
            modelo_retornado = raw_body.get("model")
            answers = raw_body.get("answers", {})
            answer_obj = answers.get(primitivo, {})
            if answer_obj:
                decisao, confianca = _parse_jev_answer(primitivo, answer_obj)
            else:
                erro = f"Resposta sem answers['{primitivo}']"

            usage = raw_body.get("usage") or {}
            tokens_entrada = usage.get("input_tokens", usage.get("prompt_tokens"))
            tokens_saida = usage.get("output_tokens", usage.get("completion_tokens"))
            if usage.get("cost") is not None:
                custo_reportado_usd = float(usage["cost"])
        else:
            if isinstance(raw_body, dict) and "error" in raw_body:
                err_obj = raw_body["error"]
                erro = err_obj.get("message", str(err_obj)) if isinstance(err_obj, dict) else str(err_obj)
            else:
                erro = f"HTTP {status_http}: {str(raw_body)[:400]}"
    except Exception as exc:
        latencia_s = time.perf_counter() - t0
        erro = f"{type(exc).__name__}: {exc}"

    return {
        "timestamp_utc": _utc_now_iso(),
        "condicao": "A",
        "modelo_solicitado": model_id,
        "modelo_retornado": modelo_retornado,
        "item_id": item["id"],
        "primitivo": primitivo,
        "prompt_enviado": payload,
        "resposta_bruta": raw_body,
        "decisao": decisao,
        "confianca": confianca,
        "tokens_entrada": tokens_entrada,
        "tokens_saida": tokens_saida,
        "custo_reportado_usd": custo_reportado_usd,
        "generation_id": generation_id,
        "latencia_s": latencia_s,
        "status_http": status_http,
        "erro": erro,
    }


def _call_llm_condition(
    condicao: str,
    item: dict[str, Any],
    primitivo: str,
    *,
    choice_order: list[str] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Executa uma chamada às condições B ou C via SDK OpenAI apontando para o OpenRouter."""
    api_key = _get_api_key()
    cfg = MODELS[condicao]
    messages, json_schema = build_llm_messages_and_schema(
        item, primitivo, choice_order=choice_order
    )

    client = OpenAI(
        api_key=api_key,
        base_url=OPENROUTER_API_V1_BASE,
        default_headers=_extra_headers() or None,
        timeout=timeout,
        max_retries=0,  # Retries controlados explicitamente pelo runner do experimento
    )

    request_snapshot = {
        "model": cfg.model_id,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 128,
        "seed": SEED,
        "response_format": {"type": "json_schema", "json_schema": json_schema},
    }

    t0 = time.perf_counter()
    status_http: int | None = None
    erro: str | None = None
    raw_body: Any = None
    modelo_retornado: str | None = None
    decisao: Any = None
    confianca: float | None = None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    custo_reportado_usd: float | None = None
    generation_id: str | None = None

    try:
        completion = client.chat.completions.create(
            model=cfg.model_id,
            messages=messages,  # type: ignore[arg-type]
            temperature=0,
            max_tokens=128,
            seed=SEED,
            response_format={
                "type": "json_schema",
                "json_schema": json_schema,
            },  # type: ignore[arg-type]
        )
        latencia_s = time.perf_counter() - t0
        status_http = 200
        raw_body = completion.model_dump()
        generation_id = raw_body.get("id")
        modelo_retornado = raw_body.get("model")

        usage = raw_body.get("usage") or {}
        tokens_entrada = usage.get("prompt_tokens")
        tokens_saida = usage.get("completion_tokens")
        if usage.get("cost") is not None:
            custo_reportado_usd = float(usage["cost"])

        content = completion.choices[0].message.content if completion.choices else None
        if not content:
            erro = "Resposta sem conteúdo em choices[0].message.content"
        else:
            parsed = json.loads(content)
            confianca = _clamp_01(parsed.get("confianca"))
            if primitivo == "choice":
                decisao = parsed.get("opcao")
            elif primitivo in ("score", "score3"):
                decisao = parsed.get("nivel")
            elif primitivo == "noul":
                decisao = parsed.get("bool")
    except APIStatusError as exc:
        latencia_s = time.perf_counter() - t0
        status_http = exc.status_code
        raw_body = exc.body
        erro = f"APIStatusError ({exc.status_code}): {exc.message}"
    except Exception as exc:
        latencia_s = time.perf_counter() - t0
        erro = f"{type(exc).__name__}: {exc}"

    return {
        "timestamp_utc": _utc_now_iso(),
        "condicao": condicao,
        "modelo_solicitado": cfg.model_id,
        "modelo_retornado": modelo_retornado,
        "item_id": item["id"],
        "primitivo": primitivo,
        "prompt_enviado": request_snapshot,
        "resposta_bruta": raw_body,
        "decisao": decisao,
        "confianca": confianca,
        "tokens_entrada": tokens_entrada,
        "tokens_saida": tokens_saida,
        "custo_reportado_usd": custo_reportado_usd,
        "generation_id": generation_id,
        "latencia_s": latencia_s,
        "status_http": status_http,
        "erro": erro,
    }


def call_condition_b(
    item: dict[str, Any],
    primitivo: str,
    *,
    choice_order: list[str] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Executa uma chamada à condição B (LLM pequeno/barato)."""
    return _call_llm_condition("B", item, primitivo, choice_order=choice_order, timeout=timeout)


def call_condition_c(
    item: dict[str, Any],
    primitivo: str,
    *,
    choice_order: list[str] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Executa uma chamada à condição C (LLM maior)."""
    return _call_llm_condition("C", item, primitivo, choice_order=choice_order, timeout=timeout)


def call_decision(
    condicao: str,
    item: dict[str, Any],
    primitivo: str,
    *,
    model_override: str | None = None,
    choice_order: list[str] | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Despachante unificado para as condições A, B e C."""
    if condicao == "A":
        return call_condition_a(
            item,
            primitivo,
            model_override=model_override,
            choice_order=choice_order,
            timeout=timeout,
        )
    if condicao == "B":
        return call_condition_b(item, primitivo, choice_order=choice_order, timeout=timeout)
    if condicao == "C":
        return call_condition_c(item, primitivo, choice_order=choice_order, timeout=timeout)
    raise ValueError(f"Condição desconhecida: {condicao}")


def run_smoke_test() -> int:
    """Testa acesso nas 3 condições (A com os 3 primitivos, B e C com 1 chamada cada)."""
    import csv

    from config import ITENS_CSV

    with ITENS_CSV.open(encoding="utf-8") as f:
        first_item = next(csv.DictReader(f))

    print(f"Smoke test com item: {first_item['id']} — {first_item['titulo']}")
    tests = [
        ("A", "choice"),
        ("A", "score"),
        ("A", "noul"),
        ("B", "choice"),
        ("C", "choice"),
    ]
    had_error = False
    for cond, prim in tests:
        res = call_decision(cond, first_item, prim)
        print(
            f"[{cond} | {prim:6s}] status={res['status_http']} "
            f"model={res['modelo_retornado']} decisao={res['decisao']!r} "
            f"conf={res['confianca']} in={res['tokens_entrada']} out={res['tokens_saida']} "
            f"cost=${res['custo_reportado_usd']} lat={res['latencia_s']:.3f}s "
            f"gen_id={res['generation_id']} erro={res['erro']}"
        )
        if res["erro"]:
            had_error = True
    return 1 if had_error else 0


if __name__ == "__main__":
    raise SystemExit(run_smoke_test())
