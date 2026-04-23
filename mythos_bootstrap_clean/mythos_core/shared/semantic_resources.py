from __future__ import annotations

from dataclasses import dataclass


PHRASE_ALIASES: dict[str, list[str]] = {
    "symmetric encryption": ["secret key encryption", "secret-key encryption", "same key encryption", "cifrado simetrico"],
    "secret key encryption": ["symmetric encryption", "secret-key encryption", "same key"],
    "secret-key encryption": ["symmetric encryption", "secret key encryption", "same key"],
    "asymmetric encryption": ["public key encryption", "public-key encryption", "public private key", "cifrado asimetrico"],
    "public key encryption": ["asymmetric encryption", "public-key encryption", "public key", "private key"],
    "public-key encryption": ["asymmetric encryption", "public key encryption", "public key", "private key"],
    "stream cipher": ["stream-cipher", "keystream", "cipher stream", "cifrado en flujo"],
    "block cipher": ["block-cipher", "fixed block", "blocks of data", "cifrado por bloques"],
    "block ciphers": ["block cipher", "block-cipher", "fixed block", "blocks of data", "cifrado por bloques"],
    "catastrophic forgetting": ["forgetting", "loses performance", "previously learned tasks", "olvido catastrofico"],
    "routing system": ["router", "routing", "enrutamiento", "compute routing", "budget routing"],
    "ambiguous requests": ["ambiguous request", "ambiguous_request", "ambiguous routing requests"],
    "deep reasoning": ["deeper reasoning", "deep_reasoning", "reasoning path"],
    "fast path": ["fast_path", "shallow path", "shallow paths"],
    "continual learning": ["continuous learning", "lifelong learning", "aprendizaje continuo"],
}

TOKEN_ALIASES: dict[str, list[str]] = {
    "cipher": ["cifrado", "encryption"],
    "ciphers": ["cipher", "cifrado", "encryption"],
    "encryption": ["cifrado", "cipher"],
    "key": ["clave"],
    "keys": ["key", "clave"],
    "public": ["publica"],
    "private": ["privada"],
    "routing": ["router", "enrutamiento"],
    "router": ["routing", "enrutamiento"],
    "ambiguous": ["ambiguity", "ambiguous_request"],
    "requests": ["request"],
    "reasoning": ["deep_reasoning", "deeper"],
    "fast": ["fast_path", "shallow"],
    "path": ["route", "routing"],
    "computation": ["compute", "computo", "cost"],
    "compute": ["computation", "computo"],
    "efficient": ["efficiency", "eficiente"],
    "difference": ["compare", "versus", "vs", "diferencia"],
    "definition": ["define", "meaning"],
}

HABIT_FAMILIES: dict[str, set[str]] = {
    "crypto": {"aes", "rsa", "cipher", "cifrado", "encryption", "key", "clave", "hashing"},
    "memory": {"memory", "memoria", "forgetting", "olvido", "learning", "aprendizaje"},
    "routing": {"routing", "router", "enrutamiento", "computation", "compute", "cost", "complexity"},
}


@dataclass(frozen=True)
class SemanticResources:
    phrase_aliases: dict[str, list[str]]
    token_aliases: dict[str, list[str]]
    habit_families: dict[str, set[str]]


def load_semantic_resources() -> SemanticResources:
    return SemanticResources(
        phrase_aliases=PHRASE_ALIASES,
        token_aliases=TOKEN_ALIASES,
        habit_families=HABIT_FAMILIES,
    )
