"""Best-effort, dependency-light resource telemetry for hybrid routing."""
from __future__ import annotations

import os
from dataclasses import dataclass

from aarohi.routing import ResourceSnapshot


@dataclass(frozen=True, slots=True)
class ResourceReport:
    available_memory_gb: float | None
    total_memory_gb: float | None
    cpu_load_percent: float | None
    source: str


def _windows_memory() -> tuple[float | None, float | None]:
    if os.name != "nt":
        return None, None
    import ctypes

    class MemoryStatus(ctypes.Structure):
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

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    unit = 1024 ** 3
    return status.ullAvailPhys / unit, status.ullTotalPhys / unit


def collect_resources(
    *, internet_available: bool = False, remote_worker_available: bool = False,
) -> tuple[ResourceReport, ResourceSnapshot]:
    """Collect metrics without requiring psutil; unavailable values remain None."""
    available = total = cpu = None
    source = "unknown"
    try:
        import psutil  # type: ignore[import-not-found]

        memory = psutil.virtual_memory()
        available = memory.available / (1024 ** 3)
        total = memory.total / (1024 ** 3)
        cpu = float(psutil.cpu_percent(interval=0.1))
        source = "psutil"
    except ImportError:
        available, total = _windows_memory()
        source = "windows-api" if available is not None else "unavailable"
    except (OSError, RuntimeError):
        available, total = _windows_memory()
        source = "windows-api-fallback" if available is not None else "partial"

    report = ResourceReport(available, total, cpu, source)
    snapshot = ResourceSnapshot(
        available_memory_gb=available,
        cpu_load_percent=cpu,
        internet_available=internet_available,
        remote_worker_available=remote_worker_available,
    )
    return report, snapshot
