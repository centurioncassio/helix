# Spike — extração com Gemini, fidelidade dos documentos e Python 3.14

- **Data:** 2026-12-05 · **Passo 5 do planejamento** · riscos R1, R2, R3 e saída do ADR-0003
- Código descartável (fora do repo); só este relatório é versionado.

## Perguntas
1. Bibliotecas do ADR-0007 instalam no Python 3.14 e o XML gerado passa no XSD oficial?
2. Quanto o Gemini gratuito acerta por campo em DANFE e boleto, nativos e escaneados? (R1)
3. Latência, tokens e cota? (R2)
4. As regras do ADR-0009 pegam os erros da IA?

## Método
- 3 NF-e geradas a partir do exemplo `procNFe.xml` do `nfelib` (campos trocados: emitente fictício com DV válido, número, série, emissão, chave com DV, itens, total, `cobr/dup`, pedido em `infCpl`, `tpAmb=2`).
- DANFE de cada XML via `brazilfiscalreport` (sai com "SEM VALOR FISCAL"); 3 boletos FEBRABAN em 3 estilos de bancos **fictícios** (códigos 901–903).
- Cada PDF também "escaneado": 150 dpi, rotação ±3°, ruído gaussiano, desfoque, JPEG q45.
- 12 documentos × 2 modelos, saída estruturada (schema Pydantic), `temperature=0`, chamadas sequenciais. Comparação campo a campo com o gabarito, após normalização (só dígitos em CNPJ/chave/linha; valor com 2 casas).

## Resultados
**Ambiente e fidelidade**
| Verificação | Resultado |
|---|---|
| `nfelib` 3.3.2, `brazilfiscalreport` 1.5.0, `google-genai` 3.7.0, `pymupdf` 2.2 no Python 3.14.3 | instalaram (wheels ok) — saída para 3.13 do ADR-0003 não é necessária |
| XML gerado vs. XSD `procNFe_v4.00.xsd` | **0 erros** nos 3 |
| DANFE gerado | layout oficial completo, 1 página |

**Acurácia por campo** (n pequeno: 12 documentos; números indicativos, não meta final)
| Tipo | gemini-3.8-flash | gemini-3.5-flash-lite |
|---|---|---|
| DANFE nativa (PDF) | 27/27 | 26/27 |
| DANFE escaneada | 18/18 (1 doc falhou com 503) | 24/27 |
| Boleto nativo (PDF) | 15/15 | 15/15 |
| Boleto escaneado | 15/15 | 15/15 |
| **Total** | **75/75 (100%)** | **80/84 (95,2%)** |

**Latência, tokens e disponibilidade**
| Métrica | gemini-3.8-flash | gemini-3.5-flash-lite |
|---|---|---|
| Latência mediana / máxima | 46,6 s / 54,0 s | 1,8 s / 18,8 s |
| Tokens de entrada (PDF / imagem) | 630 / 1190 | 630 / 1190 |
| Tokens de saída | 116–239 | 125–239 |
| Falhas | 1 × 503 "high demand" em 12 | 0 em 12 |
| 429 (cota) | não atingido em 12 chamadas | não atingido em 12 chamadas |

**Erros do flash-lite vs. regras do ADR-0009**
| Documento | Campo lido errado | Regra que barra |
|---|---|---|
| danfe0 escaneada | CNPJ emitente | R01 (DV) e R03 (chave × CNPJ) |
| danfe1 PDF | chave de acesso (46 dígitos) | R02 (DV/tamanho) |
| danfe1 escaneada | CNPJ emitente (leu o do **destinatário**, DV válido) | R03 (chave × CNPJ) |
| danfe1 escaneada | nº do pedido | C01 (pedido inexistente) |
**4 de 4 erros barrados → exceção; 0 aprovado.** O caso do CNPJ do destinatário (DV válido) só é pego pela autoconsistência com a chave: valida a escolha do ADR-0009.

## Conclusões
- R1: acurácia alta nos dois modelos; os erros caem justamente nos campos com codificação cruzada.
- R2: **cota diária não medida** (24 chamadas sem 429); o número oficial por projeto fica na página "Rate limit" do AI Studio. O 503 do 3.8-flash confirma a necessidade de retry (ADR-0008).
- R3: XML válido no XSD oficial e DANFE com layout real.
- O ADR-0003 (Python 3.14) se mantém.

## Achados para a implementação
- Validar com o XSD explícito `procNFe_v4.00.xsd`; o `validate_xml()` sem caminho escolheu o schema errado.
- A assinatura do XML de exemplo fica inválida após a edição: documento é fictício (`tpAmb=2`, "SEM VALOR FISCAL"); o validador do Helix não verifica assinatura (fora do escopo, como a SEFAZ).
- Bancos sempre fictícios (nome e código), para não imitar instituição real.
- Fator de vencimento FEBRABAN reiniciou em 1000 em 2025-02-22; gerador e validador precisam da nova base.
- Primeira conexão de um `python.exe` novo pode ser bloqueada uma vez pelo firewall do Windows (WinError 10013); repetir após liberar.
