# ADR-0002 — Fluxo Git: um PR por issue

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico

## Contexto
O código é escrito por agentes de IA. É preciso um ponto de verificação antes de qualquer mudança chegar à `main`.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| PR por issue | Gate de CI e revisão, histórico rastreável, padrão de mercado | Mais passos (executados pelos agentes) |
| Commit direto na main | Simples | Sem gate: um erro do agente chega direto à main |

## Decisão
- Toda mudança nasce de uma issue e só entra na `main` **via PR**.
- Branch: `<nº-issue>-<slug-curto>`, criada a partir da `main` atualizada.
- Commits seguem o [Conventional Commits](https://www.conventionalcommits.org/).
- PR: template preenchido e `Closes #N`.
- Revisor independente (agente diferente do implementador, Opus) confere o PR contra a issue, o AGENTS.md, os ADRs e a integração com a `main`.
- **Merge por exceção:** o agente mergeia sem pedir quando CI verde + revisor aprovou + critério de aceite demonstrado com evidência medida + nenhum gatilho de exceção.
- Gatilhos de exceção (vão ao responsável técnico): decisão fora de ADR que muda contrato público, comportamento visível ou formato de dado; critério não demonstrado, mutação não aplicada ou teste afrouxado; revisor reprovou sem correção óbvia; prova em ambiente real ou ação irreversível; mudança de escopo, milestone ou ADR.
- Decisões menores ficam no PR e entram no resumo do milestone.
- Merge **squash**, ou seja, 1 commit por issue na `main`.
- Um PR que só registra um ADR já decidido pode ser mergeado pelo agente.

## Por quê
- O erro do agente para no PR, e a `main` fica sempre funcional.
- Cada mudança fica ligada ao seu porquê (a issue) e à sua prova (o CI e a evidência).

## Consequências
- Os agentes estão autorizados a criar uma branch por issue neste repo.
- Nenhum commit direto na `main` depois deste ADR.
