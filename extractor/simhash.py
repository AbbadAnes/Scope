from __future__ import annotations

import hashlib
import re

_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)
_BITS = 64


def _tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in _TOKEN_RE.finditer(text or "")]


def _token_hash(token: str) -> int:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)


def simhash(text: str) -> str:
    tokens = _tokenize(text)
    if not tokens:
        return "0" * 16

    weights = [0] * _BITS
    for token in tokens:
        value = _token_hash(token)
        for idx in range(_BITS):
            if value & (1 << idx):
                weights[idx] += 1
            else:
                weights[idx] -= 1

    fingerprint = 0
    for idx, weight in enumerate(weights):
        if weight >= 0:
            fingerprint |= 1 << idx

    return f"{fingerprint:016x}"
