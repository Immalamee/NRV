"""При закрытии дескриптора Job Object Windows завершает и дочерние процессы расчёта"""

import os
from contextlib import contextmanager

_job_handle = None
_kernel = None


def _windows_job():
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]

    class Basic(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_int64),
            ("job_time", ctypes.c_int64),
            ("flags", wintypes.DWORD),
            ("min_ws", ctypes.c_size_t),
            ("max_ws", ctypes.c_size_t),
            ("active", wintypes.DWORD),
            ("affinity", ctypes.c_size_t),
            ("priority", wintypes.DWORD),
            ("scheduling", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("basic", Basic),
            ("io", ctypes.c_uint64 * 6),
            ("process_memory", ctypes.c_size_t),
            ("job_memory", ctypes.c_size_t),
            ("peak_process", ctypes.c_size_t),
            ("peak_job", ctypes.c_size_t),
        ]

    handle = kernel.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = Extended()
    limits.basic.flags = 0x2000  # Флаг JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        kernel.CloseHandle(handle)
        raise ctypes.WinError(error)
    return kernel, handle


def _assign_process(kernel, handle, process) -> None:
    if process.poll() is None and not kernel.AssignProcessToJobObject(handle, int(process._handle)):
        import ctypes

        error = ctypes.get_last_error()
        if process.poll() is None:
            process.terminate()
            raise ctypes.WinError(error)


def own_process(process) -> None:
    if os.name == "nt":
        global _job_handle, _kernel
        kernel, handle = _windows_job() if _job_handle is None else (_kernel, _job_handle)
        _job_handle = handle
        _kernel = kernel
        _assign_process(kernel, handle, process)


@contextmanager
def owned_calculation(process):
    if os.name != "nt":
        yield
        return
    kernel, handle = _windows_job()
    try:
        _assign_process(kernel, handle, process)
        yield
    except BaseException:
        kernel.TerminateJobObject(handle, 1)
        raise
    finally:
        kernel.CloseHandle(handle)


def close_owned_processes() -> None:
    global _job_handle, _kernel
    if _job_handle is not None:
        _kernel.CloseHandle(_job_handle)
        _job_handle = _kernel = None
