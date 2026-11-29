import ctypes
from contextlib import contextmanager
import os
import socket
import subprocess
import sys
import threading
import time


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def awake(enabled):
    if not enabled:
        yield
    elif sys.platform == "win32":
        set_state = ctypes.windll.kernel32.SetThreadExecutionState
        if not set_state(0x80000001):
            raise OSError("Windows rejected the keep-awake request")
        try:
            yield
        finally:
            set_state(0x80000000)
    else:
        args = (["caffeinate", "-i", "-w", str(os.getpid())] if sys.platform == "darwin" else
                ["systemd-inhibit", "--what=sleep", "--mode=block", "--why=PrivateLM worker",
                 sys.executable, "-c", "import sys; sys.stdin.buffer.read()"])
        process = subprocess.Popen(args, stdin=subprocess.PIPE)
        try:
            time.sleep(.2)
            if process.poll() is not None:
                raise OSError("Could not acquire keep-awake assertion")
            yield
        finally:
            process.stdin.close()
            stop(process)


def start(binary, device, worker, cache):
    cache.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([binary, "-H", worker.host, "-p", str(worker.port), "-d", device, "-c"],
                            env={**os.environ, "LLAMA_CACHE": str(cache)}, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    version = threading.Event()
    accepted = threading.Event()

    def log():
        with proc.stdout as stream:
            for line in stream:
                if line.strip() == "Starting RPC server v7.0.0":
                    version.set()
                if line.strip() == "Accepted client connection":
                    accepted.set()
                print(f"[{device}] {line.rstrip()}", flush=True)

    try:
        threading.Thread(target=log, daemon=True).start()
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                with socket.create_connection((worker.host, worker.port), timeout=.2):
                    pass
            except OSError:
                time.sleep(.1)
                continue
            if accepted.wait(1):
                if not version.is_set():
                    raise ValueError("RPC server did not report version 7.0.0")
                return proc
        raise RuntimeError(f"{device} failed to listen on {worker.host}:{worker.port}")
    except BaseException:
        stop(proc)
        raise


def firewall(address, subnet, ports):
    lo, hi = ports[0], ports[-1]
    if sys.platform == "win32":
        return [f'New-NetFirewallRule -DisplayName "PrivateLM {proto}" -Direction Inbound -Action Allow '
                f'-Protocol {proto} -LocalPort {port} -RemoteAddress {subnet} -Profile Private'
                for proto, port in [("TCP", f"{lo}-{hi}" if lo != hi else str(lo)), ("UDP", "5353")]]
    if sys.platform == "darwin":
        # Print an anchor-load command. Existing PF configuration must reference this anchor.
        rules = [f"pass in inet proto tcp from {subnet} to {address} port {lo}:{hi}",
                 f"pass in inet proto udp from {subnet} to {{ {address}, 224.0.0.251 }} port 5353"]
        return ["PF (requires an active filter anchor named privatelm; see README):",
                "printf '%s\\n' " + " ".join(f"'{rule}'" for rule in rules) + " | sudo pfctl -a privatelm -f -"]
    ports_arg = str(lo) if lo == hi else f"{lo}:{hi}"
    return [f"sudo ufw allow from {subnet} to {address} port {ports_arg} proto tcp",
            f"sudo ufw allow from {subnet} to any port 5353 proto udp"]
