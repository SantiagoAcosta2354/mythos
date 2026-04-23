def test_ambiguous_request_uses_fallback_reasoning():
    assert route(ambiguous_request) == 'fallback_reasoning'
