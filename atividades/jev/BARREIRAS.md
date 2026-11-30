# Barreiras e restrições

Problemas técnicos, limites de acesso e restrições de orçamento encontrados durante o desenvolvimento e a execução do experimento.

| Data (UTC) | Fase | Categoria | Evidência / erro | Impacto | Solução adotada |
|---|---|---|---|---|---|
| 2026-11-30 | Levantamento | Catálogo da API | `GET https://openrouter.ai/api/v1/models` lista apenas `typesafe/jev-router` e omite `typesafe/jev-1.13` | Impediu consulta automática do preço de A via `/models` | Preço e especificações de `typesafe/jev-1.13` obtidos na página do modelo (`openrouter.ai/typesafe/jev-1.13`) e no tutorial oficial (`jev-tutorial.md`). |
| 2026-11-30 | Levantamento | Permissão de endpoint | `GET https://openrouter.ai/api/v1/credits` exige uma *Management API key* e recusa chaves comuns de inferência | Não foi possível consultar saldo total direto com `OPENROUTER_API_KEY` | `src/saldo.py` consulta `GET /api/v1/key` (que retorna `usage` com a chave comum), aceita `OPENROUTER_MANAGEMENT_KEY` se configurada e permite registro manual do painel. |
| 2026-11-30 | Smoke test | Pré-reserva de créditos (HTTP 402) | `APIStatusError (402): This request requires more credits, or fewer max_tokens. You requested up to 65536 tokens, but can only afford 5000.` | Falha inicial na condição C (`openai/gpt-4.1`) quando `max_tokens` não estava limitado | Definido `max_tokens=128` nas chamadas de B e C (a saída JSON usa ~30 tokens). |
| 2026-11-30 | Execução em escala | Orçamento da conta | Conta em `is_free_tier: true` com crédito limitado; rodar B e C nos 82 itens com repetições excederia o saldo disponível | Condições B (`openai/gpt-4.1-nano`) e C (`openai/gpt-4.1`) não rodaram em escala completa | Condição A (`typesafe/jev-1.13` + alias `~typesafe/jev-latest`) executada nos 82 itens completos; B e C mantidas apenas com o piloto de 5 itens (15 chamadas por condição) como referência. |
