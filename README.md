# Helix

Documentos de fornecedores (NF-e, boletos, escaneados) viram títulos a pagar conferidos; só as exceções chegam ao financeiro.

**Estado:** em planejamento — ainda não há código. Visão em [docs/vision.md](docs/vision.md); mapa em [docs/map/index.html](docs/map/index.html).

## Como rodar
Será preenchido no M1 (fatia vertical). Stack: Python 3.14 + `uv` ([ADR-0003](docs/adr/0003-stack-base.md)).

## Riscos aceitos
- **Identidade simulada:** o usuário é enviado por cabeçalho, sem autenticação real ([threats T9](docs/threats.md)).
- **Dados fictícios:** documentos gerados a partir dos pedidos Olist; nada real é enviado à IA ([threats T8](docs/threats.md)).
