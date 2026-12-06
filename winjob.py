"""Windows worker-owned job. Closing the last handle reaps the agent tree."""
import ctypes as c
from ctypes import wintypes as w


class Basic(c.Structure):
    _fields_ = [("process_time",c.c_int64),("job_time",c.c_int64),("flags",w.DWORD),
                ("min_ws",c.c_size_t),("max_ws",c.c_size_t),("active",w.DWORD),
                ("affinity",c.c_size_t),("priority",w.DWORD),("scheduling",w.DWORD)]


class Extended(c.Structure):
    _fields_ = [("basic",Basic),("io",c.c_uint64*6),("memory",c.c_size_t*4)]


def attach(proc):
    kernel = c.WinDLL("kernel32",use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [c.c_void_p,w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE,c.c_int,c.c_void_p,w.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE,w.HANDLE]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    job = kernel.CreateJobObjectW(None,None)
    if not job:
        raise c.WinError(c.get_last_error())
    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (kernel.SetInformationJobObject(job,9,c.byref(limits),c.sizeof(limits))
            and kernel.AssignProcessToJobObject(job,int(proc._handle))):
        err = c.get_last_error()
        kernel.CloseHandle(job)
        raise c.WinError(err)
    return lambda: kernel.CloseHandle(job)
