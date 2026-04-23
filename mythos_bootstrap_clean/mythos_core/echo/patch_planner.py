from __future__ import annotations

from mythos_core.shared.utils import keyword_signature


def plan_patch(request_text: str, response_text: str) -> dict[str, object]:
    signature = keyword_signature(request_text, limit=8)
    hint = response_text.splitlines()[0][:160] if response_text.strip() else "structured_response"
    return {"signature": signature, "hint": hint}
