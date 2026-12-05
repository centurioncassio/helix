# ADR-0001 — Processo de engenharia enxuto com GitHub Issues + Projects

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico

## Contexto
Projeto executado por agentes de IA, com um responsável técnico humano decidindo. Ele precisa ter nível profissional e chegar rápido a algo funcionando. Processo pesado atrasa a entrega e vira teatro.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| GitHub Issues + Projects, docs no repo | Processo visível e rastreável, PR ligado à issue, padrão de mercado | Depende do GitHub |
| Backlog só em Markdown | Simples, funciona offline | Menos visível, sem vínculo com os PRs |

## Decisão
- Trabalho, bugs e pendências ficam no **GitHub Issues + Projects**, organizados por milestones (M0 a M3).
- Decisões ficam em **ADRs** em `docs/adr/`. As regras para agentes ficam no `AGENTS.md`.
- **Fatia vertical primeiro:** o M1 entrega um ponta a ponta mínimo, e os marcos seguintes ampliam.
- Regra de corte: um artefato só existe se guia um agente ou se é visto por quem avalia o projeto.

## Por quê
- Processo real e rastreável, sem burocracia que não agrega.
- A fatia vertical mantém o projeto apresentável desde cedo e expõe logo os riscos de integração.

## Consequências
- Sem sprints, estimativas ou PRD longo.
- Decisões de arquitetura sempre passam pelo responsável técnico (AGENTS.md §4).
