"""Android allocation math. Inputs are MiB and GB/s, output is assigned MiB."""
from math import isfinite


def plan(model_mib, master_ram, master_bw, workers, share_if_fits=True):
    """workers contains (free MiB, GB/s) pairs. None denotes an absent TXT value."""
    capacities = [master_ram * .70]
    speeds = [master_bw]
    for ram, bw in workers:
        capacities.append((2000 if ram is None else ram) * .75)
        speeds.append(4.0 if bw is None else bw)
    need = model_mib * 1.1
    if not all(isfinite(x) and x >= 0 for x in [need, *capacities]) or not all(isfinite(s) and s > 0 for s in speeds):
        raise ValueError("Invalid model or device metrics")
    if need > sum(capacities):
        raise ValueError("Model exceeds cluster capacity")
    result = [0.] * len(speeds)
    if need > capacities[0]:
        for i in sorted(range(len(speeds)), key=speeds.__getitem__, reverse=True):
            result[i] = min(need, capacities[i])
            need -= result[i]
    elif not share_if_fits:
        result[0] = need
    else:
        remaining = list(range(len(speeds)))
        while remaining and need > .5:
            total = sum(speeds[i] for i in remaining)
            capped = [i for i in remaining if need * speeds[i] / total >= capacities[i]]
            if not capped:
                for i in remaining:
                    result[i] = need * speeds[i] / total
                break
            for i in capped:
                result[i] = capacities[i]
                need -= result[i]
                remaining.remove(i)
    return result
