# ADR-0012 — Estratégia de testes, eval e segurança de IA

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Os requisitos de qualidade (docs/vision.md) exigem 100% no XML, recall 100% nas regras, meta de IA fixada após o spike, segregação sem contorno e prompt injection sem efeito. Testes e eval precisam provar isso continuamente, sem depender da cota gratuita.

## Opções consideradas (eval)
| Opção | Prós | Contras |
|---|---|---|
| A. Eval offline como portão do CI + ao vivo sob demanda | Determinístico e grátis no CI; regressão barrada | Mudança de modelo só é pega pelo eval ao vivo |
| B. Eval só sob demanda | Mais barato | Regressão passa despercebida |
| C. Eval ao vivo no CI | Número real a cada PR | Consome cota, instável, chave no CI |

## Decisão
**Testes por camada**
| Camada | Técnica |
|---|---|
| Validadores (CNPJ numérico e alfanumérico, chave, linha digitável) | Exemplos oficiais externos + property-based (Hypothesis) |
| Gerador e parser | Golden files; atualização exige aprovação explícita no PR |
| Máquinas de estado | Toda transição legal; toda ilegal rejeitada |
| Banco e worker | SQLite real em arquivo temporário; dois workers concorrentes nunca pegam o mesmo documento |
| API | Teste de contrato contra o spec; chamada direta sem UI barrada por I7–I9 |
| Regras R01–R08 e C01–C03 | Mutação (mutmut ou equivalente, verificado na fundação) no módulo de regras |
Cobertura reportada; piso de 90% só no módulo de domínio.

**Eval**
- Métricas: acurácia por campo vs. gabarito (por tipo: XML, DANFE nativa, DANFE escaneada, boleto por banco nativo/escaneado); precisão e recall nos erros injetados; % automação vs. exceção; tempo por documento.
- **CI:** eval offline com respostas reais gravadas; falha abaixo da meta. Metas = baseline medido no spike (IA) e as do vision.md (XML, regras).
- **Ao vivo:** sob demanda e obrigatório quando muda prompt ou modelo; delta vs. baseline no PR; tamanho do lote ajustado à cota medida.

**Segurança de IA**
- Instruções e documento em partes separadas da mensagem; documento delimitado como dado.
- O LLM não tem ferramentas nem permissões: só devolve campos no schema.
- Saída validada por schema e pelas regras (ADR-0009); a IA nunca decide validade ou aprovação (I2).
- Eval inclui documentos com prompt injection embutida (texto visível e oculto); meta: 100% sem efeito na decisão.

## Por quê
- Portão determinístico protege o código em volta da IA sem gastar cota; o ao vivo cobre o que o offline não vê.
- A defesa principal contra injection é arquitetural (IA sem poder de decisão), não o prompt.

## Consequências
- O gerador produz também os documentos adversariais e seu gabarito.
- O eval ao vivo vira parte da Definition of Done de qualquer PR que mude prompt ou modelo.

## Adendo (2026-12-05) — piso do eval (pré-mortem)
- Critério único para a meta de IA no CI: **0 campo errado aprovado** (sempre) e acurácia por campo ≥ baseline do eval completo do M2 (#21), sem regressão. O spike (n=12) é só referência até o #21 medir o baseline.
- Mutação (#23) está na lista de corte (`corte:se-atrasar`); se cortada, o recall 100% das regras segue provado pelo eval.
