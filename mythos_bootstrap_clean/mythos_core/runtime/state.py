from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RuntimeState:
    caches: dict[str, Any] = field(default_factory=dict)
