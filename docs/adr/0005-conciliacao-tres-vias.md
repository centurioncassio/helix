# ADR-0005 — Modelo de domínio: conciliação em três vias

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
NF-e e boleto chegam separados. O XML da NF-e traz as duplicatas (grupo `cobr/dup`: valor e vencimento de cada parcela); o boleto é o meio de pagar uma duplicata. É preciso definir quando um título nasce e quando pode ser pago.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Três vias: pedido ↔ NF-e ↔ boleto | Controle padrão de contas a pagar; barra boleto sem nota, nota sem boleto e boleto de outro beneficiário | Mais estados e regras de casamento |
| B. Documentos independentes, título nasce do boleto | Mais simples | Boleto sem nota pode ser pago |
| C. Primeiro documento que chega gera o título | Rápido | Duplicidade e pagamento sem lastro |

## Decisão
- Título nasce de cada duplicata de NF-e conciliada com o pedido; fica pronto só com o boleto casado.
- Entidades, invariantes (I1–I12) e máquinas de estado de documento e título em [docs/domain.md](../domain.md), que é a fonte de verdade.

## Por quê
- É o controle que um financeiro real aplica; demonstra entendimento do negócio, não só da tecnologia.
- Os erros injetados no gabarito (valor divergente, pedido inexistente, duplicado, CNPJ errado) têm onde ser barrados.

## Consequências
- O módulo de domínio implementa as transições e rejeita as ilegais; cada transição tem teste.
- Ordem de chegada importa: boleto antes da NF-e fica aguardando e é reavaliado; isso precisa de teste.
- Tolerâncias de casamento ficam para a decisão #7.
