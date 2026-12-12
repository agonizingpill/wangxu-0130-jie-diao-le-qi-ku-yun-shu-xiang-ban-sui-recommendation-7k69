"""One-case-per-instrument knapsack helpers shared by packing suggestions."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Load:
    case: str
    instrument: str
    mass: int
    weight: float
    versions: tuple
    recommendation: str = None
    preference: str = None
    shell: str = None
    capacity: int = None


def fit(candidates, capacity):
    """Pick at most one case per instrument, maximising preference strength."""
    bundle = {0: (0.0, ())}
    for identity in sorted(candidates):
        group = candidates[identity]
        preserved = dict(bundle)
        for existing_mass, (prior_value, chosen) in bundle.items():
            for item in group:
                new_mass = existing_mass + item.mass
                if new_mass > capacity:
                    continue
                improved = (prior_value + item.weight, chosen + (item,))
                previous = preserved.get(new_mass)
                if previous is None or (
                    -improved[0], tuple(p.case for p in improved[1])
                ) < (-previous[0], tuple(p.case for p in previous[1])):
                    preserved[new_mass] = improved
        bundle = preserved
    _, (_, packed) = min(bundle.items(), key=lambda pair: (-pair[1][0], pair[0], tuple(p.case for p in pair[1][1])))
    return packed


def fit_all(candidates, capacity):
    """Pack as many distinct instruments as possible, then strongest preference.

    Returns ``(packed, unpacked)`` where ``unpacked`` lists instruments that had
    a candidate but could not be carried within ``capacity``.
    """
    identities = sorted(candidates)
    state = {0: (0, 0.0, ())}  # mass -> (count, strength, chosen)
    for identity in identities:
        group = candidates[identity]
        preserved = dict(state)
        for existing_mass, (count, strength, chosen) in state.items():
            for item in group:
                new_mass = existing_mass + item.mass
                if new_mass > capacity:
                    continue
                candidate = (count + 1, strength + item.weight, chosen + (item,))
                previous = preserved.get(new_mass)
                if previous is None or _state_key(candidate) < _state_key(previous):
                    preserved[new_mass] = candidate
        state = preserved
    _, best = min(
        state.items(),
        key=lambda pair: (-pair[1][0], -pair[1][1], pair[0], tuple(p.case for p in pair[1][2])),
    )
    packed = best[2]
    taken = {item.instrument for item in packed}
    unpacked = [identity for identity in identities if identity not in taken]
    return packed, unpacked


def _state_key(state):
    count, strength, chosen = state
    return (-count, -strength, tuple(p.case for p in chosen))
