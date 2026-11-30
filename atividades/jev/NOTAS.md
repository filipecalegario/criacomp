# Notas técnicas de API

Referências verificadas em **30/11/2026** nas documentações da TypeSafe AI e do OpenRouter:
- `https://docs.typesafe.ai` (`primitives/choice.md`, `primitives/score.md`, `primitives/noul.md`, `confidence.md`)
- `https://openrouter.ai/docs/guides/community/jev-tutorial.md`
- `https://openrouter.ai/docs/api/api-reference/alphadecisions/submit-a-decisions-request.md`
- `https://openrouter.ai/docs/cookbook/administration/usage-accounting.md`
- `https://openrouter.ai/typesafe/jev-1.13`
- Catálogo público: `GET https://openrouter.ai/api/v1/models`

## 1. Endpoints do Jev no OpenRouter

O `typesafe/jev-1.13` não é um modelo de chat completions e retorna HTTP `400` em `POST /api/v1/chat/completions`.

No OpenRouter, há dois endpoints compatíveis:
1. **Decisions API (usada neste projeto):** `POST https://openrouter.ai/api/alpha/decisions` com `Authorization: Bearer $OPENROUTER_API_KEY` e `Content-Type: application/json`.
2. **System One API (compatível com o SDK da TypeSafe):** `POST https://openrouter.ai/api/v1/systemone`.

O modelo `typesafe/jev-1.13` não aparece em `GET /api/v1/models` (que lista apenas `typesafe/jev-router`), mas tem página própria em `https://openrouter.ai/typesafe/jev-1.13`.

## 2. Formato de requisição (`POST /api/alpha/decisions`)

O corpo JSON leva três campos na raiz:
- `model` (`string`): identificador fixo (`"typesafe/jev-1.13"`) ou alias (`"~typesafe/jev-latest"`).
- `state` (`string | object | array`): conteúdo avaliado.
- `questions` (`object`): mapa `{ "<question_id>": { ... } }`. O `question_id` não é visto pelo modelo; serve apenas como chave em `answers`.

### Primitivos usados

**`choice`** — escolhe uma opção entre categorias discretas não ordenadas (`criteria` envia chave e descrição ao modelo):
```json
{
  "type": "choice",
  "instructions": "Qual categoria melhor descreve esta notícia?",
  "criteria": {
    "geracao_texto": "Descrição...",
    "geracao_imagem_musica": "Descrição...",
    "avaliacao_criatividade": "Descrição...",
    "etica_direito_autoral": "Descrição...",
    "outro": "Descrição..."
  }
}
```

**`score`** — posiciona o item em uma escala ordenada de 2 a 10 níveis (`criteria` é uma lista indexada a partir de `0`):
```json
{
  "type": "score",
  "instructions": "Qual a relevância desta notícia para a disciplina?",
  "criteria": [
    "0 - Irrelevante...",
    "1 - Baixa...",
    "2 - Moderada..."
  ]
}
```

**`noul`** — avalia uma proposição binária sim/não (`criteria` opcional com chaves `"true"` e `"false"`):
```json
{
  "type": "noul",
  "instructions": "Vale levar esta notícia para discussão em aula?",
  "criteria": {
    "true": "Critério para sim...",
    "false": "Critério para não..."
  }
}
```

## 3. Formato de resposta (`POST /api/alpha/decisions`)

Exemplo da documentação oficial (`jev-tutorial.md`):

```json
{
  "id": "gen-dec-1790015143-AIaTutprXsJ5EwohRSjb",
  "model": "typesafe/jev-1.13-20260917",
  "provider": "TypeSafe",
  "answers": {
    "is_bug": { "type": "noul", "noul": 0.96 },
    "team": {
      "type": "choice",
      "choice": "payments",
      "confidence": 0.67,
      "probabilities": { "payments": 0.78, "frontend": 0.22, "account": 0 }
    },
    "urgency": {
      "type": "score",
      "score": 1.99,
      "confidence": 0.99,
      "probabilities": { "0": 0, "1": 0, "2": 1 }
    }
  },
  "usage": {
    "input_tokens": 476,
    "output_tokens": 70,
    "cost": 0.000019992
  }
}
```

