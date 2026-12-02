"""Zero-dependency Windows host RAM and CPU utilization monitor (ADR-002 >92% alert)."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass
class HostResourceSample:
    ram_pct: Optional[float]
    cpu_pct: Optional[float]


class _MEMORYSTATUSEX(ctypes.Structure):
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


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_ulong),
        ("dwHighDateTime", ctypes.c_ulong),
    ]


def _filetime_to_int(ft: _FILETIME) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


class HostResourceMonitor:
    """Samples Windows host RAM% and CPU% via kernel32 ctypes without psutil."""

    def __init__(self) -> None:
        self._prev_times: Optional[Tuple[int, int, int]] = None

    def sample(self) -> HostResourceSample:
        if sys.platform != "win32":
            return HostResourceSample(ram_pct=None, cpu_pct=None)
        return HostResourceSample(
            ram_pct=self._sample_ram_pct(),
            cpu_pct=self._sample_cpu_pct(),
        )

    def _sample_ram_pct(self) -> Optional[float]:
        try:
            stat = _MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return None
            if stat.ullTotalPhys == 0:
                return float(stat.dwMemoryLoad)
            used = stat.ullTotalPhys - stat.ullAvailPhys
            return round((used / stat.ullTotalPhys) * 100.0, 1)
        except Exception:
            return None

    def _sample_cpu_pct(self) -> Optional[float]:
        try:
            idle = _FILETIME()
            kernel = _FILETIME()
            user = _FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            ):
                return None
            cur = (_filetime_to_int(idle), _filetime_to_int(kernel), _filetime_to_int(user))
            prev = self._prev_times
            self._prev_times = cur
            if prev is None:
                return None
            d_idle = cur[0] - prev[0]
            d_kernel = cur[1] - prev[1]
            d_user = cur[2] - prev[2]
            total = d_kernel + d_user
            if total <= 0:
                return None
            busy = max(0, total - d_idle)
            return round(min(100.0, (busy / total) * 100.0), 1)
        except Exception:
            return None
