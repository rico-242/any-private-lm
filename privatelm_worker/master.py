"""Load a desktop GGUF and offload transformer layers to an Android worker."""
from contextlib import closing
from ipaddress import IPv4Address
from pathlib import Path
import socket
import subprocess
import sys

from .discovery import connection, lan, scan
from .runtime import stop


def endpoint(text):
    host, sep, raw_port = text.strip().partition(":")
    host = str(IPv4Address(host))
    port = int(raw_port) if sep else 50052
    if not 1 <= port <= 65535:
        raise ValueError("Worker port must be between 1 and 65535")
    return host, port


def choose_worker(bind):
    print("On the phone, open PrivateLM > Settings > Phone cluster > Worker.")
    print("Looking for workers on the local network...", flush=True)
    choices = []
    try:
        address, _ = lan(bind)
        with closing(connection(address)) as zc:
            for info in scan(zc, 4):
                addresses = info.parsed_addresses()
                if addresses and info.properties.get(b"v") in (None, b"rpc7"):
                    addr = f"{addresses[0]}:{info.port}"
                    choices.append(addr)
                    print(f"{len(choices)}. {info.name.split('._privatelm')[0]} ({addr})")
    except (OSError, ValueError) as exc:
        print(f"Discovery unavailable: {exc}")
    choice = input("Choose a worker number or enter the phone's IPv4[:port]: ").strip()
    if choice.isdecimal() and 1 <= int(choice) <= len(choices):
        choice = choices[int(choice) - 1]
    return endpoint(choice)


def serve(args):
    model = Path(args.model or input("Path to the GGUF file on this computer: ").strip().strip('"')).expanduser().resolve()
    with model.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError(f"Expected a GGUF model at {model}")
    if args.layers < 1 or not 1 <= args.port <= 65535:
        raise ValueError("Specify a positive phone layer count and a valid local HTTP port")
    host, port = endpoint(args.worker) if args.worker else choose_worker(args.bind)
    try:
        with socket.create_connection((host, port), timeout=3):
            pass
    except OSError as exc:
        raise ValueError(f"Cannot reach {host}:{port}. Check the phone's Worker mode and LAN address.") from exc
    print(f"Desktop master: {model}\nPhone worker: {host}:{port} ({args.layers} layer(s) requested)"
          f"\nLocal chat and API: http://127.0.0.1:{args.port} (available after loading)"
          "\nPress Ctrl+C to stop.", flush=True)
    cmd = [args.llama_server, "--model", str(model), "--rpc", f"{host}:{port}", "--device", "RPC0",
           "--gpu-layers", str(args.layers), "--fit", "off", "--ctx-size", "2048",
           "--host", "127.0.0.1", "--port", str(args.port)]
    proc = subprocess.Popen(cmd)
    try:
        status = proc.wait()
        if status:
            raise RuntimeError(f"Desktop inference server exited with status {status}. See the server output above.")
    finally:
        stop(proc)
