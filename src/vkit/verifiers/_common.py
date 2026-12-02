"""Shared refusal and duplicate-outcome helpers for verifier adapters."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TypeVar

from vkit.core.outcome import Blocked, BlockedReason

_T = TypeVar("_T")


def refuse(token: str, reason: BlockedReason, detail: str) -> Blocked:
    """A BLOCKED whose detail leads with a stable token that callers and tests match on."""
    return Blocked(reason, f"{token}: {detail}")


def contradiction(
    items: Iterable[_T],
    key: Callable[[_T], str],
    outcome: Callable[[_T], str],
) -> tuple[str, str, str] | None:
    """One id reported twice with different outcomes, or None. Identical repeats are one result."""
    seen: dict[str, str] = {}
    for item in items:
        item_key = key(item)
        item_outcome = outcome(item)
        first = seen.setdefault(item_key, item_outcome)
        if first != item_outcome:
            return (item_key, first, item_outcome)
    return None
