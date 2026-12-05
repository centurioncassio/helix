# Estado do planejamento — Helix

Handoff entre sessões. Quem continuar lê este arquivo primeiro, depois `docs/vision.md`, `docs/domain.md`, `docs/adr/README.md` e o mapa (`docs/map/index.html`). Processo: skill `pro-engineering` (método de 8 passos, `references/method.md`).

## Progresso (Fase 0 — planejamento)
- [x] 1. Entrevista → `docs/vision.md` aprovado; rascunho do mapa
- [x] 2. Perfil (portfólio + auditoria e segregação de funções) e requisitos de qualidade com meta
- [x] 3. Lista de decisões e riscos R1–R7 (`vision.md`)
- [x] 4. Decisões → ADR-0003 a ADR-0014 (+ 0001/0002 do processo); domínio em `docs/domain.md`
- [x] 5. Spike → `docs/spikes/2026-12-05-extracao-gemini.md`; modelo `gemini-3.5-flash-lite` (adendo ADR-0008)
- [x] 6. Ameaças → `docs/threats.md` (T1–T15; linhas [issue] viram critério de aceite no backlog)
- [x] 7. Mapa completo (4 docs, coverage `src/helix/**/*.py`) + backlog #1–#25 no GitHub (milestones M0–M3, board Projects #3); AGENTS.md, CLAUDE.md e README criados
- [ ] 8. Pré-mortem por revisor independente (Opus, contexto zerado) → aprovação do responsável → código

Fase 1 (fundação M0) pode correr junto com 6–7: `AGENTS.md` (template da skill, §11 com os gates do ADR-0003/0013), `CLAUDE.md` com `@AGENTS.md`, `.gitattributes`, templates e labels do GitHub (`scripts/bootstrap_github.sh`), CI provado (vermelho com quebra proposital, verde após reverter).

## Próximo passo
**Passo 8 — pré-mortem rodado (2026-12-05):** 3 altos e 8 médios corrigidos (M1 fecha com boleto PDF nativo, #26; orquestração #27; seed Olist no #8; dependências e critérios; adendos ADR-0008/0012; lista de corte = label `corte:se-atrasar`). Baixos em aberto: adversariais no escopo do #18; página de upload da demo (#16 vs. T13). Falta: aprovação do responsável → começa #4 e #1 (fluxo ADR-0002).

## Pendências registradas
| Item | Quando |
|---|---|
| Ler a cota oficial do projeto `helix` na página "Rate limit" do AI Studio (responsável) | antes do eval ao vivo (M2) |
| Valor da alçada L e usuários da demo (2 analistas, 1 gestor) | #15 |
| Verificar versões exatas (SQLAlchemy, Alembic, Streamlit, mutmut, schemathesis, git-cliff) e se o Groq tem modelo de visão | #4 |
| Ativar secret scanning e CodeQL ao tornar o repo público | M3 |
| Achados do spike para a implementação (XSD explícito, bancos fictícios, nova base do fator de vencimento) | issues do gerador e do validador |

## Como o responsável trabalha
- pt-BR; respostas curtas em itens, números em tabela; fechamento: mudou / pendente / preciso decidir.
- Uma decisão por mensagem no formato do protocolo de decisão (contexto, opções pesquisadas com data, recomendação, impacto, para aprender), pergunta fechada com a recomendação marcada.
- Decisão reversível e local: o agente decide e informa em uma linha.
- Durante o planejamento, os docs foram commitados direto na `main` (repo ainda sem fluxo de PR); a partir da fundação vale o ADR-0002 (issue → branch → PR).
