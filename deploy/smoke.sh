#!/usr/bin/env bash
# Smoke test of the demo image under the limits of Render's free plan (0.1 CPU, 512 MB, no swap).
# Usage: deploy/smoke.sh IMAGE   (needs Docker and `uv sync`)
set -euo pipefail

image=$1
port=18080
inner=10000
name=helix-smoke
fail() { echo "FALHOU: $*" >&2; exit 1; }
cleanup() {
  code=$?
  [ "$code" -eq 0 ] || docker logs --tail 60 "$name" || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  rm -f "$health"
}
health=$(mktemp)
trap cleanup EXIT

echo "== imagem: $(docker image inspect -f '{{.Size}}' "$image" | awk '{printf "%.0f MB", $1/1e6}')"
docker run -d --name "$name" --cpus 0.1 --memory 512m --memory-swap 512m \
  -p "127.0.0.1:$port:$inner" "$image" >/dev/null

echo "== (a) página pública responde e (b) a fila mostra o lote processado"
uv run --locked --no-dev python -m helix.demo.smoke "http://127.0.0.1:$port"

# Render: a check fails above 5 s; 15 s of consecutive failures take the service out of traffic.
probe_start() {
  : >"$health"
  (while true; do
    start=$(date +%s.%N)
    code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' "http://127.0.0.1:$port/_stcore/health") || code=000
    echo "$start $(date +%s.%N) $code" >>"$health"
    sleep 1
  done) &
  probe=$!
}
# probe_stop MAX_FAILURES MAX_STREAK_SECONDS MIN_QUERIES
probe_stop() {
  kill "$probe"
  awk -v failures="$1" -v limit="$2" -v minimum="$3" '
    {n++; t = $2 - $1; if (t > max) max = t}
    $3 != 200 {bad++; if (!since) since = $1; if ($2 - since > streak) streak = $2 - since}
    $3 == 200 {if (since && $2 - since > streak) streak = $2 - since; since = 0}
    END {
      printf "health: %d consultas, %d acima de 5 s, pior %.2f s, maior sequência de falhas %.1f s\n", n, bad, max, streak
      exit !(n >= minimum && bad <= failures && streak < limit)
    }' "$health" || fail "health check fora do limite"
}

echo "== health check, 3 visitas uma por vez: nenhuma falha"
probe_start
for _ in 1 2 3; do uv run --locked --no-dev python -m helix.demo.smoke "http://127.0.0.1:$port"; done
probe_stop 0 15 1

echo "== health check, 3 visitas simultâneas e o worker processando um escaneado: menos de 15 s seguidos de falha, 12 consultas ou mais"
docker cp -q data/demo/escaneado "$name:/tmp/scans"
probe_start
visits=()
docker exec -i "$name" python - <<'PY' &
import sqlite3, time
from collections import Counter
from pathlib import Path
import httpx

db = sqlite3.connect("file:/var/lib/helix/state/helix.db?mode=ro", uri=True)
states = Counter(s for (s,) in db.execute("SELECT state FROM documents"))
print("lote:", dict(states))
manager = httpx.Client(base_url="http://127.0.0.1:8000/api/v1", headers={"X-Helix-User": "u-manager"})
waiting = manager.get("/payables", params={"state": "awaiting_approval"}).json()
print("aprovações: títulos aguardando o gestor:", len(waiting))
assert waiting, "a página Aprovações abriria vazia"
assert set(states) == {"reconciled", "exception"} and sum(states.values()) == 343
scan = sorted(Path("/tmp/scans").glob("danfe_escaneado_*.pdf"))[-1]
api = httpx.Client(base_url="http://127.0.0.1:8000/api/v1", timeout=60)
worst = 0.0
sent = time.monotonic()
r = api.post("/documents", files={"file": (scan.name, scan.read_bytes())}, data={"kind": "nfe"})
worst = r.elapsed.total_seconds()
assert r.status_code == 201, r.text
while True:
    g = api.get(f"/documents/{r.json()['document_id']}")
    worst = max(worst, g.elapsed.total_seconds())
    if (doc := g.json())["state"] != "received":
        break
    assert time.monotonic() - sent < 120, doc
    time.sleep(1)
