# ADR-0009 — Regras de validação, conciliação e confiança na extração

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
O documento-base previa um "limiar de confiança" para mandar a extração da IA à exceção. A confiança declarada por LLM não é calibrada. Já a linha digitável do boleto codifica valor e vencimento, e a chave de acesso da NF-e codifica UF, AAMM, CNPJ do emitente, modelo, série e número — ambas com dígito verificador. O CNPJ alfanumérico existe desde julho de 2026 (IN RFB 2.229/2024): DV em módulo 11 com cada caractere convertido por ASCII − 48.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Autoconsistência determinística + tolerância zero | Auditável, testável, sem número mágico | Exige implementar os decodificadores de chave e linha digitável |
| B. Confiança declarada pelo LLM com limiar | Comum | Não calibrada; indefensável numa revisão |
| C. Extração dupla com concordância | Robusta | Dobra o consumo de uma cota ainda não medida |

## Decisão
**Confiança = autoconsistência.** Um campo extraído por IA só é aceito se o código o confirma; qualquer falha gera achado e exceção.

| Código | Regra |
|---|---|
| R01 | CNPJ (emitente, destinatário, beneficiário) com DV válido, numérico ou alfanumérico |
| R02 | Chave de acesso da NF-e com 44 dígitos e DV válido |
| R03 | Campos extraídos da NF-e = campos codificados na chave (CNPJ emitente, série, número, AAMM de emissão) |
| R04 | Linha digitável com DVs dos campos e DV geral válidos (FEBRABAN) |
| R05 | Valor e vencimento extraídos do boleto = os codificados na linha digitável |
| R06 | Soma dos itens = total da NF-e; soma das duplicatas = total (I4) |
| R07 | Datas coerentes: emissão ≥ data da compra do pedido; vencimento ≥ emissão |
| R08 | Campos obrigatórios presentes e no formato do schema |
| C01 | NF-e ↔ pedido: pedido existe, fornecedor do pedido = emitente, total = valor esperado (preço + frete dos itens do fornecedor) |
| C02 | Boleto ↔ duplicata: beneficiário = emitente da NF-e, valor e vencimento iguais |
| C03 | Duplicidade de negócio: mesma chave de acesso ou mesma linha digitável já registradas (além do hash de arquivo, I1) |

- **Tolerância de valor: R$ 0,00**, configurável. Datas: igualdade exata onde a regra diz "igual".
- Regras são funções puras do domínio; cada uma tem testes com exemplos conhecidos externos (incluindo o exemplo oficial da Receita para CNPJ alfanumérico) e property-based.

## Por quê
- O próprio documento carrega a prova de que a leitura está certa; usar essa prova é mais forte que qualquer score do modelo.
- Tolerância zero: o dado é controlado; num financeiro real, centavo divergente é decisão humana.

## Consequências
- A IA errar um dígito vira exceção com motivo claro, não aprovação silenciosa (I2, I12).
- Campos sem codificação cruzada (ex.: itens da DANFE escaneada) dependem de R06 e C01 para serem confirmados.
- Tolerância diferente de zero exige novo ADR com o motivo medido.
