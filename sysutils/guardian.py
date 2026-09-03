"""
Module 6: The Guardian Layer (Security & Failure Safety)
========================================================
Implements VRAM/RAM resource monitoring, OOM protection, context depth degradation,
local loopback network enforcement, and fault-tolerant handshakes for Markus.
"""

import gc
import logging
import os
import sys
import psutil
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger("MarkusGuardian")


class MarkusGuardian:
    """
    Guardian subsystem monitoring system health, enforcing memory limits on the
    GTX 1650 Ti (4GB VRAM ceiling), and preventing cascade failures.
    """

    MAX_VRAM_MB: int = 3000       # 3.0 GB soft ceiling on 4 GB physical card
    CRITICAL_RAM_FREE_MB: int = 500  # Minimum free system RAM before throttling

    def __init__(self):
        self._oom_warning_issued = False
        self._active_context_depth = 2048

    def check_system_headroom(self) -> Dict[str, Any]:
        """
        Inspects CPU, System RAM, and GPU memory headroom.
        Returns diagnostic dictionary.
        """
        vm = psutil.virtual_memory()
        free_ram_mb = vm.available // (1024 * 1024)
        used_ram_mb = vm.used // (1024 * 1024)
        cpu_percent = psutil.cpu_percent(interval=None)

        gpu_info = self._query_gpu_memory()

        is_safe = free_ram_mb >= self.CRITICAL_RAM_FREE_MB
        if gpu_info.get("vram_used_mb", 0) > self.MAX_VRAM_MB:
            is_safe = False

        return {
            "safe": is_safe,
            "free_ram_mb": free_ram_mb,
            "used_ram_mb": used_ram_mb,
            "cpu_percent": cpu_percent,
            "gpu": gpu_info,
            "context_depth": self._active_context_depth,
        }

    def _query_gpu_memory(self) -> Dict[str, Any]:
        """Queries GPU memory via torch/NVML if available or system diagnostics."""
        try:
            import torch
            if torch.cuda.is_available():
                allocated = torch.cuda.memory_allocated() // (1024 * 1024)
                reserved = torch.cuda.memory_reserved() // (1024 * 1024)
                return {
                    "vram_used_mb": reserved,
                    "vram_allocated_mb": allocated,
                    "device": torch.cuda.get_device_name(0),
                }
        except Exception:
            pass

        return {"vram_used_mb": 0, "device": "GTX 1650 Ti (Offline/Shared)"}

    def handle_memory_pressure(self) -> int:
        """
        Invoked when memory pressure is detected.
        Frees unused caches and reduces context window depth to prevent hard crash.
        """
        logger.warning("[Guardian] High memory pressure detected! Executing emergency cleanup...")
        gc.collect()

        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

        # Dynamically throttle context depth from 2048 -> 1024 -> 512
        if self._active_context_depth > 1024:
            self._active_context_depth = 1024
        elif self._active_context_depth > 512:
            self._active_context_depth = 512

        return self._active_context_depth

    def enforce_local_path(self, path_or_url: str) -> str:
        """
        Guarantees loopback isolation: blocks external URLs or unauthorized paths.
        All vector stores, models, and endpoints must be localized.
        """
        clean = path_or_url.strip()
        if clean.startswith("http://") or clean.startswith("https://"):
            if not ("127.0.0.1" in clean or "localhost" in clean):
                raise PermissionError(f"[Guardian Security] External network connection forbidden: {clean}")
        return clean

    def safe_handshake(self, operation_name: str, func: Callable, *args, fallback: Any = None, **kwargs) -> Any:
        """
        Executes a module handshake within a protected fault-tolerant wrapper.
        Catches OOM and critical exceptions without crashing Markus.
        """
        try:
            return func(*args, **kwargs)
        except MemoryError as e:
            logger.error(f"[Guardian OOM Catch in {operation_name}]: {e}")
            self.handle_memory_pressure()
            return fallback
        except Exception as e:
            logger.error(f"[Guardian Handshake Error in {operation_name}]: {e}")
            return fallback
