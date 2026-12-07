"""`python -m helix.demo.load URL -- COMMAND...`: health check under simultaneous visits.

Visitors reopen the page back to back until the sample is complete and COMMAND (the upload to the
worker) has ended, so the sample size does not depend on how fast the page is.
"""

import argparse
import asyncio
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field

from helix.demo.smoke import visit_queue

VISITORS = 3
MIN_QUERIES = 12
QUERY_INTERVAL = 1.0
# Render: a check fails above 5 s; 15 s of consecutive failures take the service out of traffic.
QUERY_TIMEOUT = 5
MAX_OUTAGE = 15.0
TIME_LIMIT = 300.0


class LoadError(Exception):
    """The service or the sample is out of the limits."""


@dataclass
class Report:
    queries: int = 0
    under_load: int = 0
    failures: int = 0
    worst: float = 0.0
    outage: float = 0.0
    visits: list[int] = field(default_factory=lambda: [0] * VISITORS)

    def __str__(self) -> str:
        return (
            f"health: {self.under_load} consultas sob carga ({self.queries} no total), "
            f"{self.failures} com falha, pior {self.worst:.2f} s, "
            f"maior sequência de falhas {self.outage:.1f} s; "
            f"{min(self.visits)} rodadas completas, visitas por visitante {self.visits}"
        )


async def measure(
    visit: Callable[[], Awaitable[None]],
    query: Callable[[], Awaitable[bool]],
    upload: Callable[[], Coroutine[None, None, None]],
) -> Report:
    """Keep the visitors on the page until the sample is complete; raises LoadError."""
    clock = asyncio.get_running_loop().time
    report = Report()
    open_visits = 0
    load_over = False

    async def visitor(index: int) -> None:
        nonlocal open_visits
        while report.under_load < MIN_QUERIES or not uploading.done():
            open_visits += 1
            await visit()
            open_visits -= 1
            report.visits[index] += 1

    async def probe() -> None:
        failing_since: float | None = None
        while not load_over:
            started, open_before = clock(), open_visits
            ok = await query()
            ended = clock()
            report.queries += 1
            report.worst = max(report.worst, ended - started)
            # A visitor reopens the page without yielding, so fewer open visits means it left.
            report.under_load += min(open_before, open_visits) == VISITORS
            if not ok:
                report.failures += 1
                failing_since = started if failing_since is None else failing_since
            if failing_since is not None:
                report.outage = max(report.outage, ended - failing_since)
            if ok:
                failing_since = None
            if report.outage >= MAX_OUTAGE:
                raise LoadError(f"{MAX_OUTAGE:.0f} s seguidos de falha no health check; {report}")
            await asyncio.sleep(QUERY_INTERVAL)

    try:
        async with asyncio.timeout(TIME_LIMIT), asyncio.TaskGroup() as tasks:
            uploading = tasks.create_task(upload())
            visitors = [tasks.create_task(visitor(i)) for i in range(VISITORS)]
            tasks.create_task(probe())
            await asyncio.wait(visitors)
            load_over = True
    except TimeoutError:
        sent = "terminou" if uploading.done() and not uploading.cancelled() else "não terminou"
        raise LoadError(
            f"teto de {TIME_LIMIT:.0f} s atingido sem fechar a amostra de {MIN_QUERIES} consultas "
            f"sob carga (o envio ao worker {sent}); {report}"
        ) from None
    except ExceptionGroup as group:
        raise group.exceptions[0] from None
    return report


async def run(url: str, command: list[str]) -> Report:
    # Past the limit, so that measure() reports it, but bounded: a thread cannot be cancelled.
    deadline = time.monotonic() + TIME_LIMIT + 5

    async def visit() -> None:
        await asyncio.to_thread(visit_queue, url, deadline - time.monotonic())

    async def query() -> bool:
        curl = ["curl", "-s", "-m", str(QUERY_TIMEOUT), "-w", "\n%{http_code}"]
        done = await asyncio.to_thread(
            subprocess.run, [*curl, f"{url}/_stcore/health"], capture_output=True, text=True
        )
        return done.returncode == 0 and done.stdout.endswith("\n200")

    async def upload() -> None:
        process = await asyncio.create_subprocess_exec(*command)
        try:
            if code := await process.wait():
                raise LoadError(f"envio ao worker falhou durante as visitas (saída {code})")
        finally:
            if process.returncode is None:
                process.kill()

    return await measure(visit, query, upload)


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.demo.load", description=__doc__)
    parser.add_argument("url")
    parser.add_argument("command", nargs="+", help="upload to the worker, run during the visits")
    args = parser.parse_args()
    try:
        print(asyncio.run(run(args.url.rstrip("/"), args.command)))
    except LoadError as error:
        sys.exit(f"FALHOU: {error}")


if __name__ == "__main__":
    main()