print(f"upload: {scan.name} -> {doc['state']} em {time.monotonic() - sent:.1f} s; API, pior resposta {worst:.2f} s")
PY
upload=$!
for _ in 1 2 3; do
  uv run --locked --no-dev python -m helix.demo.smoke "http://127.0.0.1:$port" &
  visits+=($!)
done
for visit in "${visits[@]}"; do wait "$visit" || fail "visita simultânea sem a fila"; done
wait "$upload" || fail "envio ao worker falhou durante as visitas"
probe_stop 999 15 12

echo "== (c) API inacessível de fora, também pelo IP do container"
ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$name")
[ "$(docker port "$name" | wc -l)" -eq 1 ] || fail "mais de uma porta publicada"
curl -fsS -m 20 -o /dev/null "http://$ip:$inner/_stcore/health" || fail "IP do container inalcançável: prova sem valor"
code=0
curl -s -m 20 -o /dev/null "http://$ip:8000/api/v1/exceptions" || code=$?
[ "$code" -eq 7 ] || fail "esperava conexão recusada (7) em $ip:8000, curl saiu com $code"
echo "$ip:$inner responde; $ip:8000 recusa a conexão"

echo "== (d) sem chave do Gemini, sem root"
docker exec "$name" python -c '
import os
assert "GEMINI_API_KEY" not in os.environ and os.environ["HELIX_LLM_MODE"] == "offline"
assert os.getuid() != 0
print("sem GEMINI_API_KEY; modo offline; uid", os.getuid())'

echo "== memória (limite 512 MB)"
docker exec "$name" python -c '
from pathlib import Path
cg = Path("/sys/fs/cgroup")
stat = dict(l.split() for l in (cg / "memory.stat").read_text().splitlines())
events = dict(l.split() for l in (cg / "memory.events").read_text().splitlines())
mb = lambda v: f"{int(v) / 2**20:.0f} MB"
peak = (cg / "memory.peak").read_text()
print("processos (anon):", mb(stat["anon"]), "| pico com cache de disco:", mb(peak),
      "| oom_kill:", events["oom_kill"])
for p in sorted(Path("/proc").glob("[0-9]*")):
    rss = [l for l in (p / "status").read_text().splitlines() if l.startswith("VmRSS")]
    args = (p / "cmdline").read_text().split("\0")[1:4]
    if "-m" in args:
        print("  RSS", rss[0].split(":")[1].strip(), *args)
assert events["oom_kill"] == "0"'

echo "== disco: $(docker export "$name" | wc -c | awk '{printf "%.0f MB", $1/1e6}') descompactados"

echo "== docker stop: saída limpa"
docker stop -t 30 "$name" >/dev/null
[ "$(docker inspect -f '{{.State.ExitCode}}' "$name")" -eq 0 ] || fail "SIGTERM não saiu com 0"
docker logs "$name" 2>&1 | grep -E 'process_killed|worker_stopped|supervisor_stopped'

echo "== processo essencial morto derruba o container"
docker rm "$name" >/dev/null
docker run -d --name "$name" -p "127.0.0.1:$port:$inner" "$image" >/dev/null
uv run --locked --no-dev python -m helix.demo.smoke "http://127.0.0.1:$port"
docker exec "$name" python -c '
import os, signal
from pathlib import Path
[pid] = [int(p.name) for p in Path("/proc").glob("[0-9]*")
         if b"helix.worker" in (p / "cmdline").read_bytes().split(b"\0")]
os.kill(pid, signal.SIGKILL)'
code=$(timeout 30 docker wait "$name") || fail "container seguiu no ar sem o worker"
[ "$code" -eq 1 ] || fail "esperava saída 1, veio $code"
docker logs "$name" 2>&1 | grep process_died
echo "smoke ok"
