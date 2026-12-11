# Deploy da demo no Render

Passo a passo do responsável. O repositório já traz a imagem ([Dockerfile](../Dockerfile)), o blueprint ([render.yaml](../render.yaml)) e a prova no CI (job `image`). Decisões: [ADR-0014](adr/0014-deploy.md) e [ADR-0016](adr/0016-interface-react.md). A imagem constrói a interface React por dentro (estágio Node) e a API a serve; não há Streamlit.

## Publicar
1. Confira que o CI da `main` está verde.
2. Em [dashboard.render.com](https://dashboard.render.com), entre com o GitHub e dê acesso só ao repositório `helix`.
3. **New → Blueprint**, escolha o `helix` e a branch `main`. O Render lê o `render.yaml`.
4. Confira antes de aplicar: um serviço `helix-demo`, plano **Free**, região Virginia (não muda depois).
5. **Apply** e espere o estado **Live**. A URL `https://….onrender.com` aparece no topo do serviço.

Não cadastre `GEMINI_API_KEY`: a demo usa respostas gravadas.

## Variáveis (já no `render.yaml` ou na imagem)
| Variável | Valor | Para quê |
|---|---|---|
| `HELIX_LLM_MODE` | `offline` | IA por respostas gravadas, sem chave nem rede |
| `HELIX_API_MAX_UPLOADS` | `20` | Envios que a API inteira aceita por janela, somando todos os visitantes ([T13](threats.md)); `0` recusa todos |
| `HELIX_API_UPLOAD_WINDOW_SECONDS` | `3600` | Duração da janela do limite acima |
| `HELIX_WEB_DIR` | `/app/web/dist` (imagem) | Pasta da interface construída, que a API serve na mesma origem |
| `HELIX_APPROVAL_LIMIT` | `150.00` (imagem; o `.env.example` traz 1000.00 e o código não tem padrão: sem a variável, dá erro) | Alçada da demo, para a página Aprovações ter títulos; vale também para o lote, processado no build: mude no `Dockerfile` |
| `PORT` | definida pelo Render | Porta pública: interface e API |

Health check do Render: `/` (já no `render.yaml`).

## Verificar
1. Na sua máquina: `uv run python -m helix.demo.smoke https://<sua-url>.onrender.com`. Carrega a página, o script dela e a fila pela API, e falha se a fila vier vazia. O esperado é `"queue_documents": 95`.
2. No navegador: a fila abre com as exceções e a agenda lista os títulos.
3. A API responde na mesma origem: `https://<sua-url>.onrender.com/api/v1/summary` devolve o JSON com `documents_total` 343 (ou mais, se alguém enviou algo) (a API é pública; a proteção está no [T13](threats.md)).
4. Registre a URL e a saída do passo 1 na issue #115.

## O que esperar
- Dorme após 15 min sem acesso. O próximo visitante espera acordar.
- Todo reinício volta ao lote original: o que os visitantes mudaram se perde.
- Merge na `main` com CI verde publica a versão nova sozinho.
- Se a API (que serve a interface) ou o worker morrer, o container sai com erro e o Render o reinicia. O motivo fica em **Logs** (`process_died`).
