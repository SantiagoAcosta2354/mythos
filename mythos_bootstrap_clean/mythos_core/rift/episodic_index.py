from __future__ import annotations

from mythos_core.shared.types import MemoryItem


class EpisodicIndex:
    def rank(self, items: list[MemoryItem]) -> list[MemoryItem]:
        return sorted(items, key=lambda item: (item.last_access_at, item.created_at), reverse=True)
