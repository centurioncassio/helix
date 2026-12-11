"""`python -m helix.demo.smoke URL`: open the public page as a browser does and check the queue.

Loads the page and its script, then asks the API the same question the queue screen asks, all
from the public origin only: proves page -> API -> database. Works on the container in CI and on
the deployed URL.
"""

import argparse
import json
import re
import sys
import time

import httpx

SCRIPT = re.compile(r'<script[^>]+src="(/assets/[^"]+\.js)"')
ROOT_ELEMENT = '<div id="root">'


class QueueNotShownError(Exception):
    """The page opened without the processed queue."""


def wait_until_up(url: str, timeout: float) -> float:
    """Seconds until the page answers 200."""
    started = time.monotonic()
    while True:
        try:
            if httpx.get(f"{url}/", timeout=90).status_code == 200:
                return time.monotonic() - started
        except httpx.TransportError:
            pass
        if time.monotonic() - started > timeout:
            raise TimeoutError(f"{url} not up after {timeout:.0f} s")
        time.sleep(0.5)


def open_queue(url: str, timeout: float) -> int:
    """Load the page, its script and the queue; returns how many documents the queue lists."""
    with httpx.Client(base_url=url, timeout=timeout) as client:
        page = client.get("/")
        script = SCRIPT.search(page.text)
        if page.status_code != 200 or ROOT_ELEMENT not in page.text or script is None:
            raise QueueNotShownError("the page is not the web interface")
        asset = client.get(script.group(1))
        if asset.status_code != 200:
            raise QueueNotShownError(f"the page script answered {asset.status_code}")
        queue = client.get("/api/v1/exceptions")
        if queue.status_code != 200:
            raise QueueNotShownError(f"the queue answered {queue.status_code}")
        documents = queue.json()
        if not isinstance(documents, list):
            raise QueueNotShownError("the queue is not a list")
        return len(documents)


def visit_queue(url: str, timeout: float) -> None:
    """One visit: wait for the page, open the queue and print the timings."""
    boot = wait_until_up(url, timeout)
    started = time.monotonic()
    documents = open_queue(url, timeout)
    result = {
        "up_seconds": round(boot, 1),
        "first_page_seconds": round(time.monotonic() - started, 1),
        "queue_documents": documents,
    }
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if documents == 0:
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
