from __future__ import annotations

from dataclasses import dataclass

from mythos_core.shared.types import HardwareProfile


@dataclass
class QuantizationPolicy:
    semantic_signature_limit: int
    compression_level: int

    def to_dict(self) -> dict[str, int]:
        return {
            "semantic_signature_limit": self.semantic_signature_limit,
            "compression_level": self.compression_level,
        }


def choose_quantization(profile: HardwareProfile) -> QuantizationPolicy:
    if profile.available_ram_mb >= 12000:
        return QuantizationPolicy(semantic_signature_limit=12, compression_level=6)
    if profile.available_ram_mb >= 6000:
        return QuantizationPolicy(semantic_signature_limit=8, compression_level=5)
    return QuantizationPolicy(semantic_signature_limit=6, compression_level=4)
