"""Memory-based allocation for a desktop CPU master and remote devices."""
from math import ceil, floor, isfinite
import struct


def block_count(path):
    """Read GGUF v2/v3 metadata without loading tensors or tokenizer arrays."""
    size = path.stat().st_size
    with path.open("rb") as stream:
        def read(count):
            data = stream.read(count)
            if len(data) != count:
                raise ValueError("Truncated GGUF metadata")
            return data

        def integer(fmt):
            return struct.unpack("<" + fmt, read(struct.calcsize(fmt)))[0]

        def string():
            count = integer("Q")
            if count > size - stream.tell():
                raise ValueError("Invalid GGUF string length")
            return read(count).decode("utf-8")

        widths = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

        def skip(kind, count=1):
            if kind in widths:
                target = stream.tell() + widths[kind] * count
                if target > size:
                    raise ValueError("Truncated GGUF value")
                stream.seek(target)
            elif kind == 8:
                for _ in range(count):
                    length = integer("Q")
                    target = stream.tell() + length
                    if target > size:
                        raise ValueError("Truncated GGUF string")
                    stream.seek(target)
            else:
                raise ValueError(f"Unsupported GGUF metadata type {kind}")

        if read(4) != b"GGUF" or integer("I") not in (2, 3):
            raise ValueError("Expected a little-endian GGUF v2 or v3 model")
        integer("Q")  # tensor count
        entries = integer("Q")
        architecture = None
        counts = {}
        for _ in range(entries):
            key, kind = string(), integer("I")
            if key == "general.architecture" and kind == 8:
                architecture = string()
            elif key.endswith(".block_count") and kind == 4:
                counts[key] = integer("I")
            elif kind == 9:
                element, count = integer("I"), integer("Q")
                skip(element, count)
            else:
                skip(kind)
        count = counts.get(f"{architecture}.block_count")
        if not count:
            raise ValueError("GGUF has no valid transformer block count")
        return count


def allocate(model_mib, blocks, master_free, remote_free, layers=None, worker_share=None):
    """Return total remote blocks and per-device split weights.

    Budgets reserve 30% on the master and 25% remotely. Size estimates include
    10% overhead. Whole-block rounding can change the actual distribution.
    """
    if not remote_free or not all(isfinite(x) and x > 0 for x in [model_mib, blocks, master_free, *remote_free]):
        raise ValueError("All devices must report positive free memory")
    budgets = [free * .75 for free in remote_free]
    if worker_share is not None and (not isfinite(worker_share) or not 0 < worker_share <= 100):
        raise ValueError("Worker share must be greater than 0 and at most 100 percent")
    master_budget = master_free * .7
    need = model_mib * 1.1
    if layers is not None:
        return min(layers, blocks + 1), budgets
    if need > master_budget + sum(budgets):
        raise ValueError("Estimated model memory exceeds the available cluster budget. Free RAM or choose a smaller GGUF.")
    per_block = need / blocks
    minimum = max(1, ceil((need - master_budget) / per_block))
    maximum = min(blocks, floor(sum(budgets) / per_block))
    if minimum > maximum:
        raise ValueError("Insufficient memory for a whole-layer allocation within the reserved budgets.")
    share = sum(budgets) / (master_budget + sum(budgets)) if worker_share is None else worker_share / 100
    requested = max(1, floor(blocks * share + .5))
    if worker_share is not None and not minimum <= requested <= maximum:
        raise ValueError(f"Requested worker share exceeds a device budget. Try {minimum}–{maximum} remote layers or free RAM.")
    return min(maximum, max(minimum, requested)), budgets
