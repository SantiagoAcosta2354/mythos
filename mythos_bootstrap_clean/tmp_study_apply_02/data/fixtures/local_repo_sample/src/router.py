def route(request):
    """Return the reasoning mode for a request."""
    if request.is_ambiguous:
        return "deep_reasoning"
    return "fast_path"

