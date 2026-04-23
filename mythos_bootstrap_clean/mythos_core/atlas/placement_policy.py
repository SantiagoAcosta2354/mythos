from __future__ import annotations

from dataclasses import dataclass

from mythos_core.shared.types import HardwareProfile


@dataclass
class PlacementPolicy:
    memory_cache_items: int
    shard_cache_items: int
    default_depth: int
    heavy_route_allowed: bool

    def to_dict(self) -> dict[str, int | bool]:
        return {
            "memory_cache_items": self.memory_cache_items,
            "shard_cache_items": self.shard_cache_items,
            "default_depth": self.default_depth,
            "heavy_route_allowed": self.heavy_route_allowed,
        }


def choose_placement(profile: HardwareProfile) -> PlacementPolicy:
    available = profile.available_ram_mb
    if available >= 12000:
        return PlacementPolicy(memory_cache_items=500, shard_cache_items=100, default_depth=3, heavy_route_allowed=True)
    if available >= 6000:
        return PlacementPolicy(memory_cache_items=250, shard_cache_items=50, default_depth=2, heavy_route_allowed=True)
    return PlacementPolicy(memory_cache_items=100, shard_cache_items=20, default_depth=1, heavy_route_allowed=False)
