"""Refresh the reviewed git host registry from ecosyste.ms."""

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

API = "https://repos.ecosyste.ms/api/v1/hosts"
OUTPUT = Path("src/githosts/registry.json")
PAGE_SIZE = 1000
RETRIES = 3


@dataclass(frozen=True)
class RegistryPage:
    """One API page and its advertised inventory size."""

    rows: list[object]
    total_pages: int
    total_count: int


def fetch_page(page: int) -> RegistryPage:
    """Fetch a page, respecting rate-limit backoff."""
    url = f"{API}?{urlencode({'per_page': PAGE_SIZE, 'page': page})}"
    request = Request(url, headers={"User-Agent": "rvx-builds/1.0"})
    for attempt in range(RETRIES):
        try:
            with urlopen(request, timeout=60) as response:
                data = json.load(response)
                total_pages = int(response.headers["total-pages"])
                total_count = int(response.headers["total-count"])
        except HTTPError as exc:
            if exc.code != 429 or attempt == RETRIES - 1:  # noqa: PLR2004
                raise
            time.sleep(max(5, int(exc.headers.get("Retry-After", "30"))))
        else:
            if not isinstance(data, list):
                msg = f"Registry schema changed: page {page} is not an array"
                raise TypeError(msg)
            if total_pages < page or total_count < len(data):
                msg = "Registry pagination metadata is inconsistent"
                raise ValueError(msg)
            return RegistryPage(data, total_pages, total_count)
    msg = "Registry request exhausted retries"
    raise RuntimeError(msg)


def normalize(rows: list[object]) -> dict[str, str]:
    """Validate consumed API fields before accepting a registry update."""
    hosts: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(key), str) for key in ("url", "kind")):
            msg = "Registry schema changed: each host needs string url and kind fields"
            raise ValueError(msg)
        parsed = urlsplit(row["url"])
        authority = parsed.netloc.lower()
        if parsed.scheme not in {"https", "http"} or not authority or parsed.username or parsed.password:
            msg = f"Registry schema changed: invalid host URL {row['url']!r}"
            raise ValueError(msg)
        kind = row["kind"]
        if authority in hosts and hosts[authority] != kind:
            msg = f"Registry has conflicting kinds for {authority}"
            raise ValueError(msg)
        hosts[authority] = kind
    if not hosts:
        msg = "Refusing to replace the registry with an empty list"
        raise ValueError(msg)
    return dict(sorted(hosts.items()))


def refresh(output: Path) -> None:
    """Fetch every page and atomically replace the registry after validation."""
    rows: list[object] = []
    first = fetch_page(1)
    rows.extend(first.rows)
    for page in range(2, first.total_pages + 1):
        batch = fetch_page(page)
        if (batch.total_pages, batch.total_count) != (first.total_pages, first.total_count):
            msg = "Registry inventory changed during pagination, retry the refresh"
            raise ValueError(msg)
        rows.extend(batch.rows)
    if len(rows) != first.total_count:
        msg = f"Incomplete registry: received {len(rows)} of {first.total_count} records"
        raise ValueError(msg)
    hosts = normalize(rows)
    old = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    added = hosts.keys() - old.keys()
    removed = old.keys() - hosts.keys()
    changed = {host for host in hosts.keys() & old.keys() if hosts[host] != old[host]}
    payload = json.dumps(hosts, separators=(",", ":"), sort_keys=True) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    temporary.replace(output)
    print(f"{len(hosts)} hosts: {len(added)} added, {len(removed)} removed, {len(changed)} changed")  # noqa: T201


def main() -> None:
    """Parse the output path and refresh the registry."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    refresh(parser.parse_args().output)


if __name__ == "__main__":
    main()
