"""Lightweight zero-dependency system performance & LLM ping monitor.

Uses Windows ctypes (`GlobalMemoryStatusEx`, `GetSystemTimes`) for instant <1ms
CPU/RAM reads and `nvidia-smi` for optional GPU/VRAM telemetry.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from typing import Any

# Previous CPU tick sample for delta calculation
_last_cpu_times: tuple[int, int] | None = None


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
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]


def _ft_to_int(ft: _FILETIME) -> int:
    return (ft.dwHighDateTime << 32) + ft.dwLowDateTime


def get_ram_info() -> dict[str, float | None]:
    if sys.platform != "win32":
        return {"ram_used_pct": None, "ram_used_gb": None, "ram_total_gb": None}
    try:
        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        total_gb = stat.ullTotalPhys / (1024 ** 3)
        used_gb = (stat.ullTotalPhys - stat.ullAvailPhys) / (1024 ** 3)
        return {
            "ram_used_pct": round(float(stat.dwMemoryLoad), 1),
            "ram_used_gb": round(used_gb, 1),
            "ram_total_gb": round(total_gb, 1),
        }
    except Exception:
        return {"ram_used_pct": None, "ram_used_gb": None, "ram_total_gb": None}


def get_cpu_pct() -> float | None:
    global _last_cpu_times
    if sys.platform != "win32":
        return None
    try:
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        )
        idle_i = _ft_to_int(idle)
        total_i = _ft_to_int(kernel) + _ft_to_int(user)
        if _last_cpu_times is None:
            _last_cpu_times = (idle_i, total_i)
            time.sleep(0.05)
            ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            )
            idle_i = _ft_to_int(idle)
            total_i = _ft_to_int(kernel) + _ft_to_int(user)

        prev_idle, prev_total = _last_cpu_times
        _last_cpu_times = (idle_i, total_i)
        d_total = total_i - prev_total
        d_idle = idle_i - prev_idle
        if d_total <= 0:
            return 0.0
        pct = (1.0 - d_idle / d_total) * 100.0
        return round(max(0.0, min(100.0, pct)), 1)
    except Exception:
        return None


def get_gpu_info() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=1.5,
            text=True,
        ).strip()
        if not out:
            return {"gpu_name": None, "gpu_util_pct": None, "gpu_vram_used_gb": None, "gpu_vram_total_gb": None}
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "gpu_name": parts[0],
            "gpu_util_pct": round(float(parts[1]), 1),
            "gpu_vram_used_gb": round(float(parts[2]) / 1024.0, 2),
            "gpu_vram_total_gb": round(float(parts[3]) / 1024.0, 2),
        }
    except Exception:
        return {"gpu_name": None, "gpu_util_pct": None, "gpu_vram_used_gb": None, "gpu_vram_total_gb": None}


def collect_system_perf(ping_ms: float | None, reachable: bool) -> dict[str, Any]:
    ram = get_ram_info()
    gpu = get_gpu_info()
    return {
        "ping_ms": ping_ms,
        "llm_reachable": reachable,
        "cpu_pct": get_cpu_pct(),
        **ram,
        **gpu,
    }
