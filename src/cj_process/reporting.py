"""Portable operations on coinjoin-analysis records. Standard library only, Python 3.8+."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path


FALSE_POSITIVES = "false_cjtxs.json"


def false_positive_files(directory: Path) -> list[Path]:
    """The base list and its dot-suffixed supplements."""
    base = directory / FALSE_POSITIVES
    return [base, *directory.glob(FALSE_POSITIVES + ".*")]


def wasabi_filter_roots(scanner: Path) -> tuple[Path, Path]:
    return scanner / "wasabi2", scanner / "wasabi2_others"


def remove_false_positives(coinjoins: dict, excluded: Iterable[str]) -> dict:
    """Remove only listed transactions and return the removed records for auditing."""
    return {txid: coinjoins.pop(txid) for txid in excluded if txid in coinjoins}