Detalhes relevantes na leitura da resposta:
- `id` é o `generation_id` no OpenRouter.
- `model` traz o snapshot datado efetivamente usado (ex.: `typesafe/jev-1.13-20260917`), útil para detectar quando o alias `~typesafe/jev-latest` muda de versão.
- Em `score`, o campo `score` é a média ponderada pelas probabilidades (float entre `0` e `n-1`). Em `src/clients.py`, o nível discreto é obtido com `int(round(score))` limitado ao intervalo válido.

## 4. Cálculo de confiança

Segundo `docs.typesafe.ai/confidence.md`, a confiança é derivada de `probabilities`:

1. **`choice`** retorna `confidence` em `[0, 1]`:
   $$\text{confidence} = \frac{p_{\max} - \frac{1}{n}}{1 - \frac{1}{n}}$$
2. **`score`** retorna `confidence` em `[0, 1]`:
   $$\text{confidence} = \max\left(0,\ 1 - \frac{\sum_i p_i \, |i - m|}{\text{MAD}_{\text{unif}}}\right), \quad \text{MAD}_{\text{unif}} = \frac{1}{n} \sum_{i=0}^{n-1} \left| i - \frac{n - 1}{2} \right|$$
   onde $m$ é o nível mais provável (`argmax`).
3. **`noul`** retorna apenas $p = P(\text{sim}) \in [0, 1]$:
   - Decisão binária padrão: `p >= 0.5`.
   - Para colocar `noul` na mesma escala `[0, 1]` de `choice` (onde `0` é incerteza máxima em $p=0{,}5$ e `1` é certeza máxima em $p=0$ ou $p=1$), `src/clients.py` calcula $\text{confidence}_{\text{noul}} = |2p - 1|$.
   - Na análise de limiar (`src/metrics_quality.py`), usa-se a probabilidade da classe predita $\max(p, 1-p) \in [0.5, 1]$ nos cortes `0.5`, `0.6`, `0.7`, `0.8` e `0.9`. A resposta bruta completa fica preservada nos arquivos JSONL.

## 5. Uso, custo e conferência de saldo

- **Decisions API (`A`):** retorna `usage.input_tokens`, `usage.output_tokens` e `usage.cost` (em USD). No exemplo acima, `476 * $0.042 / 1_000_000 = $0.000019992`, confirmando cobrança apenas sobre tokens de entrada.
- **Chat Completions (`B` e `C`):** o OpenRouter inclui `usage` (`prompt_tokens`, `completion_tokens`, `cost`) automaticamente.
- **Fallback por geração:** `GET https://openrouter.ai/api/v1/generation?id=<generation_id>` retorna `total_cost` caso `cost` não venha inline.
- **Saldo e uso acumulado:** `GET /api/v1/credits` requer uma *Management API key* (`OPENROUTER_MANAGEMENT_KEY`); com chave comum (`OPENROUTER_API_KEY`), `src/saldo.py` consulta `GET /api/v1/key` (campo `usage`) e permite registrar valores do painel manualmente.

## 6. Preços de referência (30/11/2026)

| Condição | Modelo | Endpoint | Entrada (USD / 1M) | Saída (USD / 1M) | Fonte |
|---|---|---|---:|---:|---|
| A | `typesafe/jev-1.13` | `/api/alpha/decisions` | `$0.042` | `$0.00` | `openrouter.ai/typesafe/jev-1.13` |
| B | `openai/gpt-4.1-nano` | `/api/v1/chat/completions` | `$0.10` | `$0.40` | `GET /api/v1/models` |
| C | `openai/gpt-4.1` | `/api/v1/chat/completions` | `$2.00` | `$8.00` | `GET /api/v1/models` |
