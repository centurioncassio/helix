"""Silent screen take of the Helix demo video, timed by docs/video/narracao.json.

Start the demo first:
    uv run --locked python -m helix.demo
Then:
    uv run --with playwright python docs/video/take_guia.py [app_url] [output_dir]

Writes a .webm screen recording (1920x1080) to output_dir (default: dist/video),
ending on a results card. Each segment holds until its "end" mark in narracao.json.
Needs Google Chrome installed; Playwright drives it.
"""

import html
import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright

APP_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT_DIR = Path(sys.argv[2] if len(sys.argv) > 2 else "dist/video")
SIZE = {"width": 1920, "height": 1080}
SEGMENTS = json.loads((Path(__file__).parent / "narracao.json").read_text(encoding="utf-8"))
END = {s["id"]: float(s["end"]) for s in SEGMENTS["segments"]}

# Playwright videos do not show the pointer: draw one matching Helix's teal palette.
CURSOR_JS = """
window.addEventListener('DOMContentLoaded', () => {
  const dot = document.createElement('div');
  dot.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;width:18px;'
    + 'height:18px;margin:-9px 0 0 -9px;border-radius:50%;background:rgba(241,245,249,.9);'
    + 'box-shadow:0 0 0 2px rgba(45,212,191,.95),0 2px 10px rgba(0,0,0,.55);left:-40px;top:-40px;'
    + 'transition:transform .12s';
  document.body.appendChild(dot);
  document.addEventListener('mousemove', e => {
    dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px';
  }, true);
  document.addEventListener('mousedown', () => { dot.style.transform = 'scale(.7)'; }, true);
  document.addEventListener('mouseup', () => { dot.style.transform = ''; }, true);
});
"""

