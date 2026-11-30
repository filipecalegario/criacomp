# Experimento: Jev vs. LLMs na triagem do CriaComp News

Experimento desenvolvido em **Criatividade Computacional (IF866 - CIn/UFPE)** comparando o modelo de decisão **Jev** (`typesafe/jev-1.13`, TypeSafe AI) com LLMs generativos em tarefas curtas de decisão estruturada. A avaliação cobre **latência**, **custo**, **concordância com gabarito humano** e **calibração da confiança**.

## Tarefa de decisão

Triagem de 82 notícias do **CriaComp News**, dividida em três primitivos:

1. **Choice (`categoria`):** `geracao_texto`, `geracao_imagem_musica`, `avaliacao_criatividade`, `etica_direito_autoral` e `outro`.
2. **Score (`relevancia`):** relevância para a disciplina em 5 níveis (`0` a `4`), além de uma variação em 3 níveis (`0` a `2`) para testar granularidade.
3. **Noul (`levar_para_aula`):** decisão binária (`sim`/`não`) sobre levar ou não o item para discussão em aula, com probabilidade contínua no Jev.

## Condições avaliadas

- **A:** `typesafe/jev-1.13` via Decisions API do OpenRouter (`POST /api/alpha/decisions`), com checagem separada do alias `~typesafe/jev-latest`. Executada em escala completa nos 82 itens.
- **B:** `openai/gpt-4.1-nano` via OpenRouter (`POST /api/v1/chat/completions`), saída JSON estrita (`temperature=0`, `max_tokens=128`). Executada no smoke test e no piloto de 5 itens.
- **C:** `openai/gpt-4.1` via OpenRouter (`POST /api/v1/chat/completions`), saída JSON estrita (`temperature=0`, `max_tokens=128`). Executada no smoke test e no piloto de 5 itens.

## Estrutura do projeto

```text
atividades/jev/
├── README.md                    # visão geral e instruções de execução
├── NOTAS.md                     # formatos de API e cálculo de confiança
├── BARREIRAS.md                 # problemas técnicos e limitações encontradas
├── DIARIO_REFORMULACAO.md       # ajustes nos critérios das perguntas
├── RELATORIO.md                 # relatório consolidado (gerado por src/report.py)
├── requirements.txt             # dependências Python
├── .env.example                 # exemplo de variáveis de ambiente
├── data/
│   ├── itens.csv                # corpus com 82 notícias do CriaComp News
│   └── gabarito.csv             # rótulos humanos de referência
├── src/
│   ├── config.py                # modelos, preços, prompts e schemas JSON
│   ├── clients.py               # clientes HTTP/SDK para Jev e LLMs
│   ├── saldo.py                 # snapshots de uso/saldo no OpenRouter
│   ├── run_experiment.py        # execução das chamadas com retomada e retries
│   ├── metrics_cost_latency.py  # métricas e gráficos de custo e latência
│   ├── metrics_quality.py       # acurácia, calibração, AUROC e variações
│   └── report.py                # geração do RELATORIO.md
└── results/
    ├── raw/                     # logs JSONL por condição
    ├── tables/                  # tabelas de saída (.csv e .md)
    └── figures/                 # gráficos gerados (.png)
```

## Configuração

Requer **Python 3.10+**.

```bash
cd atividades/jev
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Preencha OPENROUTER_API_KEY no arquivo .env
```

## Execução

```bash
# Smoke test (1 item nas três condições)
python src/clients.py

# Piloto com 5 itens (A, B e C)
python src/saldo.py --momento antes_piloto
python src/run_experiment.py --mode pilot
python src/saldo.py --momento depois_piloto

# Execução completa da condição A (sequencial, concorrente e variações)
python src/saldo.py --momento antes_escala_A
python src/run_experiment.py --mode full --conditions A --workers 4 --reps-seq 3 --reps-conc 1
python src/saldo.py --momento depois_escala_A

# Cálculo de métricas, gráficos e relatório
python src/metrics_cost_latency.py
python src/metrics_quality.py
python src/report.py
```

Os resultados detalhados estão em [RELATORIO.md](RELATORIO.md).
