"""The load lasts as long as the sample needs (#107). Time is simulated: no test waits."""

import asyncio
import selectors
from collections.abc import Awaitable, Callable, Coroutine
from itertools import count

import pytest

from helix.demo import load
from helix.demo.load import LoadError, Report, measure


class SimulatedTime(selectors.SelectSelector):
    now = 0.0

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        assert timeout is not None, "every task is stuck"
        self.now += max(0.0, timeout)
        return super().select(0)


class SimulatedLoop(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        self.simulated = SimulatedTime()
        super().__init__(self.simulated)

    def time(self) -> float:
        return self.simulated.now


def lasting(seconds: float) -> Callable[[], Coroutine[None, None, None]]:
    async def action() -> None:
        await asyncio.sleep(seconds)

    return action


def health(
    seconds: float = 0.2, outage: tuple[float, float] = (0, 0)
) -> Callable[[], Awaitable[bool]]:
    """Answers in `seconds`; a query started within `outage` fails after 5 s."""

    async def query() -> bool:
        failing = outage[0] <= asyncio.get_running_loop().time() < outage[1]
        await asyncio.sleep(5 if failing else seconds)
        return not failing

    return query


def simulate(
    visit: Callable[[], Awaitable[None]],
    query: Callable[[], Awaitable[bool]],
    upload: Callable[[], Coroutine[None, None, None]],
) -> Report:
    with asyncio.Runner(loop_factory=SimulatedLoop) as runner:
        return runner.run(measure(visit, query, upload))


@pytest.mark.parametrize("page_seconds", [0.1, 2.0, 10.0, 60.0])
def test_collects_the_sample_under_load_whatever_the_page_speed(page_seconds: float) -> None:
    report = simulate(lasting(page_seconds), health(), lasting(5))
    assert report.under_load >= 12
    assert report.failures == 0
    # 12 queries of 0.2 s, 1 s apart, end at 13.4 s: a page of 10 s needs a second round.
    assert (min(report.visits) > 1) == (page_seconds < 13.4)


def test_visits_go_on_until_the_upload_ends() -> None:
    report = simulate(lasting(2), health(), lasting(40))
    assert min(report.visits) * 2 >= 40


def test_fifteen_seconds_of_consecutive_failures_reject() -> None:
    with pytest.raises(LoadError, match="15 s seguidos de falha"):
        simulate(lasting(2), health(outage=(3, 20)), lasting(5))


def test_shorter_outage_is_tolerated_and_reported() -> None:
    report = simulate(lasting(2), health(outage=(3, 10)), lasting(5))
    assert report.failures == 2
    assert 11 < report.outage < 15


def test_time_limit_rejects_with_the_sample_it_got(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load, "TIME_LIMIT", 10.0)
    with pytest.raises(LoadError, match=r"teto de 10 s .* 12 consultas .*health: 9 consultas"):
        simulate(lasting(2), health(), lasting(5))


def test_query_outside_the_load_does_not_count() -> None:
    """One visitor stays 60 s after the other two left: those queries are not under load."""
    order = count()

    async def visit() -> None:
        await asyncio.sleep(60 if next(order) == 0 else 2)

    report = simulate(visit, health(), lasting(5))
    assert report.under_load == 12
    assert report.queries > 40


def test_upload_failure_rejects() -> None:
    async def upload() -> None:
        await asyncio.sleep(1)
        raise LoadError("envio")

    with pytest.raises(LoadError, match="envio"):
        simulate(lasting(2), health(), upload)
