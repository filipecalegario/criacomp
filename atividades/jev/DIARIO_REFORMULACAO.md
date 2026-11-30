# Diário de reformulação das perguntas

Registro dos ajustes feitos ao traduzir a triagem do **CriaComp News** para os primitivos tipados (`Choice`, `Score`, `Noul`), junto aos principais padrões de erro observados nos resultados do Jev (`typesafe/jev-1.13`).

As três definições abaixo foram fechadas em `src/config.py` antes da execução das chamadas, preservando os domínios do gabarito manual. Como B e C rodaram apenas no piloto por limite de crédito, o diagnóstico em escala cobre somente a condição A.

## 1. `Choice` — separação de fronteiras entre categorias

- **Antes:** cinco rótulos curtos sem descrição (`geracao_texto`, `geracao_imagem_musica`, `avaliacao_criatividade`, `etica_direito_autoral`, `outro`).
- **Depois:** inclusão de definições exclusivas em `CHOICE_CRITERIA` (`src/config.py`): código e prompts entram em `geracao_texto`; vídeo, voz e áudio em `geracao_imagem_musica`; benchmarks e originalidade em `avaliacao_criatividade`; privacidade, segurança, trabalho e marcas d'água em `etica_direito_autoral`; hardware, negócios, saúde, robótica e agentes gerais em `outro`.
- **Motivo:** a API de `Choice` do Jev envia nome e descrição de cada opção juntos; sem descrições claras, temas híbridos (como vídeo generativo ou agentes de código) ficam ambíguos.
- **Erros remanescentes (Jev, rep. 1, 11 erros em 82 itens):** a troca mais frequente foi `avaliacao_criatividade` classificada como `geracao_imagem_musica` (3 casos, como `item_030` *"AI Video Model Comparison: Text to Video (9 Models)"* e `item_039` *"Will.i.am vê IA como chance de resgatar o lado humano da música"*), indicando disputa entre modalidade de mídia e caráter avaliativo.

## 2. `Score` — âncoras textuais para 0–4 e 0–2

- **Antes:** escala numérica sem descrições ("relevância para a disciplina, 0 a 4" e "0 a 2").
- **Depois:** cada nível recebeu uma âncora ordenada em `SCORE5_CRITERIA` e `SCORE3_CRITERIA`, diferenciando irrelevante (`0`), menção corporativa/genérica (`1`), referência lateral (`2`), alinhamento direto com ferramentas/avaliação/ética da disciplina (`3`) e pauta central de aula (`4`).
- **Motivo:** o primitivo `Score` do Jev requer uma lista ordenada de critérios textuais para estimar a distribuição de probabilidades; sem âncoras, os níveis intermediários (`1`, `2`, `3`) se confundem.
- **Erros remanescentes:** nos 82 itens, o Jev obteve 59,8% de acerto exato em 5 níveis, mas **95,1%** dentro de ±1 nível (apenas 4 desvios acima de 1 nível, como `item_027` AlphaGenome e `item_079` Nvidia/Hugging Face). No subconjunto de 20 itens da variação de granularidade, reduzir de 5 para 3 níveis elevou a acurácia exata de **50% para 75%** (mantendo 100% em ±1), sugerindo que boa parte do erro em 5 níveis vem da proximidade entre níveis adjacentes.

## 3. `Noul` — critério de corte para "levar para a aula"

- **Antes:** pergunta binária aberta ("vale levar para a aula? sim/não").
- **Depois:** inclusão do contexto da disciplina IF866 (`TASK_CONTEXT`) e definições explícitas para `true` e `false` em `NOUL_CRITERIA`, associando `true` a ganchos concretos de discussão (ferramentas, workflows, avaliação ou impactos éticos/culturais) e `false` a notícias redundantes, corporativas demais ou distantes da ementa.
- **Motivo:** perguntas de valor sem critério explícito escondem julgamentos subjetivos difíceis de auditar.
- **Erros remanescentes:** todos os 10 erros na repetição 1 (6 falsos positivos em notícias genéricas/corporativas, como Coreia do Sul, Jony Ive/OpenAI e Stanford empregos; 4 falsos negativos) ocorreram na zona de baixa certeza (`0,33 ≤ p ≤ 0,72`, confiança `≤ 0,44`). A partir de `max(p, 1-p) ≥ 0,80`, o acerto chegou a **100%** (`n = 67`), mostrando que os desacordos coincidem com os casos em que o próprio modelo sinaliza incerteza.
