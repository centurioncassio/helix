# ADR-0007 — Geração dos documentos de demonstração no padrão oficial

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
Toda métrica do Helix depende dos documentos gerados a partir dos pedidos Olist. Documento pouco fiel é percebido por avaliador brasileiro (risco R3). Cada documento precisa de gabarito e erros injetados, de forma reprodutível.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Padrão oficial: `nfelib` (XML NF-e 4.00 dos XSDs da Fazenda) + DANFE via `brazilfiscalreport` + boleto próprio FEBRABAN + escaneado com Pillow | Máxima fidelidade; XML validável contra o XSD oficial | `brazilfiscalreport` em beta; dependências a mais |
| B. Templates próprios (XML à mão, DANFE "parecido") | Controle total | Fidelidade menor; sem validação oficial |
| C. Layout simplificado fictício | Rápido | Cai no risco R3 |

## Decisão
- **NF-e:** XML gerado com `nfelib` (bindings NF-e 4.00) e validado contra o XSD oficial; inclui duplicatas (`cobr/dup`) e nº do pedido.
- **DANFE:** PDF a partir do mesmo XML com `brazilfiscalreport`; se o beta falhar, trocar por alternativa sem mudar o contrato do gerador.
- **Boleto:** gerador próprio em PDF, 3 estilos visuais de banco; linha digitável e código de barras no padrão FEBRABAN.
- **Escaneado:** imagem do PDF com rotação, ruído, desfoque e compressão JPEG (Pillow).
- **Reprodutível:** semente fixa; o mesmo comando gera os mesmos arquivos e o mesmo gabarito; lote gerado versionado (ou publicado com checksum, se grande).
- **Gabarito:** JSON por documento com os campos esperados e os erros injetados (valor divergente, CNPJ inválido, pedido inexistente, duplicado, data incoerente, boleto sem NF-e).
- Todo CNPJ é fictício e declarado como tal; versões de bibliotecas verificadas na fundação.

## Por quê
- Fidelidade ao padrão real é o que dá credibilidade aos números de extração e detecção.
- A variedade de layout vem dos boletos e das digitalizações, não de "notas inventadas".

## Consequências
- **Independência gerador × validador:** o cálculo de dígitos do gerador não pode ser a mesma função que o validador usa; o validador é testado contra exemplos conhecidos externos, senão o teste é circular.
- O gerador é o componente que mais alimenta o eval: mudanças nele exigem regenerar o gabarito e registrar o delta.

## Adendo (2026-12-06, #81): rasterizador do DANFE escaneado
- O DANFE é um PDF do brazilfiscalreport e o Pillow não rasteriza PDF; o escaneado dele usa **pypdfium2** (5.15.2, BSD/Apache, ~4 MB) a 150 dpi, com os mesmos efeitos do boleto.
- Descartados: PyMuPDF (AGPL, ~67 MB) e não gerar o escaneado.
- Fluxo aleatório próprio (`{semente}:scan_danfe`): os demais arquivos do lote seguem iguais byte a byte.
