# Helix

Documentos de fornecedores (NF-e, boletos, escaneados) viram títulos a pagar conferidos; só as exceções chegam ao financeiro.

**Estado:** em planejamento — ainda não há código. Visão em [docs/vision.md](docs/vision.md); mapa em [docs/map/index.html](docs/map/index.html).

## Como rodar
Stack: Python 3.14 + `uv` ([ADR-0003](docs/adr/0003-stack-base.md)). Variáveis em `.env.example`.
1. `uv sync` e `uv run alembic upgrade head` (cria o banco).
2. API: `uv run uvicorn --factory helix.adapters.api.serve:create_default_app` (porta 8000).
3. Worker, em outro terminal: `uv run python -m helix.worker` (`--interval` ou `HELIX_WORKER_INTERVAL`: segundos de espera sem documento devido; padrão 2). Processa em loop o que a API recebe, sem chamada manual.
4. Interface: `HELIX_API_URL=http://localhost:8000 uv run streamlit run src/helix/adapters/ui/app.py` (fila de exceções, aprovações, agenda; só chama a API).
5. Parar: Ctrl+C ou SIGTERM. O worker termina o documento em curso, solta o lease e sai; se for morto à força, o lease expira (2 min) e o próximo worker retoma.

## Dados de demonstração
- Gerar o lote de NF-e (XML 4.00, validado no XSD oficial) com gabarito: `uv run python -m helix.generator` (semente fixa; mesma semente, mesmos bytes). Saída em `data/demo/`.
- Base de pedidos: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licença **CC BY-NC-SA 4.0** (confirmada no Kaggle em 2026-12-05). Baixada por script em `data/raw/` (fora do git), com checagem SHA-256. O lote gerado em `data/demo/` deriva dessa base e segue a mesma licença (NC/SA).
- CNPJs, razões sociais e bancos dos documentos são fictícios.

## Riscos aceitos
- **Identidade simulada:** o usuário é enviado no cabeçalho `X-Helix-User`, sem autenticação real ([threats T9](docs/threats.md)). O papel vem do cadastro da demo, nunca do cliente: `u-analyst-1` e `u-analyst-2` (analistas, aprovam até a alçada L de `HELIX_APPROVAL_LIMIT`, 1000.00 na demo) e `u-manager` (gestor). Usuário fora do cadastro recebe 401.
- **Dados fictícios:** documentos gerados a partir dos pedidos Olist; nada real é enviado à IA ([threats T8](docs/threats.md)).
