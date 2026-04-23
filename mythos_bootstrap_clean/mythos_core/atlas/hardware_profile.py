from __future__ import annotations

import os
import platform
import shutil
import sys

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None

from mythos_core.shared.types import HardwareProfile


def read_hardware_profile(root_path: str) -> HardwareProfile:
    cpu_count = os.cpu_count() or 1
    if psutil is not None:
        mem = psutil.virtual_memory()
        total_ram_mb = int(mem.total / (1024 * 1024))
        available_ram_mb = int(mem.available / (1024 * 1024))
    else:  # pragma: no cover
        total_ram_mb = 0
        available_ram_mb = 0

    disk = shutil.disk_usage(root_path)
    disk_free_mb = int(disk.free / (1024 * 1024))

    return HardwareProfile(
        cpu_count=cpu_count,
        total_ram_mb=total_ram_mb,
        available_ram_mb=available_ram_mb,
        disk_free_mb=disk_free_mb,
        platform=platform.platform(),
        python_version=sys.version.split()[0],
    )
