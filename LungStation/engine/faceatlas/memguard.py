"""Memory budget for the engine.

The viewer is expected to stay under a hard RAM budget (default 12 GB) even on
large microCT series, so every large allocation is planned against the budget
and the working grids are downsampled when they would not fit.

Shares (of the *engine* budget, which already excludes the OS + Electron):

    display volume   ≤ 45 %   (int16 HU grid used by MPR)
    VR working grid  ≤ 10 %   (int16 volume re-sampled for volume rendering)
    edit masks       ≤ 10 %   (bool arrays on the VR grid: cut/erase/crop/shell)
    skill pipeline   ≤ 25 %   (NIfTI export + the skill's float features)
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Tuple

MB = 1024 * 1024
GB = 1024 * MB

DISPLAY_SHARE = 0.45
VR_SHARE = 0.10
MASK_SHARE = 0.10
PIPELINE_SHARE = 0.25

# the skill builds ~7 float64/float32 feature volumes over the masked voxels
SKILL_BYTES_PER_VOXEL = 14.0


def rss_bytes() -> int:
    """Resident set size of this process (no third-party deps)."""
    try:
        import psutil  # type: ignore
        return int(psutil.Process().memory_info().rss)
    except Exception:                                       # noqa: BLE001
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return int(counters.WorkingSetSize)
        except Exception:                                   # noqa: BLE001
            return 0
        return 0
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def total_ram_bytes() -> int:
    if sys.platform == "win32":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys)
        except Exception:                                   # noqa: BLE001
            pass
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
    except Exception:                                       # noqa: BLE001
        return 0


@dataclass
class Plan:
    """How big each grid may get, and what was scaled down to get there."""

    dims: Tuple[int, int, int]
    requested_k: int
    factor: int
    bytes_needed: int
    budget_bytes: int
    kind: str

    @property
    def scaled(self) -> bool:
        return self.factor > max(1, self.requested_k)


class MemoryBudget:
    def __init__(self, total_gb: float = 12.0, reserve_gb: float = 2.0) -> None:
        total = float(total_gb) * GB if total_gb else 12.0 * GB
        phys = total_ram_bytes()
        if phys:
            total = min(total, phys)                     # never plan beyond the machine
        self.total = int(total)
        self.reserve = int(min(total * 0.25, max(reserve_gb * GB, 0)))
        self.engine = max(int(self.total - self.reserve), int(total * 0.5))

    # ------------------------------------------------------------------ plans
    def display_budget(self) -> int:
        return int(self.engine * DISPLAY_SHARE)

    def vr_budget(self) -> int:
        return int(self.engine * VR_SHARE)

    def mask_budget(self) -> int:
        return int(self.engine * MASK_SHARE)

    def pipeline_voxels(self) -> int:
        budget = int(self.engine * PIPELINE_SHARE)
        return max(2_000_000, int(budget / SKILL_BYTES_PER_VOXEL))

    def plan(self, dims: Tuple[int, int, int], max_dim: int,
             bytes_per_voxel: float, budget_bytes: int, kind: str) -> Plan:
        """Choose a downsample factor so ``dims/k`` fits ``budget_bytes``."""
        nz, ny, nx = (max(1, int(d)) for d in dims)
        requested_k = max(1, int(-(-max(nz, ny, nx) // max(1, int(max_dim)))))
        k = requested_k
        while k < 64:
            est = (nz / k) * (ny / k) * (nx / k) * bytes_per_voxel
            if est <= budget_bytes:
                break
            k += 1
        est = int((nz / k) * (ny / k) * (nx / k) * bytes_per_voxel)
        return Plan((nz, ny, nx), requested_k, k, est, int(budget_bytes), kind)

    def describe(self) -> Dict:
        used = rss_bytes()
        return {
            "budget_mb": round(self.total / MB, 0),
            "engine_mb": round(self.engine / MB, 0),
            "rss_mb": round(used / MB, 0),
            "display_cap_mb": round(self.display_budget() / MB, 0),
            "vr_cap_mb": round(self.vr_budget() / MB, 0),
            "pipeline_max_voxels": self.pipeline_voxels(),
            "usage_pct": round(100.0 * used / self.total, 1) if self.total else 0.0,
        }
