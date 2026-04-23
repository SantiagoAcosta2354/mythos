def route(request):
    if request.is_ambiguous:
        return 'fallback_reasoning'
    return 'fast_path'
