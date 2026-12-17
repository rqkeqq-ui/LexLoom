"""Shared size estimates for preview, execution and agent leases."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import TypeVar

from .tokens import protect

T = TypeVar('T')
MODELS = ('openai', 'claude', 'chatgpt')
MAX_ROWS = 10000


def estimate(text: str) -> int:
    """Proxy, not a tokenizer. Budget more for non-ASCII and game markers."""
    return (len(text.encode('utf-8')) + 2) // 3 + text.count('⟦') * 3 + 1


def costs(source: str) -> tuple[int, int]:
    size = estimate(protect(source).text)
    return size + 12, size * 2 + 8


def capacity(options: dict, overhead: int = 0) -> tuple[int, int]:
    context = options.get('context_window') or 32768
    response = options.get('response_tokens') or 8000
    reserve = 100 - options.get('reserve_percent', 20)
    return context * reserve // 100 - 512 - overhead, response * reserve // 100


def batches(rows: Iterable[T], limit: int, text: Callable[[T], str],
            options: dict, overhead: int = 0) -> Iterator[list[T]]:
    context, output = capacity(options, overhead)
    batch = []
    used = generated = 0
    for row in rows:
        src, dst = costs(text(row))
        if batch and (len(batch) >= limit or used + src + dst > context or generated + dst > output):
            yield batch
            batch = []
            used = generated = 0
        # A localization key is indivisible. Reject before sending a truncated value.
        if src + dst > context or dst > output:
            raise ValueError('Одна строка превышает бюджет. Увеличьте контекст или лимит ответа.')
        used += src + dst
        generated += dst
        batch.append(row)
    if batch:
        yield batch
