"""Portable operations on coinjoin-analysis records. Standard library only, Python 3.8+."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple


FALSE_POSITIVES = "false_cjtxs.json"


def false_positive_files(directory: Path) -> list[Path]:
    """The base list and its dot-suffixed supplements in reproducible order."""
    base = directory / FALSE_POSITIVES
    return [path for path in (base, *sorted(directory.glob(FALSE_POSITIVES + ".*"))) if path.is_file()]


def wasabi_filter_roots(scanner: Path) -> tuple[Path, Path]:
    return scanner / "wasabi2", scanner / "wasabi2_others"


def pool_filter_files(pool: Path) -> list[Path]:
    """The candidate pool has its own list with the investigated category removed."""
    folders = [pool]
    if pool.name.startswith("wasabi2_") and pool.name != "wasabi2_unknown_stdenom_rbf_notap_onechange":
        folders = list(dict.fromkeys((*wasabi_filter_roots(pool.parent), pool)))
    return [path for directory in folders for path in false_positive_files(directory)]


def read_false_positives(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    for reason, values in data.items():
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise ValueError(f"Expected a list of transaction IDs at {reason!r} in {path}")
    return data


def false_positive_groups(paths: Iterable[Path]) -> dict[str, set[str]]:
    """Merge transaction IDs by reason without counting a repeated decision twice."""
    groups: dict[str, set[str]] = {}
    for path in paths:
        for reason, values in read_false_positives(path).items():
            groups.setdefault(reason, set()).update(values)
    return groups


def false_positive_txids(paths: Iterable[Path]) -> set[str]:
    return {txid for group in false_positive_groups(paths).values() for txid in group}


def remove_false_positives(coinjoins: dict, excluded: Iterable[str]) -> dict:
    """Remove only listed transactions and return the removed records for auditing."""
    return {txid: coinjoins.pop(txid) for txid in excluded if txid in coinjoins}


def output_frequencies(values: Iterable[int | None]) -> Counter[int]:
    """Count known satoshi amounts within one transaction."""
    return Counter(value for value in values if value is not None)


def repeated_values(counts: Counter[int]) -> dict[int, int]:
    """The analyzer's is_standard_denom flag means a repeated output amount."""
    return {value: count for value, count in counts.items() if count > 1}


FROM_COORDINATOR = "MIX_REMIX_FROM_OTHER_COORDINATOR"
TO_COORDINATOR = "MIX_REMIX_TO_OTHER_COORDINATOR"
_POOL_EVENTS = {FROM_COORDINATOR: "MIX_ENTER", TO_COORDINATOR: "MIX_LEAVE"}
_FRIENDS = ("MIX_REMIX_FRIENDS", "MIX_REMIX_FRIENDS_WW1")


def pool_event(coin: dict) -> str | None:
    """Project a direct transfer across known coordinators onto one pool."""
    event = coin.get("mix_event_type")
    transfer = coin.get("coordinator_event_type")
    if event == "MIX_REMIX" and isinstance(transfer, str):
        return _POOL_EVENTS.get(transfer, event)
    return event


class LiquidityFlow(NamedTuple):
    entering: list[int]
    friends: list[int]
    leaving: list[dict]
    staying: list[int]

    @property
    def inflow(self) -> int:
        return sum(self.entering) + sum(self.friends)

    def amounts(self, is_fast: Callable[[dict], bool]) -> tuple[int, int, int, int]:
        """Inflow, outflow, fast outflow and unspent amount, in satoshis."""
        leaving = sum(coin["value"] or 0 for coin in self.leaving)
        fast = sum(coin["value"] or 0 for coin in self.leaving if is_fast(coin))
        return self.inflow, leaving, fast, sum(self.staying)


def liquidity_flow(
    inputs: Iterable[dict], outputs: Iterable[dict], *, by_coordinator: bool = False, event_key: str = "mix_event_type"
) -> LiquidityFlow:
    """Aggregate the analyzer's recorded events, retaining leaving coins for spend-time analyses."""
    flow = LiquidityFlow([], [], [], [])
    for coin in inputs:
        event = pool_event(coin) if by_coordinator else coin.get(event_key)
        if event == "MIX_ENTER":
            flow.entering.append(coin["value"] or 0)
        elif event in _FRIENDS:
            flow.friends.append(coin["value"] or 0)
    for coin in outputs:
        event = pool_event(coin) if by_coordinator else coin.get(event_key)
        if event == "MIX_LEAVE":
            flow.leaving.append(coin)
        elif event == "MIX_STAY":
            flow.staying.append(coin["value"] or 0)
    return flow
