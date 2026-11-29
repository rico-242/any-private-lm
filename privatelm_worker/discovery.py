import ipaddress
import socket
import threading
import time

import psutil
from zeroconf import IPVersion, ServiceBrowser, ServiceInfo, ServiceListener, Zeroconf

TYPE = "_privatelm._tcp.local."


def lan(address=None):
    choices = {}
    stats = psutil.net_if_stats()
    for name, addresses in psutil.net_if_addrs().items():
        if name not in stats or not stats[name].isup:
            continue
        for a in addresses:
            if a.family == socket.AF_INET and a.netmask and not ipaddress.ip_address(a.address).is_loopback:
                choices[a.address] = ipaddress.ip_network((a.address, a.netmask), strict=False)
    if address is None:
        # UDP connect selects a route locally without sending a datagram.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            try:
                sock.connect(("192.0.2.1", 9))
                address = sock.getsockname()[0]
            except OSError:
                pass
        if address not in choices and len(choices) == 1:
            address = next(iter(choices))
    if address not in choices:
        raise ValueError(f"Select a local IPv4 using --bind. Candidates: {', '.join(choices)}")
    return address, choices[address]


def connection(address):
    return Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)


def service(worker):
    # Cap the DNS label at 63 bytes and retain a unique suffix on long hostnames.
    label = ("PrivateLM " + worker.name.replace(".", "-")).encode()[:53].decode(errors="ignore")
    return ServiceInfo(TYPE, f"{label}-{worker.id[:8]}.{TYPE}",
                       addresses=[socket.inet_aton(worker.host)], port=worker.port,
                       properties=worker.txt(), server=f"privatelm-{worker.id}.local.")


def scan(zc, seconds):
    """Return resolved ServiceInfo objects, preserving all original TXT keys."""
    names = set()
    lock = threading.Lock()
    class Listener(ServiceListener):
        def add_service(self, zc, type_, name):
            with lock:
                names.add(name)
        update_service = add_service

        def remove_service(self, zc, type_, name):
            with lock:
                names.discard(name)

    browser = ServiceBrowser(zc, TYPE, Listener())
    try:
        time.sleep(seconds)
        with lock:
            seen = sorted(names)
        return [info for name in seen if (info := zc.get_service_info(TYPE, name, timeout=3000))]
    finally:
        browser.cancel()
