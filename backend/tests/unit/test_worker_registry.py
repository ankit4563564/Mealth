from __future__ import annotations

import pytest

from app.workers.queue import ClaimedJob
from app.workers.runner import HandlerRegistry


async def _noop(_: ClaimedJob) -> None:
    return None


def test_registry_rejects_duplicate_kinds() -> None:
    registry = HandlerRegistry()
    registry.register("documents.ocr", _noop)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("documents.ocr", _noop)
    assert registry.kinds == ["documents.ocr"]
