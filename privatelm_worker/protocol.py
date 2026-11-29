from dataclasses import dataclass
from pathlib import Path
import sqlite3
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import uuid4


def assign_ports(first, count):
    if count < 1 or first < 1 or first + count - 1 > 65535:
        raise ValueError("Selected ports must be between 1 and 65535")
    return range(first, first + count)


def worker_id(directory: Path, device: str):
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "workers.sqlite")
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS workers (device TEXT PRIMARY KEY, id TEXT UNIQUE)")
            db.execute("INSERT OR IGNORE INTO workers VALUES (?, ?)", (device, str(uuid4())))
            return db.execute("SELECT id FROM workers WHERE device=?", (device,)).fetchone()[0]
    finally:
        db.close()


@dataclass(frozen=True)
class Worker:
    host: str
    port: int
    name: str
    ram: int
    bw: float
    id: str

    def txt(self):
        return dict(ram=str(self.ram), bw=format(self.bw, ".1f"), model=self.name, v="rpc7", id=self.id)

    def uri(self):
        params = dict(host=self.host, port=self.port, name=self.name, ram=self.ram,
                      bw=self.txt()["bw"], id=self.id)
        return "privatelm://worker?" + urlencode(params)


def parse_qr(uri):
    parts = urlsplit(uri.strip())
    fields = dict(parse_qsl(parts.query, keep_blank_values=True))
    def number(key, convert):
        try:
            return convert(fields[key])
        except (KeyError, ValueError):
            return None
    port = number("port", int)
    if parts.scheme != "privatelm" or "host" not in fields or port is None:
        raise ValueError("Invalid PrivateLM worker URI")
    return dict(host=fields["host"], port=port, name=fields.get("name", fields["host"]),
                model=fields.get("name"), ram=number("ram", int), bw=number("bw", float), id=fields.get("id"))
