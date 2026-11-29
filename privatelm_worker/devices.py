from dataclasses import dataclass
import ctypes
import re
import subprocess
import sys
import time

import psutil


@dataclass(frozen=True)
class Device:
    key: str
    description: str
    free: int


def devices(binary):
    marker = "__privatelm_list_devices__"
    p = subprocess.run([binary, "-d", marker], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=45, encoding="utf-8", errors="replace")
    rows = re.findall(r"^  ([^:\n]+): (.*?) \(\d+ MiB, (\d+) MiB free\)\s*$", p.stdout, re.M)
    if "unknown device: " + marker not in p.stdout or not rows:
        raise ValueError("Cannot enumerate devices with this b11157 server:\n" + p.stdout)
    return {key: Device(key, desc, int(free)) for key, desc, free in rows}


def ram_speed():
    size = 64 * 1024 * 1024
    src = bytearray(b"x") * size
    dest = bytearray(size)
    dest[:] = src
    start = time.perf_counter()
    for _ in range(5):
        dest[:] = src
    return size * 5 / (time.perf_counter() - start) / 1e9


def cuda_peak(description):
    """Estimate peak DDR bandwidth from a matching CUDA driver's clock and bus width."""
    try:
        lib = ctypes.WinDLL("nvcuda.dll") if sys.platform == "win32" else ctypes.CDLL("libcuda.so.1")
        count = ctypes.c_int()
        if lib.cuInit(0) or lib.cuDeviceGetCount(ctypes.byref(count)):
            return None
        for index in range(count.value):
            name = ctypes.create_string_buffer(256)
            if lib.cuDeviceGetName(name, len(name), index) or name.value.decode() != description:
                continue
            clock, width = ctypes.c_int(), ctypes.c_int()
            if not lib.cuDeviceGetAttribute(ctypes.byref(clock), 36, index) and not lib.cuDeviceGetAttribute(ctypes.byref(width), 37, index):
                return clock.value * width.value / 4e6
    except (OSError, AttributeError, UnicodeError):
        pass
    return None


def metrics(device, ram, bw):
    cpu = device.key == "CPU"
    if ram is None:
        ram = psutil.virtual_memory().available // 2**20 if cpu else device.free
    if bw is not None:
        source = "override"
    elif cpu or device.key.lower().startswith("metal"):
        bw = ram_speed()
        source = "host RAM copy benchmark" if cpu else "host RAM copy estimate for Metal"
    else:
        bw = cuda_peak(device.description)
        source = "CUDA peak estimate"
        if not bw:
            bw, source = 4.0, "Android fallback; set --bw for this GPU"
    if ram < 1 or not .05 <= bw < float("inf"):
        raise ValueError(f"Invalid metrics for {device.key}. Supply positive --ram and --bw values.")
    return ram, bw, source
