"""`python -m helix.demo.smoke URL`: open the public page as a browser does and check the queue.

Speaks Streamlit's own websocket protocol, so it proves page -> session -> API -> database from
the public port only. Works on the container in CI and on the deployed URL.
"""

import argparse
import json
import sys
import time

import httpx
from streamlit.proto.BackMsg_pb2 import BackMsg
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
from websockets.sync.client import connect

QUEUE_TITLE = "Fila de exceções"


class QueueNotShownError(Exception):
    """The page opened without the processed queue."""


def wait_until_up(url: str, timeout: float) -> float:
    """Seconds until the health endpoint and the page answer 200."""
    started = time.monotonic()
    while True:
        try:
            pages = [httpx.get(f"{url}{p}", timeout=90) for p in ("/_stcore/health", "/")]
            if all(r.status_code == 200 for r in pages):
                return time.monotonic() - started
        except httpx.TransportError:
            pass
        if time.monotonic() - started > timeout:
            raise TimeoutError(f"{url} not up after {timeout:.0f} s")
        time.sleep(0.5)


def open_queue(url: str, timeout: float) -> tuple[list[str], list[str]]:
    """Run the first page in a new session; returns (headings, alert texts) on the screen."""
    headings: list[str] = []
    alerts: list[str] = []
    stream = f"{url.replace('http', 'ws', 1)}/_stcore/stream"
    deadline = time.monotonic() + timeout
    with connect(stream, subprotocols=None, max_size=None, open_timeout=timeout) as ws:
        hello = BackMsg()
        hello.rerun_script.query_string = ""
        ws.send(hello.SerializeToString())
        while True:
            data = ws.recv(timeout=max(0.0, deadline - time.monotonic()))
            msg = ForwardMsg.FromString(data if isinstance(data, bytes) else data.encode())
            kind = msg.WhichOneof("type")
            if kind == "script_finished":
                return headings, alerts
            if kind == "delta" and msg.delta.WhichOneof("type") == "new_element":
                element = msg.delta.new_element
                match element.WhichOneof("type"):
                    case "heading":
                        headings.append(element.heading.body)
                    case "alert":
                        alerts.append(element.alert.body)
                    case "exception":
                        alerts.append(element.exception.message)


def visit_queue(url: str, timeout: float) -> None:
    """One visit: wait for the page, open the queue and print the timings."""
    boot = wait_until_up(url, timeout)
    started = time.monotonic()
    headings, alerts = open_queue(url, timeout)
    result = {
        "up_seconds": round(boot, 1),
        "first_page_seconds": round(time.monotonic() - started, 1),
        "queue_documents": len(headings) - 1,
        "alerts": alerts,
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if QUEUE_TITLE not in headings or len(headings) < 2 or alerts:
        raise QueueNotShownError("the page did not show the processed queue")


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.demo.smoke", description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args()
    try:
        visit_queue(args.url.rstrip("/"), args.timeout)
    except QueueNotShownError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
