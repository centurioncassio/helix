# ADR-0003 — Stack base, tooling e idioma

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Todo agente precisa usar as mesmas ferramentas e gates, com verificação automática. O Lumen usa Python 3.13 + uv + ruff + mypy + pytest; a versão do Python e o verificador de tipos foram reavaliados com o estado de 2026-12-05.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Python 3.14 + mypy --strict | 3.14 em manutenção de bugfix; mypy maduro, com plugin oficial do Pydantic | mypy mais lento que os verificadores em Rust |
| B. Python 3.13 (igual ao Lumen) | Zero atrito, já instalado | Passou dos 2 anos de bugfix (PEP 719); só correções de segurança |
| C. Python 3.14 + ty 1.0 | Rápido; conformidade de tipos alta segundo a Astral | Estável desde 2026-12-01 (4 dias); suporte ao Pydantic não verificado; risco num prazo de 1 semana |
| Python 3.15 | Mais recente | Lançado em 2026-10-09; risco de wheels faltando nas dependências |

## Decisão
| Peça | Escolha | Papel |
|---|---|---|
| Linguagem | Python 3.14 (`.python-version`; `requires-python >=3.14`) | Ecossistema de dados, PDF e SDKs de LLM |
| Ambiente e dependências | `uv` + `uv.lock` versionado; CI com `uv sync --locked` | Ambiente reprodutível |
| Lint e formatação | `ruff` (check + format) | Estilo único e erros comuns |
| Tipos | `mypy --strict` + plugin do Pydantic | Contratos verificados antes da execução |
| Testes | `pytest` | Testes automáticos |
| Hooks locais | `pre-commit` com os mesmos gates do CI | Barra o commit ruim localmente |
| Idioma | Código em inglês; docs, ADRs, issues, PRs e commits em pt-BR | Norma de mercado e público-alvo no Brasil |

## Por quê
- 3.14 é a versão mais nova já madura; 3.13 não recebe mais bugfix.
- mypy é o verificador mais estável para um prazo curto; ty pode ser reavaliado depois do M3.
- Mesmas ferramentas do Lumen: o avaliador vê consistência entre os projetos.

## Consequências
- Verificado em 2026-12-05: `uv python install 3.14` instalou o CPython 3.14.3 nesta máquina sem bloqueio.
- **Saída aceita:** se uma dependência essencial não tiver wheel para 3.14, cai para 3.13 por adendo neste ADR, com o motivo medido.
- Comandos exatos dos gates vão para o AGENTS.md §11 na fundação (M0).

## Adendo (2026-12-05) — versões verificadas (#4)
Resolvidas com `uv pip install` num venv CPython 3.14.3 (Windows); todas instaladas por wheel e importadas sem erro. Datas do PyPI.

| Pacote | Versão | Publicada |
|---|---|---|
| SQLAlchemy | 2.1.10 | 2026-12-04 |
| Alembic | 1.20.1 | 2026-10-22 |
| FastAPI | 0.165.2 | 2026-12-05 |
| Streamlit | 1.68.0 | 2026-12-01 |
| nfelib | 3.3.2 | 2026-12-02 |
| brazilfiscalreport | 1.5.0 | — |
| Pydantic | 2.14.4 | — |
| google-genai | 3.7.0 | — |
| structlog | 26.1.0 | — |
| Hypothesis | 6.170.29 | — |
| mutmut | 3.10.0 | 2026-12-02 |
| schemathesis | 4.35.0 | 2026-12-04 |
| git-cliff | 2.14.2 | 2026-09-18 |
| pypdf | 7.2.0 | — |
| lxml / defusedxml | 6.2.1 / 0.7.1 | — |

- Nenhuma dependência sem wheel 3.14: a saída para 3.13 não é acionada.
- mutmut executa no Windows (falha só por falta de configuração); a mutação roda no CI Linux.
- Groq com visão: fora do escopo (decisão do pré-mortem, lista de corte).
