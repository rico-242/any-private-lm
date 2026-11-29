import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
import shutil
import subprocess
import socket
import sys
import time

from filelock import FileLock, Timeout
from platformdirs import user_cache_path, user_config_path
import qrcode

from .devices import devices, metrics
from .discovery import connection, lan, scan, service
from .protocol import Worker, assign_ports, worker_id
from .runtime import awake, firewall, start, stop


def overrides(items, selected, convert):
    result = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or key not in selected or key in result:
            raise ValueError(f"Expected one DEVICE=value per selected device, got {item!r}")
        result[key] = convert(value)
    return result


def pairing(worker):
    print(f"\n{worker.name}  {worker.host}:{worker.port}\n{worker.uri()}")
    qr = qrcode.QRCode(border=4)
    qr.add_data(worker.uri())
    if sys.stdout.isatty():
        qr.print_ascii(tty=True)
    else:
        for row in qr.get_matrix():
            print("".join("##" if dark else "  " for dark in row))
    print(flush=True)


def run(args):
    if args.command == "master":
        from .master import serve
        return serve(args)
    if args.command == "scan":
        address, _ = lan(args.bind)
        with closing(connection(address)) as zc:
            found = scan(zc, args.seconds)
            for info in found:
                txt = {k.decode(errors="replace"): (v or b"").decode(errors="replace") for k, v in info.properties.items()}
                print(info.name, ", ".join(f"{ip}:{info.port}" for ip in info.parsed_addresses()), json.dumps(txt))
            if not found:
                print("No workers discovered.")
        return
    binary = shutil.which(args.rpc_server)
    if not binary:
        raise ValueError("Set --rpc-server to the b11157 ggml-rpc-server executable")
    available = devices(binary)
    for d in available.values():
        print(f"{d.key}: {d.description} ({d.free} MiB free)")
    if args.command == "list":
        return
    selected = args.device or input("Devices to share (space-separated keys): ").split()
    if not selected or len(set(selected)) != len(selected) or set(selected) - available.keys():
        raise ValueError("Choose distinct keys from the device list")
    ram = overrides(args.ram, selected, int)
    bw = overrides(args.bw, selected, float)
    address, network = lan(args.bind)
    ports = assign_ports(args.port, len(selected))
    print("WARNING: ggml RPC has no authentication. Run only on a trusted network.", flush=True)
    print("Firewall commands for this subnet (run manually if needed):", *firewall(address, network, ports), sep="\n")
    config = Path(args.config_dir)
    config.mkdir(parents=True, exist_ok=True)
    with ExitStack() as stack:
        stack.enter_context(awake(args.keep_awake))
        zc = stack.enter_context(closing(connection(address)))
        live = {}
        def launch(key, worker):
            proc = start(binary, key, worker, Path(args.cache_dir).resolve() / worker.id)
            info = service(worker)
            live[key] = (proc, info, worker)
            zc.register_service(info, allow_name_change=True)

        def cleanup():
            try:
                zc.unregister_all_services()
            finally:
                for proc, _, _ in live.values():
                    stop(proc)
        locks = stack.enter_context(ExitStack())
        stack.callback(cleanup)
        for key, port in zip(selected, ports):
            d = available[key]
            memory, speed, source = metrics(d, ram.get(key), bw.get(key))
            identity = worker_id(config, key + "|" + d.description)
            locks.enter_context(FileLock(config / (identity + ".lock"), timeout=0))
            name = f"{socket.gethostname().split('.')[0]} {key}"
            worker = Worker(address, port, name, memory, speed, identity)
            print(f"{key}: {memory} MiB, {speed:.1f} GB/s ({source})")
            launch(key, worker)
            pairing(worker)
        while True:
            time.sleep(1)
            for key, (proc, info, worker) in list(live.items()):
                if proc.poll() is not None:
                    if info is not None:
                        zc.unregister_service(info)
                        live[key] = (proc, None, worker)
                    print(f"{key} exited ({proc.returncode}), restarting", flush=True)
                    try:
                        launch(key, worker)
                    except (OSError, RuntimeError) as exc:
                        print(exc, file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(prog="privatelm_worker")
    subs = parser.add_subparsers(dest="command", required=True)
    master = subs.add_parser("master", help="Load a desktop GGUF with phone and computer workers")
    master.add_argument("--model", help="Path to the GGUF on this computer")
    master.add_argument("--worker", action="append", help="Worker IPv4[:port]; repeat or separate with commas")
    sharing = master.add_mutually_exclusive_group()
    sharing.add_argument("--layers", type=int, help="Manual total offloaded layers; default allocates by free memory")
    sharing.add_argument("--worker-share", type=float, help="Requested percent of transformer layers on workers, e.g. 80")
    master.add_argument("--bind", help="Local interface address for worker discovery")
    master.add_argument("--port", type=int, default=8080, help="Desktop loopback HTTP port")
    master.add_argument("--llama-server", default="llama-server")
    scanner = subs.add_parser("scan")
    scanner.add_argument("--seconds", type=float, default=4)
    scanner.add_argument("--bind")
    listing = subs.add_parser("list")
    runner = subs.add_parser("run")
    for sub in (listing, runner):
        sub.add_argument("--rpc-server", default="ggml-rpc-server")
    runner.add_argument("--device", action="append")
    runner.add_argument("--ram", action="append", default=[], metavar="DEVICE=MiB")
    runner.add_argument("--bw", action="append", default=[], metavar="DEVICE=GB/s")
    runner.add_argument("--port", type=int, default=50052)
    runner.add_argument("--bind")
    runner.add_argument("--keep-awake", action="store_true")
    runner.add_argument("--config-dir", default=user_config_path("PrivateLM-worker", appauthor=False))
    runner.add_argument("--cache-dir", default=user_cache_path("PrivateLM-worker", appauthor=False))
    try:
        run(parser.parse_args())
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RuntimeError, Timeout, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"Worker error: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
