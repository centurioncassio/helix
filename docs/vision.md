# Visão do produto — Helix

> Parte do portfólio "assumi a TI da Vertex Store" (e-commerce fictício), ao lado do Lumen (dados + BI) e do Aria (atendimento).

## Problema
A Vertex Store opera em dropshipping: cada pedido é atendido por um fornecedor (seller da base Olist), que fatura a Vertex com NF-e e boleto. O financeiro digita e confere cada documento contra o pedido manualmente — lento, e erros (valor divergente, duplicidade, fornecedor errado) chegam ao pagamento.

## Usuário
- **Analista financeiro** (principal): quer que só as exceções cheguem até ele, com o motivo claro, para corrigir, rejeitar ou aprovar dentro do seu limite.
- **Gestor financeiro** (secundário): quer aprovar pagamentos acima do limite com segurança e ver a agenda de pagamentos confiável.

## Solução
1. **Caixa de entrada mista**: pasta monitorada e upload via API; deduplicação por hash do arquivo.
2. **Extração**: XML de NF-e por parser determinístico (sem IA); boleto e documento escaneado/PDF por LLM multimodal, com saída validada por schema.
3. **Validação por regras (código, não IA)**: dígito do CNPJ, da chave de acesso da NF-e e da linha digitável do boleto; soma dos itens = total; datas coerentes; campos obrigatórios.
4. **Conciliação**: documento ↔ pedido (nº, fornecedor, valor com tolerância definida, data); NF-e ↔ boleto do mesmo pedido.
5. **Fila de exceções com segregação de funções**: analista corrige/rejeita/aprova até um limite; gestor aprova acima dele e nunca o que ele mesmo corrigiu.
6. **Título a pagar**: documento aprovado vira título na agenda de pagamentos (vencimento, valor, fornecedor, pedido), exportado em CSV e numa API de ERP simulada.
7. **Auditoria**: trilha por documento (recebido → extraído → validado → conciliado → exceção/aprovado → título) com quem fez cada ação.
8. **Dados de demonstração**: NF-e (XML + DANFE), boletos e escaneados simulados gerados dos pedidos Olist, com erros injetados e gabarito JSON por documento.

## Critérios de sucesso (medidos, nunca estimados)
| Critério | Como medir |
|---|---|
| Extração correta | Acurácia por campo vs. gabarito, separada por tipo de documento (XML / PDF / escaneado) |
| Erros barrados antes do pagamento | Precisão e recall na detecção dos erros injetados |
| Automação real | % de documentos aprovados direto vs. % enviados para exceção |
| Controle financeiro | Testes provam que a segregação de funções e o limite de alçada não podem ser contornados |
| Rastreabilidade | Todo título a pagar tem a trilha completa até o arquivo de origem |
| Reprodutível | Roda do zero com um comando, seguindo só o README |

Metas numéricas de cada critério: definidas no passo 2 (requisitos de qualidade).

## Perfil do projeto
**Portfólio**, com dois itens do perfil corporativo adotados porque são o próprio produto: trilha de auditoria e segregação de funções. Demais itens corporativos (SLO, runbook, backup, OIDC) ficam fora.

## Requisitos de qualidade
Metas são requisitos a provar, não resultados: cada uma vira teste, eval ou medição no PR.

| Atributo | Meta medida ou "não relevante" |
|---|---|
| Correção — XML | 100% dos campos do XML iguais ao gabarito |
| Correção — regras | Erros injetados verificáveis por regra: recall 100% e 0 exceção falsa em documento limpo |
| Correção — IA (PDF/escaneado) | **0 campo errado aprovado** (todo erro de extração barrado pelas regras); acurácia por campo reportada por tipo, com o baseline do eval completo do M2 como piso sem regressão. Spike (n=12): 95,2% com `gemini-3.5-flash-lite`, 4/4 erros barrados |
| Segurança | Segregação e alçada sem contorno (testes em toda transição de aprovação); prompt injection em documento: 100% sem efeito na decisão (casos adversariais no eval); segredos só no `.env`, secret scanning ativo |
| Privacidade / LGPD | Sem dado pessoal real: Olist anonimizado, CNPJs fictícios declarados; à LLM vai só o documento gerado |
| Confiabilidade | Reenvio de arquivo → 0 título duplicado; falha ou timeout da LLM → exceção, nunca aprovação; demo roda offline |
| Desempenho | XML: p95 ≤ 1 s por documento (medido); IA: tempo medido e reportado, sem meta (limite do free tier) |
| Escala | Não relevante: lote de demonstração de centenas de documentos |
| Custo | R$ 0: LLM em free tier com cache; eval no CI offline com respostas gravadas |
| Usabilidade / acessibilidade | Toda exceção mostra o motivo em linguagem de negócio; acessibilidade: padrão do framework de UI |
| Manutenibilidade | Gates verdes; property-based nos validadores (CNPJ, chave, linha digitável); cobertura ≥ 90% no módulo de domínio |
| Observabilidade | Logs JSON com correlation id = id do documento; 100% dos títulos com trilha completa até o arquivo |

## Principais riscos
| # | Risco | Mitigação (spike, componente ou issue) |
|---|---|---|
| R1 | Acurácia do LLM multimodal gratuito em boleto escaneado é desconhecida | Spike (passo 5) mede o baseline por campo antes de fixar a meta |
| R2 | Cota do free tier não comporta rodar o eval sobre centenas de documentos | Spike mede a cota real; cache + eval offline com respostas gravadas |
| R3 | Documento gerado pouco fiel (layout NF-e, dígitos do boleto) é percebido por avaliador brasileiro | Seguir o leiaute oficial da NF-e e o padrão FEBRABAN; validar o XML contra o XSD oficial, se disponível |
| R4 | Prazo de ~1 semana com mais peças que o Lumen | Fatia M1 só com XML (sem IA); lista de corte explícita no backlog |
| R5 | Eval inflado: gerador e extrator feitos pelo mesmo agente, documentos "fáceis demais" | Eval com variação de layout, ruído e rotação; números separados por tipo de documento |
| R6 | Prompt injection embutida num PDF influencia o resultado | IA só extrai; regras decidem; casos adversariais no eval |
| R7 | Interface escolhida não suporta bem fluxo com papéis e estado | Decisão de interface considera papéis e fila antes de escolher |

## Fora de escopo
- Remessa bancária (CNAB) e execução de pagamento: o fluxo termina no título agendado.
- Autenticação real (OIDC/SSO): login simulado com dois papéis.
- NFS-e (nota de serviço): layout por município; o dropshipping usa NF-e.
- Consulta à SEFAZ: exige certificado digital; validamos só o dígito da chave de acesso.
- Ingestão por e-mail (IMAP): pasta monitorada + upload via API.
- Multiempresa e documentos reais de terceiros: uma empresa fictícia; todo documento é gerado e declarado fictício.

## Restrições
- Prazo: Helix apresentável (M3) em ~1 semana a partir de 2026-12-05.
- Custo zero: LLM em free tier; o vídeo e a demo nunca dependem da API (modo offline).
- Base Olist (licença a confirmar no Kaggle e citada); dado bruto fora do git.

## Marcos
| Marco | Entrega |
|---|---|
| M0 Fundação | Visão, ADRs, AGENTS.md, backlog e CI verde |
| M1 Fatia vertical | Um XML de NF-e entra, é validado, conciliado e vira título a pagar |
| M2 Completo | Escopo da visão entregue, com evidência medida |
| M3 Vitrine | README final, deploy e demonstração |
