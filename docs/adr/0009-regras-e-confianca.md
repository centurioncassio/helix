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
| R08 | Campos obrigatórios presentes e no formato do schema; número de duplicata presente e único na nota (adendos #97 e #105) |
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

## Adendo (2026-12-07) — emissão sem hora e confirmação do DANFE escaneado (#88)
- **R07 com emissão só com data (DANFE):** compara por dia, e o dia da compra é o do fuso de São Paulo. Emitida no dia da compra passa; no dia anterior, exceção. Com data e hora (XML), segue comparando o instante.
- **A correção humana mantém a precisão da fonte:** XML exige data e hora; DANFE, só a data.
- **DANFE escaneado nunca cria título sozinho.** Nenhuma regra confirma o vencimento da duplicata: no eval, 2 de 25 notas tiveram vencimento lido errado sem achado. Toda nota cuja última extração é da IA recebe `CONFIRMATION_REQUIRED` e vai à exceção, mesmo com as regras ok.
- A confirmação é a correção do ADR-0015 contendo `installments`, alterado ou não. Corrigir só outro campo é recusado. Reprocessar sem confirmação não libera a nota.
- Custo: a automação do DANFE escaneado cai de 36% para 0%. Descartado: aceitar o título e deixar o C02 barrar o boleto.
- Para o humano conferir, `DocumentOut` ganha `extracted_fields` (objeto ou nulo, só leitura, mudança aditiva) e a fila de exceções mostra os campos preenchidos, com as duplicatas editáveis.

## Adendo (2026-12-07) — número de duplicata único na nota (#97)
- **O número da duplicata identifica o título dentro da nota.** Repetido, um título sumia (linhas iguais) ou a gravação falhava e o documento ficava preso (valores diferentes).
- **É R08, não R06:** com número repetido a soma pode fechar; o defeito está no campo que identifica a duplicata, não no valor. Não há código novo.
- Vale para toda origem (XML, DANFE nativo, DANFE por IA, humano). Na leitura, é achado e exceção, sem título; na correção, é recusado e nada é gravado.
- A comparação é exata, como no banco: `1` e `001` são duplicatas diferentes.

## Adendo (2026-12-07) — duplicata sem número (#105)
- `nDup` é opcional no schema da NF-e, mas o título é identificado por ele. Ausente, vazio ou só com espaços: exceção e nenhum título na leitura, em toda origem; recusado na correção.
- O achado é R08, com uma diferença no **DANFE nativo**: o leitor só reconhece a linha de duplicata que tem número. Com várias duplicatas e uma sem número, essa linha não é lida, a soma não fecha e o achado é **R06**. Se a única duplicata não tem número, nenhuma é lida e o achado é R08.
- O número nunca é inventado pelo sistema (nem pela posição): quem o informa é o analista.
- Nota sem nenhuma duplicata não muda: segue a regra de cada origem.
