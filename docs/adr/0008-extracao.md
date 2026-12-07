# ADR-0008 — Extração: parser para XML, Gemini multimodal para PDF e imagem

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
XML de NF-e é estruturado; boleto e documento escaneado só existem como PDF ou imagem. O LLM é free tier: a cota do Gemini não é publicada por modelo e as fontes divergem (de 20 a 1.500 requisições/dia no Flash, consulta de 2026-12-05). O Lumen já usa o padrão `LLMProvider` (Lumen ADR-0006) com `gemini-3.5-flash-lite`.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Gemini multimodal direto (PDF/imagem → JSON no schema), padrão do Lumen | Menos peças; saída estruturada nativa; CI/demo offline | Depende da cota gratuita; reserva Groq só se houver modelo de visão |
| B. OCR local (Tesseract) + LLM de texto | Menos tokens; qualquer provedor | OCR para instalar no Windows; mais peças; qualidade incerta em escaneado ruidoso |
| C. OCR + regex por layout, sem LLM | Determinístico | Quebra com layouts e ruído; deixa de demonstrar IA aplicada |

## Decisão
- **XML:** parser com os bindings do `nfelib`; testado também contra XMLs de exemplo externos ao gerador.
- **PDF e imagem:** Gemini multimodal recebe o arquivo e responde no schema Pydantic do tipo de documento; resposta revalidada pelo código.
- **Camada de provedor** (como no Lumen): interface `LLMProvider`, provedor e modelo por configuração; provedor falso determinístico nos testes; Groq como reserva se tiver modelo de visão (verificar na fundação).
- **Robustez:** timeout explícito, retry com backoff em 429/erro transitório, cache por hash do arquivo + versão do prompt/modelo; esgotou → exceção (I12).
- **Modo offline:** respostas reais gravadas e reproduzidas; CI, demo e vídeo usam o offline.
- **Prompts versionados** em arquivo; cada chamada registra modelo, versão do prompt, tokens, latência e custo sob o correlation id.

## Por quê
- Caminho com menos peças para o prazo, e a saída estruturada cobre a validação de formato.
- Reaproveitar o padrão do Lumen dá consistência e corrige de saída o defeito que a revisão do Lumen apontou (timeout ausente no Gemini).

## Consequências
- A cota real e a acurácia de base são medidas no spike (passo 5, riscos R1 e R2); o tamanho do eval ao vivo se ajusta à cota medida.
- No free tier o conteúdo enviado pode ser usado pelo Google: aceitável porque todo documento é gerado e fictício.

## Adendo (2026-12-05) — modelo após o spike
- **Principal:** `gemini-3.5-flash-lite`; **alternativa por configuração:** `gemini-3.8-flash`.
- Medido no [spike](../spikes/2026-12-05-extracao-gemini.md) (12 documentos): flash-lite 80/84 campos, mediana 1,8 s, 0 falha; 3.8-flash 75/75, mediana 46,6 s, 1 × 503.
- Os 4 erros do flash-lite foram todos barrados pelas regras do ADR-0009 (0 aprovado): a velocidade vale mais que a diferença de acurácia, que vira exceção, não pagamento errado.

## Adendo (2026-12-05) — boleto em PDF nativo no M1 (pré-mortem)
- Boleto em **PDF nativo** (com camada de texto) é lido por código: linha digitável e CNPJ do beneficiário extraídos do texto e confirmados pelo DV (ADR-0009). A IA fica para boleto e DANFE **escaneados**.
- Motivo: fecha a fatia do M1 com título PRONTO (I5) sem IA, e segue o princípio deste ADR — IA só onde não há dado estruturado.

## Adendo (2026-12-07) — DANFE nativo por código, escaneado por IA (#88)
- **DANFE nativo** (PDF com texto) é lido por código; **DANFE escaneado** (PDF sem texto) vai à IA com o prompt `danfe_v2` e schema próprio. Descartados: as duas por IA; não fazer.
- O modelo copia a chave (11 grupos de 4) e os CNPJs como impressos, e o código tira a pontuação. Pedindo os 44 dígitos juntos, 18 de 25 chaves vieram com o tamanho errado.
- A soma dos itens é feita pelo código, nunca pelo modelo.
- O DANFE imprime só a **data** de emissão: ela é lida, gravada (`AAAA-MM-DD`) e comparada sem hora. Nenhuma hora é inventada. O XML segue com data e hora. Descartado: gravar 00:00.
- DANFE lido sem duplicatas vira R08: conciliado sem título, ele bloquearia o XML da mesma nota (C03).
- DANFE escaneado sempre passa por confirmação humana antes de criar título: ver o adendo do [ADR-0009](0009-regras-e-confianca.md).
