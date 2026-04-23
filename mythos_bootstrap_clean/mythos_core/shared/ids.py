from __future__ import annotations

import itertools
import time
import uuid

_counter = itertools.count()

def new_id(prefix: str) -> str:
    return f"{prefix}_{int(time.time() * 1000)}_{next(_counter)}_{uuid.uuid4().hex[:8]}"
