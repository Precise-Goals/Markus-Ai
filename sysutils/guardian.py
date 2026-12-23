"""How much memory this computer has left."""

import os
import shutil
import subprocess
from typing import NamedTuple, Optional


class GpuMemory(NamedTuple):
    name: str
    used_mb: int
    total_mb: int


def gpu_memory() -> Optional[GpuMemory]:
    """Real use of the first NVIDIA card by every program, or None without one."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        ).stdout
        name, used, total = out.splitlines()[0].rsplit(", ", 2)
        return GpuMemory(name, int(used), int(total))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
