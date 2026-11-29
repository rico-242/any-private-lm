"""Load a desktop GGUF and offload layers to phone and computer workers."""
from contextlib import closing
from ipaddress import IPv4Address
from pathlib import Path
import socket
import re
import subprocess
import sys
import psutil

from .discovery import connection, lan, scan
from .runtime import stop
from .allocation import allocate, block_count


def endpoint(text):
    host, sep, raw_port = text.strip().partition(":")
    host = str(IPv4Address(host))
    port = int(raw_port) if sep else 50052
    if not 1 <= port <= 65535:
        raise ValueError("Worker port must be between 1 and 65535")
    return host, port


def choose_worker(bind):
    print("Start Worker mode on each phone or run Any Private LM as a worker on each computer.")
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
    selected = []
    for choice in input("Enter worker numbers or IPv4[:port] addresses, separated by commas: ").split(","):
        choice = choice.strip()
        if choice.isdecimal() and 1 <= int(choice) <= len(choices):
            choice = choices[int(choice) - 1]
        host, port = endpoint(choice)
        selected.append(f"{host}:{port}")
    return selected


def worker_endpoints(values):
    result = []
    for value in values:
        for text in value.split(","):
            host, port = endpoint(text)
            normalized = f"{host}:{port}"
            if normalized not in result:
                result.append(normalized)
    if not 1 <= len(result) <= 16:
        raise ValueError("Choose between 1 and 16 distinct worker endpoints")
    return result


def remote_devices(binary, endpoints):
    result = subprocess.run([binary, "--rpc", ",".join(endpoints), "--list-devices"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", timeout=30)
    devices = [(name, host, int(free)) for name, host, free in
               re.findall(r"^\s+(RPC\d+): (\S+) \(\d+ MiB, (\d+) MiB free\)", result.stdout, re.M)]
    if result.returncode or any(ep not in [host for _, host, _ in devices] for ep in endpoints):
        raise ValueError("Could not enumerate RPC devices. Use a b11157 / RPC 7.0.0 worker.\n" + result.stdout)
    return devices


def choose_model(value):
    model = Path(value.strip().strip('"')).expanduser().resolve()
    if model.is_dir():
        models = sorted((p for p in model.iterdir() if p.is_file() and p.suffix.lower() == ".gguf"),
                        key=lambda p: p.name.lower())
        if not models:
            raise ValueError(f"No GGUF files found in {model}")
        if len(models) == 1:
            model = models[0]
            print(f"Selected model: {model}", flush=True)
        else:
            for index, path in enumerate(models, 1):
                print(f"{index}. {path.name}")
            choice = input("Choose a model number: ").strip()
            if not choice.isdecimal() or not 1 <= int(choice) <= len(models):
                raise ValueError("Choose a model number from the list")
            model = models[int(choice) - 1]
    if not model.is_file():
        raise ValueError(f"Model file does not exist: {model}")
    with model.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError(f"Expected a GGUF model at {model}")
    return model


def serve(args):
    model = choose_model(args.model or input("Path to the GGUF file or model folder on this computer: "))
    if (args.layers is not None and args.layers < 1) or not 1 <= args.port <= 65535:
        raise ValueError("Specify a positive remote layer count and a valid local HTTP port")
    endpoints = worker_endpoints(args.worker or choose_worker(args.bind))
    for ep in endpoints:
        try:
            with socket.create_connection(endpoint(ep), timeout=3):
                pass
        except OSError as exc:
            raise ValueError(f"Cannot reach {ep}. Start its worker service and check its LAN address.") from exc
    devices = remote_devices(args.llama_server, endpoints)
    blocks = block_count(model)
    master_free = psutil.virtual_memory().available / 2**20
    layers, weights = allocate(model.stat().st_size / 2**20, blocks, master_free,
                               [free for _, _, free in devices], args.layers, args.worker_share)
    print(f"Model has {blocks} transformer layers. Master free RAM: {master_free / 1024:.2f} GiB.")
    print(f"Plan: {max(0, blocks - layers)} layers on master, {min(layers, blocks)} on workers.")
    for (name, ep, free), weight in zip(devices, weights):
        fraction = weight / sum(weights)
        estimate = model.stat().st_size / 2**30 * min(layers, blocks) / blocks * fraction
        print(f"  {ep} / {name}: {free / 1024:.2f} GiB free, "
              f"{fraction:.0%} of remote weights (~{estimate:.2f} GiB model weights).")
    print("Allocation is estimated. Context, shared tensors and whole-layer rounding affect actual memory.", flush=True)
    print(f"Desktop master: {model}\nWorkers: {', '.join(endpoints)} ({layers} total remote layer(s) requested)"
          f"\nLocal chat and API: http://127.0.0.1:{args.port} (available after loading)"
          "\nPress Ctrl+C to stop.", flush=True)
    cmd = [args.llama_server, "--model", str(model), "--rpc", ",".join(endpoints),
           "--device", ",".join(name for name, _, _ in devices),
           "--tensor-split", ",".join(format(w, ".8g") for w in weights),
           "--gpu-layers", str(layers), "--fit", "off", "--ctx-size", "2048",
           "--host", "127.0.0.1", "--port", str(args.port)]
    proc = subprocess.Popen(cmd)
    try:
        status = proc.wait()
        if status:
            raise RuntimeError(f"Desktop inference server exited with status {status}. See the server output above.")
    finally:
        stop(proc)
