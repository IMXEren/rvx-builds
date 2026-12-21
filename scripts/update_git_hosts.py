"""Refresh the reviewed git host registry from ecosyste.ms."""

import argparse
import json
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

API = "https://repos.ecosyste.ms/api/v1/hosts"
OUTPUT = Path("src/githosts/registry.json")
PAGE_SIZES = (1000, 850, 700)
RETRIES = 3


type Records = dict[str, tuple[str, str]]


@dataclass(frozen=True)
class RegistryPage:
    """One API page and its advertised inventory size."""

    rows: list[object]
    total_pages: int
    total_count: int


def fetch_page(page: int, page_size: int = PAGE_SIZES[0]) -> RegistryPage:
    """Fetch a page, respecting rate-limit backoff."""
    url = f"{API}?{urlencode({'per_page': page_size, 'page': page})}"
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
    return _normalize_records(_index_page(rows))


def _index_page(rows: list[object]) -> Records:
    records: Records = {}
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(key), str) for key in ("url", "kind")):
            msg = "Registry schema changed: each host needs string url and kind fields"
            raise ValueError(msg)
        key = row.get("host_url", row["url"])
        if not isinstance(key, str) or not key:
            msg = "Registry schema changed: invalid record identifier"
            raise ValueError(msg)
        if key in records:
            msg = f"Registry inventory repeated the record for {row['url']}"
            raise ValueError(msg)
        records[key] = (row["url"], row["kind"])
    return records


def _normalize_records(records: Records) -> dict[str, str]:
    hosts: dict[str, str] = {}
    for url, kind in records.values():
        parsed = urlsplit(url)
        authority = parsed.netloc.lower()
        if parsed.scheme not in {"https", "http"} or not authority or parsed.username or parsed.password:
            msg = f"Registry schema changed: invalid host URL {url!r}"
            raise ValueError(msg)
        if authority in hosts and hosts[authority] != kind:
            msg = f"Registry has conflicting kinds for {authority}"
            raise ValueError(msg)
        hosts[authority] = kind
    if not hosts:
        msg = "Refusing to replace the registry with an empty list"
        raise ValueError(msg)
    return dict(sorted(hosts.items()))


def _merge_records(target: Records, source: Records) -> None:
    for key, record in source.items():
        if target.setdefault(key, record) != record:
            msg = f"Registry record changed during refresh: {key}"
            raise ValueError(msg)


def _fetch_inventory(page_size: int) -> tuple[int, Records]:
    first = fetch_page(1, page_size)
    records = _index_page(first.rows)
    received = len(first.rows)
    for page in range(2, first.total_pages + 1):
        batch = fetch_page(page, page_size)
        if (batch.total_pages, batch.total_count) != (first.total_pages, first.total_count):
            msg = "Registry inventory changed during pagination, retry the refresh"
            raise ValueError(msg)
        _merge_records(records, _index_page(batch.rows))
        received += len(batch.rows)
    if received != first.total_count:
        msg = f"Incomplete registry: received {received} of {first.total_count} records"
        raise ValueError(msg)
    return first.total_count, records


def _fetch_complete_inventory() -> dict[str, str]:
    # Repository counts can tie or change at page boundaries.
    expected, combined = _fetch_inventory(PAGE_SIZES[0])
    if len(combined) == expected:
        return _normalize_records(combined)
    seen = Counter(combined.keys())
    for page_size in PAGE_SIZES[1:]:
        total, records = _fetch_inventory(page_size)
        if total != expected:
            msg = "Registry inventory changed between page layouts"
            raise ValueError(msg)
        _merge_records(combined, records)
        if len(records) == expected and len(combined) == expected:
            return _normalize_records(records)
        seen.update(records.keys())
    confirmed = sum(count > 1 for count in seen.values())
    if len(combined) != expected or confirmed != expected:
        msg = (
            f"Inconsistent registry: {len(combined)} unique records, "
            f"{confirmed} confirmed across layouts, expected {expected}"
        )
        raise ValueError(msg)
    print(f"Recovered {expected} records across page layouts.")  # noqa: T201
    return _normalize_records(combined)


def refresh(output: Path, summary: Path | None = None) -> None:
    """Fetch every page and atomically replace the registry after validation."""
    hosts = _fetch_complete_inventory()
    old = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    added = hosts.keys() - old.keys()
    removed = old.keys() - hosts.keys()
    changed = {host for host in hosts.keys() & old.keys() if hosts[host] != old[host]}
    payload = json.dumps(hosts, separators=(",", ":"), sort_keys=True) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_text(payload, encoding="utf-8", newline="\n")
    temporary.replace(output)
    title = f"{len(hosts)} hosts: {len(added)} added, {len(removed)} removed, {len(changed)} changed"
    print(title)  # noqa: T201
    if summary is not None:
        details = [
            *(f"+ {host}: {hosts[host]}" for host in sorted(added)),
            *(f"- {host}: {old[host]}" for host in sorted(removed)),
            *(f"~ {host}: {old[host]} -> {hosts[host]}" for host in sorted(changed)),
        ]
        with summary.open("a", encoding="utf-8") as report:
            report.write(f"## Git host registry\n\n{title}\n")
            if details:
                report.write("\n```text\n" + "\n".join(details) + "\n```\n")


def main() -> None:
    """Parse the output path and refresh the registry."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    refresh(args.output, args.summary)


if __name__ == "__main__":
    main()
