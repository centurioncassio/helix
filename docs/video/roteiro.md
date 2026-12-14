# Roteiro do vídeo de demonstração (LinkedIn, ~75 s)

## Para que serve
- Mostrar em cerca de 75 segundos que o Helix funciona de ponta a ponta: conciliação em três vias, IA aplicada só onde precisa, alçada validada no servidor e engenharia de produção com métricas reais.
- Vai no post do LinkedIn como vitrine técnica para recrutadores e lideranças de engenharia.

## Arquivos
| Arquivo | O que é |
|---|---|
| [narracao.json](narracao.json) | Fonte única: falas, telas e o segundo em que cada trecho termina |
| [take_guia.py](take_guia.py) | Grava a tela sem som em 1920×1080 nos tempos do JSON, com cursor desenhado, slide de engenharia ao vivo e cartão final |
| [montar_video.py](montar_video.py) | Junta o take com a narração (`--tts gemini` padrão com Gemini TTS `Charon`, ou `--tts edge`) e legendas embutidas em `dist/video/video_guia.mp4` |

Como gerar (com a demo rodando em `uv run --locked python -m helix.demo`):
```powershell
uv run --with playwright python docs/video/take_guia.py
uv run --with google-genai --with python-dotenv python docs/video/montar_video.py --tts gemini
# ou, usando edge-tts como alternativa:
uv run --with edge-tts python docs/video/montar_video.py --tts edge
```

## Sequência e fala

| Tempo | Tela | Fala | Fonte |
|---|---|---|---|
| 0:00–0:10 | Visão geral (`Overview`) com 343 docs | "Conferir nota fiscal, boleto e pedido na mão é lento e deixa passar valor errado, nota repetida e fornecedor trocado. O Helix automatiza essa conferência e só envia para o financeiro o que não bate." | [README.md](../../README.md) |
| 0:10–0:24 | Visão geral: cursor nos KPIs e barras de destino (3 vias) | "Aqui a IA só entra onde realmente precisa. XML e PDF com texto são lidos por código: cem por cento de acerto em milissegundos, sem custo. A IA lê só PDFs escaneados — e nunca decide: quem valida e concilia pedido, nota e boleto são as regras em código, com tolerância zero." | README → Métricas; [ADR-0008](../adr/0008-extracao.md), [ADR-0009](../adr/0009-regras-e-confianca.md), [ADR-0012](../adr/0012-testes-eval-e-seguranca-de-ia.md) |
| 0:24–0:36 | Fila de exceções (`Queue`) | "O que falha cai na fila de exceções com o motivo exato e o documento original ao lado. Se o analista corrige um campo, o sistema gera uma nova versão sem apagar o que a máquina leu — tudo na trilha de auditoria." | README; [ADR-0015](../adr/0015-extracoes-versionadas.md) |
| 0:36–0:51 | Aprovações (`Approvals`) + Agenda (`Schedule`) | "Na hora de liberar dinheiro, alçada e segregação de funções rodam no servidor. Acima do limite, a analista Ana é bloqueada na hora — só o gestor Gil aprova e libera para a agenda de pagamentos. E quem corrigiu um documento nunca aprova o próprio título." | README → O que experimentar & Segurança (`I8`/`I9`) |
| 0:51–1:03 | Por trás da tela: PRs com CI, 16 ADRs e gates (dados reais gerados na hora) | "Por trás da interface React e da API em FastAPI, rotina de time de produto: dezesseis ADRs, modelo de ameaças, revisão independente em todo PR, tipagem estrita e eval offline de IA como gate no CI." | `gh pr list`, [docs/adr](../adr/README.md), gates locais |
| 1:03–1:15 | Cartão final | "Nos testes: zero documentos com erro foram conciliados, cem por cento dos erros injetados no lote por código foram pegos e doze de doze ataques de prompt injection falharam. O código e a demo pública estão no link dos comentários." | README → Segurança da decisão (`helix.eval --offline`) |

## Boas práticas aplicadas
- **Gancho nos 3 primeiros segundos:** abre direto no problema de negócio, sem introdução genérica.
- **~75 s:** ritmo ágil para o feed do LinkedIn com respiro para ler tela e legenda sem som.
- **Legendas embutidas:** contam a história completa mesmo no autoplay mudo.
- **Cursor visível e suave:** guia o olhar do espectador em cada ação real na interface.
- **Nenhum número sem fonte:** toda métrica falada vem de `helix.eval --offline` e do repositório real.
- **Cartão final** com 3 métricas fortes, CTA e crédito: *"Narração gerada por IA (Gemini TTS)"*.
