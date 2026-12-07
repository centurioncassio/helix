# ADR-0014 — Deploy da demo pública: Render free, um container

- **Status:** Aceito
- **Data:** 2026-12-05
- **Decisor:** Responsável técnico
- **Issue:** — (decidido no planejamento, passo 4)

## Contexto
O Helix tem três processos (API, worker, Streamlit); o Streamlit Community Cloud usado no Lumen não os comporta. Nenhum free tier pesquisado (2026-12-05) oferece disco persistente.

## Opções consideradas
| Opção | Prós | Contras |
|---|---|---|
| A. Render free, um container com os três processos | Build remoto pelo Dockerfile; HTTPS e URL prontos | Dorme após 15 min sem tráfego; ~1 min para acordar; disco efêmero |
| B. Hugging Face Spaces (Docker) | Mais memória | Relatos (fórum, não oficiais) de restrição no free CPU desde jul/2026 |
| C. Sem deploy público | Zero custo de operação | Avaliador não consegue usar a demo |

## Decisão
- Render free web service com um container: Streamlit exposto na porta pública; API e worker em `localhost`, sob um supervisor de processos.
- Banco SQLite recriado no boot com o lote de demonstração já processado; LLM em modo offline (respostas gravadas) por padrão.
- Imagem construída e testada (smoke) no CI antes do deploy (ADR-0013).

## Por quê
- Única opção gratuita que roda o sistema inteiro com URL pública estável, sem depender de política não anunciada.
- Disco efêmero vira vantagem: todo visitante começa do mesmo estado limpo.

## Consequências
- README avisa o tempo de despertar (~1 min) e o reset a cada reinício.
- Uso de LLM ao vivo na demo pública (como o Lumen ADR-0013) fica para decisão no M3, se houver cota.

## Adendo (2026-12-07) — supervisor e lote no build (#24)
- **Supervisor próprio**, só com a biblioteca padrão (`src/helix/demo/supervisor.py`), como PID 1. Os três processos são essenciais: se um termina, ele para os outros e sai com 1, e o Render reinicia o container.
- Descartados: `supervisord` (reinicia o filho, mas segue no ar quando desiste dele; exige um listener extra para derrubar o container), `s6-overlay` (mais um binário e uma árvore de scripts) e shell com `wait -n` (sem teste unitário e sem esperar a API).
- A porta pública só abre depois que a API responde.
- **O lote é processado no build**, pelo caminho real (upload → worker → regras). O boot recria o SQLite copiando esse estado: com 0,1 CPU, processar 343 documentos no boot atrasaria cada despertar.
- O lote é uma caixa mista em que cada documento entra uma vez: XML, boleto nativo, boleto escaneado e 5 DANFEs escaneados.
- **Envio pela interface:** o limite por sessão (T13) pressupõe uma tela de envio, que não existia. Entrou a página "Enviar documento" (XML e PDF), que só chama a API (ADR-0010).
- **Alçada da demo: R$ 150,00** (`HELIX_APPROVAL_LIMIT` no `Dockerfile`, valendo no lote do build e em execução), para a página Aprovações abrir com títulos aguardando o gestor; o `.env.example` segue com 1000.00. O código não tem valor padrão: sem a variável, dá erro.
- **Na máquina de quem avalia (#25):** `python -m helix.demo` usa o mesmo lote e o mesmo supervisor, só em `127.0.0.1`, com banco numa pasta temporária e portas configuráveis. O container não muda.
- Limites do Render free, lidos na documentação oficial em 2026-12-07:

| Limite | Valor | Fonte |
|---|---|---|
| Memória e CPU | 512 MB e 0,1 CPU | [blueprint-spec](https://render.com/docs/blueprint-spec), [pricing](https://render.com/pricing) |
| Porta | `0.0.0.0:$PORT` (padrão 10000); só uma recebe tráfego público | [web-services](https://render.com/docs/web-services) |
| Health check | 2xx/3xx em até 5 s; 15 s de falhas tiram do tráfego, 60 s reiniciam; deploy cancelado após 15 min | [health-checks](https://render.com/docs/health-checks) |
| Inatividade | dorme após 15 min; ~1 min para acordar; disco perdido | [free](https://render.com/docs/free) |

- O job `image` do CI roda o container com esses limites de CPU e memória; os números medidos ficam no log e no PR da #24. A CPU do runner não é a do Render: o tempo real só se conhece depois do deploy.