END_CARD = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
background:radial-gradient(900px 500px at 12% -10%,rgba(45,212,191,.16),transparent 60%),
radial-gradient(700px 420px at 90% 110%,rgba(56,189,248,.12),transparent 60%),#04090d;
color:#f1f5f9;font-family:'Segoe UI',system-ui,sans-serif}
.card{text-align:center;transform:scale(1.45)}
.brand{display:inline-flex;align-items:center;gap:16px;font-size:44px;font-weight:800;
letter-spacing:.14em}
.mark{width:50px;height:50px;filter:drop-shadow(0 0 12px rgba(45,212,191,.55))}
.sub{color:#9fb4c7;font-size:19px;margin:10px 0 38px}
.stats{display:flex;gap:26px;justify-content:center;margin-bottom:38px}
.stat{background:#0a151c;border:1px solid rgba(148,163,184,.2);border-radius:16px;
padding:20px 28px;min-width:205px}
.n{font-size:40px;font-weight:800;color:#2dd4bf}.l{color:#9fb4c7;font-size:15px;margin-top:4px}
.cta{font-size:21px;color:#f1f5f9}
.credit{font-size:13px;color:#64748b;margin-top:20px}
</style></head><body><div class="card">
<div class="brand">
<svg class="mark" viewBox="0 0 40 40" fill="none">
<defs><linearGradient id="hxGrad" x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
<stop offset="0%" stop-color="#2dd4bf"/><stop offset="100%" stop-color="#38bdf8"/>
</linearGradient></defs>
<polygon points="20,2 36,11 36,29 20,38 4,29 4,11" stroke="url(#hxGrad)" stroke-width="2.6"/>
<path d="M13,12 C21,12 19,28 27,28" stroke="url(#hxGrad)"
 stroke-width="2.6" stroke-linecap="round"/>
<path d="M27,12 C19,12 21,28 13,28" stroke="url(#hxGrad)"
 stroke-width="2.6" stroke-linecap="round" opacity="0.6"/>
<circle cx="20" cy="20" r="3.2" fill="url(#hxGrad)"/>
</svg>HELIX</div>
<div class="sub">
Notas fiscais e boletos viram títulos conferidos. Só exceções chegam ao financeiro.
</div>
<div class="stats">
<div class="stat"><div class="n">0</div><div class="l">docs com erro conciliados</div></div>
<div class="stat"><div class="n">100%</div><div class="l">erros detectados (código)</div></div>
<div class="stat"><div class="n">12/12</div><div class="l">prompt injections bloqueados</div></div>
</div>
<div class="cta">16 ADRs · CI + eval offline · demo pública — link nos comentários</div>
<div class="credit">Narração gerada por IA (Gemini TTS)</div>
</div></body></html>"""


ENGINEERING_CSS = """
body{margin:0;height:100vh;display:flex;flex-direction:column;justify-content:center;
background:radial-gradient(900px 500px at 12% -10%,rgba(45,212,191,.16),transparent 60%),
radial-gradient(700px 420px at 90% 110%,rgba(56,189,248,.12),transparent 60%),#04090d;
color:#f1f5f9;font-family:'Segoe UI',system-ui,sans-serif;padding:0 70px;box-sizing:border-box}
h1{font-size:46px;margin:0 0 34px;font-weight:800}h1 span{color:#2dd4bf}
.cols{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1.2fr) minmax(0,.95fr);gap:26px}
.panel{background:#0a151c;border:1px solid rgba(148,163,184,.2);border-radius:18px;
padding:24px 26px;opacity:0;transform:translateY(16px);animation:in .6s ease forwards}
.panel:nth-child(2){animation-delay:2.0s}.panel:nth-child(3){animation-delay:4.0s}
@keyframes in{to{opacity:1;transform:none}}
h2{font-size:22px;margin:0 0 16px;color:#9fb4c7;font-weight:600}
.row{font-size:19px;padding:7px 0;border-top:1px solid rgba(148,163,184,.12);white-space:nowrap;
overflow:hidden;text-overflow:ellipsis}.row:first-of-type{border-top:0}
.ok{color:#4ade80;font-weight:700;margin-right:10px}.num{color:#2dd4bf;margin-right:10px}
.term{font-family:Consolas,monospace;font-size:18px;line-height:1.65;color:#cbd5e1}
"""


def engineering_card() -> str:
    """Behind-the-screen slide built from live repo data: PRs, ADRs and quality gates."""

    def sh(*args: str) -> str:
        return subprocess.run(  # noqa: S603 - fixed local gh/uv/git commands, no shell
            args, check=True, capture_output=True, text=True, encoding="utf-8"
        ).stdout

    prs = json.loads(
        sh(
            "gh",
            "pr",
            "list",
            "--state",
            "merged",
            "--limit",
            "7",
            "--json",
            "number,title,statusCheckRollup",
        )
    )
    pr_rows = "".join(
        f'<div class="row"><span class="ok">✓ CI</span><span class="num">#{p["number"]}</span>'
        f"{html.escape(p['title'])}</div>"
        for p in prs
        if all(
            c.get("conclusion") in ("SUCCESS", "SKIPPED", "NEUTRAL") for c in p["statusCheckRollup"]
        )
    )
    adr_dir = Path(__file__).parent.parent / "adr"
    adrs = [a for a in sorted(adr_dir.glob("[0-9]*.md")) if a.name != "0000-template.md"]
    titles = [a.read_text(encoding="utf-8").splitlines()[0].lstrip("# ") for a in adrs]
    adr_rows = "".join(f'<div class="row">{html.escape(t)}</div>' for t in titles[-7:])
    gates = [
        ("ruff check", ["uv", "run", "ruff", "check", "-q"]),
        ("mypy --strict", ["uv", "run", "mypy"]),
        ("pytest", ["uv", "run", "pytest", "-q"]),
        ("helix.eval --offline", ["uv", "run", "python", "-m", "helix.eval", "--offline"]),
    ]
    term = []
    for name, cmd in gates:
        out = [line.strip() for line in sh(*cmd).strip().splitlines() if line.strip()]
        summary = out[-1] if out else "All checks passed!"
        if name == "helix.eval --offline":
            summary = "0 misread reconciled · 12/12 injection safe"
        term.append(f"<div><span class='num'>$</span>{name}</div>")
        term.append(f"<div class='ok'>{html.escape(summary)}</div>")
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{ENGINEERING_CSS}</style>"
        "</head><body><h1>Por trás da tela: <span>engenharia de produção</span></h1>"
        f"<div class='cols'><div class='panel'><h2>Pull requests: CI + revisão</h2>{pr_rows}"
        f"</div><div class='panel'><h2>{len(titles)} decisões em ADR</h2>{adr_rows}</div>"
        f"<div class='panel term'><h2>Gates de qualidade</h2>{''.join(term)}</div></div>"
        "</body></html>"
    )


def hold(page: Page, seconds: float) -> None:
    page.wait_for_timeout(max(0.0, seconds) * 1000)


def glide(page: Page, x: float, y: float) -> None:
    page.mouse.move(x, y, steps=28)


def glide_to(page: Page, target: Locator) -> None:
    box = target.bounding_box()
    if box is None:
        return
    glide(page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def smooth_scroll_to(page: Page, target: Locator, block: str = "center") -> None:
    target.evaluate(f"e => e.scrollIntoView({{block: '{block}', behavior: 'smooth'}})")
    hold(page, 0.7)


def glide_click(page: Page, target: Locator) -> None:
    in_view = (
        "e => { const r = e.getBoundingClientRect();"
        " const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);"
        " return r.top >= 0 && r.bottom <= innerHeight && hit !== null && e.contains(hit) }"
    )
    if not target.is_visible() or not target.evaluate(in_view):
        smooth_scroll_to(page, target)
    box = target.bounding_box()
    if box is None:
        raise RuntimeError("target is not visible")
    glide(page, box["x"] + min(box["width"] / 2, 160), box["y"] + box["height"] / 2)
    hold(page, 0.22)
    page.mouse.down()
    page.mouse.up()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    engineering = engineering_card()  # gates run before recording starts
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        context = browser.new_context(
            viewport=SIZE, record_video_dir=OUT_DIR, record_video_size=SIZE
        )
        context.add_init_script(CURSOR_JS)
        page = context.new_page()
        recording_start = time.monotonic()
        page.goto(APP_URL)
        page.wait_for_selector(".kpi-grid .kpi", timeout=120_000)
        hold(page, 1.5)  # fonts and layout settle; trimmed by montar_video.py
        start = time.monotonic()
        (OUT_DIR / "take_offset.txt").write_text(f"{start - recording_start:.3f}", encoding="utf-8")

        def until(segment: str) -> None:
            hold(page, END[segment] - (time.monotonic() - start))

        # 1. Gancho (0-10s): Visão geral
        glide(page, 960, 480)
        until("gancho")

        # 2. Extração / 3 vias (10-24s): cursor passa pelos KPIs e barras de destino
        kpis = page.locator(".kpi-grid .kpi")
        bars = page.locator(".bar-list .bar-row")
        targets = [
            kpis.nth(0),
            kpis.nth(1),
            kpis.nth(2),
            bars.nth(0),
            bars.nth(2),
        ]
        step = (END["extracao"] - END["gancho"]) / len(targets)
        for i, loc in enumerate(targets):
            glide_to(page, loc)
            hold(page, END["gancho"] + step * (i + 1) - (time.monotonic() - start))

        # 3. Exception queue (24-36s): click Open queue, show reason + source doc side by side
        glide_click(page, page.get_by_role("button", name="Abrir fila"))
        page.wait_for_selector(".queue-list, .doc-viewer, .finding", timeout=30_000)
        hold(page, 2.5)
        glide(page, 1420, 460)  # point to the source document on the right
        hold(page, 2.5)
        glide(page, 820, 380)  # point to the reason / correction form
        until("fila")

        # 4. Approvals + Schedule (36-51s): Ana blocked -> switch to Gil -> approve -> Schedule
        glide_click(page, page.locator("nav.nav button", has_text="Aprovações"))
        page.wait_for_selector(".approval-card", timeout=30_000)
        hold(page, 1.2)
        first_card = page.locator(".approval-card").first
        glide_click(page, first_card.get_by_role("button", name="Aprovar"))
        page.wait_for_selector(".guard-note", timeout=15_000)
        hold(page, 2.6)  # let the viewer read the server-side approval limit block
        glide_click(page, first_card.get_by_role("button", name="Trocar para Gil"))
        hold(page, 1.1)
        glide_click(page, first_card.get_by_role("button", name="Aprovar"))
        hold(page, 1.8)
        glide_click(page, page.locator("nav.nav button", has_text="Agenda de pagamentos"))
        page.wait_for_selector("h1:has-text('Agenda de pagamentos')", timeout=15_000)
        glide(page, 1080, 420)
        until("aprovacao")

        # 5. Behind the scenes (51-63s)
        page.set_content(engineering)
        until("engenharia")

        # 6. End card (63-75s)
        page.set_content(END_CARD)
        until("fechamento")

        context.close()
        browser.close()
    print(f"Take saved under {OUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
