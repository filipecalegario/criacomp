"""Configurações centrais do experimento Jev vs. LLM comum (CriaComp News).

Centraliza modelos, preços de referência (com data de consulta), texto unificado
das perguntas, critérios tipados, permutações fixas por seed e schemas JSON.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Diretórios do experimento
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RESULTS_DIR = BASE_DIR / "results"
RAW_DIR = RESULTS_DIR / "raw"
TABLES_DIR = RESULTS_DIR / "tables"
FIGURES_DIR = RESULTS_DIR / "figures"

ITENS_CSV = DATA_DIR / "itens.csv"
GABARITO_CSV = DATA_DIR / "gabarito.csv"

# Reprodutibilidade
SEED = 42
WARMUP_CALLS_PER_CONDITION = 5
REPETICOES_BASE = 3
CONCORRENCIA_WORKERS = 4
MAX_RETRIES = 3

# Endpoints OpenRouter (verificados em NOTAS.md)
OPENROUTER_DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"
OPENROUTER_API_V1_BASE = "https://openrouter.ai/api/v1"
OPENROUTER_GENERATION_URL = "https://openrouter.ai/api/v1/generation"
OPENROUTER_CREDITS_URL = "https://openrouter.ai/api/v1/credits"
OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"

# Preços de referência consultados em 2026-11-30
PRICING_REFERENCE_DATE = "2026-11-30"


@dataclass(frozen=True)
class ModelConfig:
    condicao: str
    model_id: str
    api_type: str  # "decisions" ou "chat_completions"
    prompt_price_per_1m: float
    completion_price_per_1m: float
    pricing_source: str


MODELS: dict[str, ModelConfig] = {
    "A": ModelConfig(
        condicao="A",
        model_id="typesafe/jev-1.13",
        api_type="decisions",
        prompt_price_per_1m=0.042,
        completion_price_per_1m=0.0,
        pricing_source="https://openrouter.ai/typesafe/jev-1.13 (verificado em 2026-11-30)",
    ),
    "B": ModelConfig(
        condicao="B",
        model_id="openai/gpt-4.1-nano",
        api_type="chat_completions",
        prompt_price_per_1m=0.10,
        completion_price_per_1m=0.40,
        pricing_source="GET https://openrouter.ai/api/v1/models (verificado em 2026-11-30)",
    ),
    "C": ModelConfig(
        condicao="C",
        model_id="openai/gpt-4.1",
        api_type="chat_completions",
        prompt_price_per_1m=2.00,
        completion_price_per_1m=8.00,
        pricing_source="GET https://openrouter.ai/api/v1/models (verificado em 2026-11-30)",
    ),
}

JEV_ALIAS_MODEL = "~typesafe/jev-latest"

# Contexto compartilhado da tarefa de triagem (usado igualmente em A, B e C)
TASK_CONTEXT = (
    "Você está triando links e notícias candidatas para o CriaComp News, "
    "a seção de notícias discutidas no início das aulas da disciplina "
    "Criatividade Computacional: IA Generativa na Prática (IF866 — CIn/UFPE), "
    "que aborda criação multimodal com IA, ferramentas criativas, agentes, "
    "avaliação de sistemas criativos e implicações éticas, autorais e sociais."
)

# Perguntas e critérios unificados (mesmo texto em A, B e C)
CHOICE_INSTRUCTIONS = (
    f"{TASK_CONTEXT} "
    "Qual categoria melhor descreve o tema principal desta notícia?"
)

CHOICE_CRITERIA: dict[str, str] = {
    "geracao_texto": (
        "Notícia focada principalmente em modelos de linguagem (LLMs), "
        "geração de texto, escrita literária, código ou engenharia de prompts."
    ),
    "geracao_imagem_musica": (
        "Notícia focada principalmente em geração ou edição por IA de imagens, "
        "vídeos, animações, música, voz ou áudio."
    ),
    "avaliacao_criatividade": (
        "Notícia focada principalmente em avaliar criatividade humana ou computacional, "
        "benchmarks/rankings de modelos, originalidade ou impacto estético/artístico da IA."
    ),
    "etica_direito_autoral": (
        "Notícia focada principalmente em ética, segurança, privacidade, vigilância, "
        "regulação, trabalho, proveniência/marcas d'água ou direitos autorais ligados à IA."
    ),
    "outro": (
        "Notícia que não se enquadra nas categorias anteriores (por exemplo: hardware/chips, "
        "data centers, negócios/aquisições, política geral, saúde, robótica física ou agentes "
        "gerais sem foco principal nos temas acima)."
    ),
}

SCORE5_INSTRUCTIONS = (
    f"{TASK_CONTEXT} "
    "Qual é o nível de relevância desta notícia para a disciplina Criatividade Computacional (escala de 0 a 4)?"
)

SCORE5_CRITERIA: list[str] = [
    "0 - Irrelevante para a disciplina (tema distante de IA generativa, processos criativos, ferramentas ou seus impactos).",
    "1 - Relevância baixa (menciona IA de forma genérica, corporativa ou em área distante da criação, com pouco gancho para aula).",
    "2 - Relevância moderada (toca em tecnologia ou contexto de IA útil como referência lateral, mas não central para a disciplina).",
    "3 - Relevância alta (relaciona-se claramente com ferramentas generativas, agentes, avaliação ou implicações éticas/sociais da disciplina).",
    "4 - Relevância muito alta (excelente pauta central para abrir a aula: exemplo concreto, debate sobre criatividade humano-IA, nova interface criativa ou questão crítica direta).",
]

SCORE3_INSTRUCTIONS = (
    f"{TASK_CONTEXT} "
    "Qual é o nível de relevância desta notícia para a disciplina Criatividade Computacional (escala de 0 a 2)?"
)

SCORE3_CRITERIA: list[str] = [
    "0 - Baixa relevância (tema distante, corporativo ou genérico demais para a aula de Criatividade Computacional).",
    "1 - Relevância média (contexto útil ou referência lateral para a disciplina, mas não prioritário).",
    "2 - Alta relevância (fortemente alinhado a ferramentas generativas, processos criativos, avaliação ou debates críticos centrais da disciplina).",
]

NOUL_INSTRUCTIONS = (
    f"{TASK_CONTEXT} "
    "Esta notícia vale ser levada para discussão no início da aula de Criatividade Computacional?"
)

NOUL_CRITERIA: dict[str, str] = {
    "true": (
        "Sim — vale apresentar e discutir em aula porque traz exemplo concreto, "
        "ferramenta relevante ou debate instigante sobre criatividade, avaliação ou impactos éticos/culturais da IA."
    ),
    "false": (
        "Não — é pouco pertinente, redundante, técnico-corporativa demais ou "
        "distante do foco da disciplina para ocupar tempo de aula."
    ),
}


def get_choice_permutations(seed: int = SEED) -> dict[str, list[str]]:
    """Retorna 3 permutações determinísticas e distintas da ordem das opções de Choice."""
    base_keys = list(CHOICE_CRITERIA.keys())
    rng = random.Random(seed)
    seen = {tuple(base_keys)}
    perms: dict[str, list[str]] = {}
    idx = 1
    while idx <= 3:
        cand = list(base_keys)
        rng.shuffle(cand)
        key = tuple(cand)
        if key not in seen:
            seen.add(key)
            perms[f"ordem_embaralhada_{idx}"] = cand
            idx += 1
    return perms


def format_item_state(item: dict[str, Any]) -> dict[str, str]:
    """Formata um item do corpus para envio aos modelos.

    IMPORTANTE: nunca inclui `fronteira_proposital` nem metadados de rotulagem.
    """
    return {
        "titulo": str(item["titulo"]).strip(),
        "trecho": str(item["trecho"]).strip(),
        "fonte": str(item["fonte"]).strip(),
        "url": str(item["url"]).strip(),
    }


def build_jev_question(
    primitivo: str,
    *,
    choice_order: list[str] | None = None,
) -> dict[str, Any]:
    """Monta o objeto de pergunta no formato da Decisions API do OpenRouter."""
    if primitivo == "choice":
        keys = choice_order if choice_order is not None else list(CHOICE_CRITERIA.keys())
        criteria = {k: CHOICE_CRITERIA[k] for k in keys}
        return {
            "type": "choice",
            "instructions": CHOICE_INSTRUCTIONS,
            "criteria": criteria,
        }
    if primitivo == "score":
        return {
            "type": "score",
            "instructions": SCORE5_INSTRUCTIONS,
            "criteria": list(SCORE5_CRITERIA),
        }
    if primitivo == "score3":
        return {
            "type": "score",
            "instructions": SCORE3_INSTRUCTIONS,
            "criteria": list(SCORE3_CRITERIA),
        }
    if primitivo == "noul":
        return {
            "type": "noul",
            "instructions": NOUL_INSTRUCTIONS,
            "criteria": dict(NOUL_CRITERIA),
        }
    raise ValueError(f"Primitivo desconhecido: {primitivo}")


def build_llm_messages_and_schema(
    item: dict[str, Any],
    primitivo: str,
    *,
    choice_order: list[str] | None = None,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Monta mensagens e JSON Schema estrito para B e C com o mesmo texto do Jev.

    Formato de saída:
        {"opcao": <str|null>, "nivel": <int|null>, "bool": <bool|null>, "confianca": <float 0-1>}
    """
    state = format_item_state(item)
    item_block = (
        f"Notícia a avaliar:\n"
        f"- Título: {state['titulo']}\n"
        f"- Trecho: {state['trecho']}\n"
        f"- Fonte: {state['fonte']}\n"
        f"- URL: {state['url']}"
    )

    system_msg = (
        "Você é um classificador rigoroso para triagem editorial. "
        "Responda APENAS com um objeto JSON válido seguindo exatamente o schema especificado. "
        "O campo 'confianca' deve ser um número entre 0.0 e 1.0 refletindo sua certeza calibrada "
        "na decisão (0.0 = incerteza máxima / chute, 1.0 = certeza absoluta)."
    )

    if primitivo == "choice":
        keys = choice_order if choice_order is not None else list(CHOICE_CRITERIA.keys())
        options_text = "\n".join(f"- {k}: {CHOICE_CRITERIA[k]}" for k in keys)
        user_msg = (
            f"{CHOICE_INSTRUCTIONS}\n\n"
            f"Opções válidas (escolha exatamente uma):\n{options_text}\n\n"
            f"{item_block}\n\n"
            'Preencha "opcao" com uma das chaves válidas, deixe "nivel" e "bool" como null, '
            'e informe "confianca" entre 0 e 1.'
        )
        schema = {
            "name": "decision_choice",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "opcao": {"type": "string", "enum": keys},
                    "nivel": {"type": "null"},
                    "bool": {"type": "null"},
                    "confianca": {"type": "number"},
                },
                "required": ["opcao", "nivel", "bool", "confianca"],
                "additionalProperties": False,
            },
        }
        return (
            [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}],
            schema,
        )

    if primitivo in ("score", "score3"):
        is_score3 = primitivo == "score3"
        instructions = SCORE3_INSTRUCTIONS if is_score3 else SCORE5_INSTRUCTIONS
        criteria = SCORE3_CRITERIA if is_score3 else SCORE5_CRITERIA
        levels = list(range(len(criteria)))
        levels_text = "\n".join(f"- {desc}" for desc in criteria)
        user_msg = (
            f"{instructions}\n\n"
            f"Níveis ordenados:\n{levels_text}\n\n"
            f"{item_block}\n\n"
            f'Preencha "nivel" com um inteiro de {levels[0]} a {levels[-1]}, '
            'deixe "opcao" e "bool" como null, e informe "confianca" entre 0 e 1.'
        )
        schema = {
            "name": f"decision_{primitivo}",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "opcao": {"type": "null"},
                    "nivel": {"type": "integer", "enum": levels},
                    "bool": {"type": "null"},
                    "confianca": {"type": "number"},
                },
                "required": ["opcao", "nivel", "bool", "confianca"],
                "additionalProperties": False,
            },
        }
        return (
            [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}],
            schema,
        )

    if primitivo == "noul":
        user_msg = (
            f"{NOUL_INSTRUCTIONS}\n\n"
            f"Critérios:\n"
            f"- true (sim): {NOUL_CRITERIA['true']}\n"
            f"- false (não): {NOUL_CRITERIA['false']}\n\n"
            f"{item_block}\n\n"
            'Preencha "bool" com true ou false, deixe "opcao" e "nivel" como null, '
            'e informe "confianca" entre 0 e 1.'
        )
        schema = {
            "name": "decision_noul",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "opcao": {"type": "null"},
                    "nivel": {"type": "null"},
                    "bool": {"type": "boolean"},
                    "confianca": {"type": "number"},
                },
                "required": ["opcao", "nivel", "bool", "confianca"],
                "additionalProperties": False,
            },
        }
        return (
            [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}],
            schema,
        )

    raise ValueError(f"Primitivo desconhecido: {primitivo}")
