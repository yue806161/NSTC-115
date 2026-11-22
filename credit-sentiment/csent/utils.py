"""Small helpers shared by several stages."""
from __future__ import annotations

import zlib
from collections.abc import Iterable, Iterator


def batched(items: Iterable, size: int) -> Iterator[list]:
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def in_hash_sample(article_id: str, rate: float, salt: str = "") -> bool:
    """Deterministic sample: True for about `rate` of all ids, always the same
    ones. Different salts give independent samples (the 2k corpus uses no
    salt, so the held-out split must use one)."""
    return zlib.crc32(f"{salt}{article_id}".encode()) % 10_000 < int(rate * 10_000)
