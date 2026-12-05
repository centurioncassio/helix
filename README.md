# Helix

Documentos de fornecedores (NF-e, boletos, escaneados) viram títulos a pagar conferidos; só as exceções chegam ao financeiro.

**Estado:** em planejamento — ainda não há código. Visão em [docs/vision.md](docs/vision.md); mapa em [docs/map/index.html](docs/map/index.html).

## Como rodar
Será preenchido no M1 (fatia vertical). Stack: Python 3.14 + `uv` ([ADR-0003](docs/adr/0003-stack-base.md)).

## Dados de demonstração
- Gerar o lote de NF-e (XML 4.00, validado no XSD oficial) com gabarito: `uv run python -m helix.generator` (semente fixa; mesma semente, mesmos bytes). Saída em `data/demo/`.
- Base de pedidos: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licença **CC BY-NC-SA 4.0** (confirmada no Kaggle em 2026-12-05). Baixada por script em `data/raw/` (fora do git), com checagem SHA-256. O lote gerado em `data/demo/` deriva dessa base e segue a mesma licença (NC/SA).
- CNPJs, razões sociais e bancos dos documentos são fictícios.

## Riscos aceitos
- **Identidade simulada:** o usuário é enviado no cabeçalho `X-Helix-User`, sem autenticação real ([threats T9](docs/threats.md)). O papel vem do cadastro da demo, nunca do cliente: `u-analyst-1` e `u-analyst-2` (analistas, aprovam até a alçada L de `HELIX_APPROVAL_LIMIT`, 1000.00 na demo) e `u-manager` (gestor). Usuário fora do cadastro recebe 401.
- **Dados fictícios:** documentos gerados a partir dos pedidos Olist; nada real é enviado à IA ([threats T8](docs/threats.md)).
