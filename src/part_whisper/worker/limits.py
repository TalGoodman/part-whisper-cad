"""Memory limits for the worker processes.

Windows: a job object. Linux: a resource limit that the process sets for itself. Everywhere, also
on macOS which has neither: the app watches the memory and ends the process.

Owner: geometry.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import sys
from typing import Any

import psutil

_windows: Any = ctypes
"""`WinDLL` and `get_last_error` exist only on Windows."""

_PROCESS_MEMORY = 0x0100
_DIE_ON_UNHANDLED_EXCEPTION = 0x0400
_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMITS = 9
_SET_QUOTA_AND_TERMINATE = 0x0100 | 0x0001


class _BasicLimits(ctypes.Structure):
    _fields_ = (
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    )


class _ExtendedLimits(ctypes.Structure):
    _fields_ = (
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    )


class WindowsJob:
    """A process that is in this job can't use more memory, and ends when the app ends."""

    def __init__(self, memory_limit: int) -> None:
        self._limit = memory_limit
        self._api: Any = _windows.WinDLL("kernel32", use_last_error=True)
        self._api.CreateJobObjectW.restype = ctypes.c_void_p
        self._api.OpenProcess.restype = ctypes.c_void_p
        self._job: int | None = self._api.CreateJobObjectW(None, None)
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = (
            _PROCESS_MEMORY | _DIE_ON_UNHANDLED_EXCEPTION | _KILL_ON_JOB_CLOSE
        )
        limits.ProcessMemoryLimit = memory_limit
        if not self._job or not self._api.SetInformationJobObject(
            ctypes.c_void_p(self._job),
            _EXTENDED_LIMITS,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        ):
            raise OSError(_windows.get_last_error(), "no job object")

    def add(self, pid: int) -> None:
        process = self._api.OpenProcess(_SET_QUOTA_AND_TERMINATE, False, pid)
        if not process:
            return
        try:
            self._api.AssignProcessToJobObject(ctypes.c_void_p(self._job), ctypes.c_void_p(process))
        finally:
            self._api.CloseHandle(ctypes.c_void_p(process))

    def was_full(self) -> bool:
        """Did a process come close to the limit?"""
        limits = _ExtendedLimits()
        known = self._job and self._api.QueryInformationJobObject(
            ctypes.c_void_p(self._job),
            _EXTENDED_LIMITS,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
            None,
        )
        return bool(known) and limits.PeakProcessMemoryUsed > 0.9 * self._limit

    def close(self) -> None:
        """Ends every process in the job."""
        if self._job:
            self._api.TerminateJobObject(ctypes.c_void_p(self._job), 1)
            self._api.CloseHandle(ctypes.c_void_p(self._job))
            self._job = None


def make_job(memory_limit: int) -> WindowsJob | None:
    if sys.platform != "win32":
        return None
    try:
        return WindowsJob(memory_limit)
    except OSError:
        return None  # the memory is still watched


def limit_own_memory(limit: int) -> None:
    """Called by a worker on Linux. The libraries that are already loaded do not count."""
    if sys.platform != "linux":
        return
    import resource

    used = psutil.Process().memory_info().vms
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (used + limit, used + limit))


def lower_own_priority() -> None:
    """Long checks must not slow down the sliders."""
    with contextlib.suppress(psutil.Error, OSError, AttributeError):
        if sys.platform == "win32":
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        else:
            os.nice(5)


def memory_of(pid: int) -> int:
    """Memory that a process uses now, in bytes. 0 when it is gone."""
    try:
        return psutil.Process(pid).memory_info().rss
    except psutil.Error:
        return 0
