"""Pure, reviewed running allocation heuristics; not measured fitness or safety.

Research and transfer limits: docs/running_policy_research_2026_10.md.
The exact percentages are product choices, distinct from research findings.
"""

from dataclasses import dataclass
from math import floor


POLICY_VERSION = "running-allocation-v3"
POLICY_REFS = (
    POLICY_VERSION,
    "docs/running_policy_revision_proposal.md",
    "docs/running_policy_research_2026_10.md#r01--weekly-progression-the-10-rule-is-not-a-proven-protection",
    "docs/running_policy_research_2026_10.md#r02--check-each-session-as-well-as-the-week",
)


def round_half(value: float) -> float:
    return floor(value * 2 + 0.5 + 1e-9) / 2


def floor_half(value: float) -> float:
    return floor(value * 2 + 1e-9) / 2


def stage(offset: int) -> str:
    if offset <= 0:
        return "establish"
    return {0: "return", 3: "recovery"}.get(offset % 4, "build")


def week_distance(baseline: float | None, offset: int, *, hold: bool = False) -> float | None:
    """One confirmed cycle, then hold its peak until the baseline is reviewed.

    offset is relative to the cycle supported by the dated baseline. A rolling
    display cannot compound growth indefinitely from an old self-report.
    """
    if baseline is None or baseline == 0:
        return baseline
    baseline = round_half(baseline)
    peak = baseline
    # The opening week establishes the reported baseline. The first build is
    # deliberately modest; the second can progress more clearly once the
    # preceding week is assumed completed. These remain product heuristics.
    for increase in (0.06, 0.10)[:min(2, max(0, offset))]:
        peak = min(round_half(peak * (1 + increase)), floor_half(peak * 1.15))
    if hold:
        return baseline
    return round_half(peak * 0.9) if offset >= 0 and offset % 4 == 3 else peak


def roles(count: int, *, quality: bool = True) -> list[str]:
    if count <= 0:
        return []
    if count == 1:
        return ["easy"]
    if count == 2:
        return ["quality" if quality else "easy", "long"]
    return ["easy", "quality" if quality else "easy", "long", *(["easy"] * (count - 3))]


@dataclass(frozen=True)
class DistanceAllocation:
    distances: tuple[float, ...]
    notes: tuple[str, ...] = ()


def allocate_distance(
    session_roles: list[str], fixed: list[float | None], target: float,
    *, session_cap: float | None, quality_total: float, recovery: bool = False,
    reference_total: float | None = None,
) -> DistanceAllocation:
    """Allocate half-kilometre units without violating fixed values or caps.

    Shares are preferences. Fixed quantities win; an infeasible total is disclosed
    rather than recovered by oversized runs or a hidden change to a commitment.
    Callers select a time-based alternative if a generated distance cannot fit.
    """
    if len(session_roles) != len(fixed):
        raise ValueError("Every role must have a fixed-distance slot")
    count = len(session_roles)
    if not count:
        return DistanceAllocation(())
    reference = target if reference_total is None else reference_total
    cap = floor_half(session_cap) if session_cap is not None else max(target, 0.0)
    result = [amount if amount is not None else 0.0 for amount in fixed]
    remaining = max(0.0, floor_half(target - sum(result)))
    free = [i for i in range(count) if fixed[i] is None]
    quality_share = 0.45 if count == 2 else 0.30 if count == 3 else 0.225
    long_share = 0.55 if count == 2 else 0.40 if count == 3 else 0.325
    if recovery:
        quality_share = min(quality_share, 0.20)

    # Reserve a modest runnable amount for each generated slot before preferences.
    for i in free:
        amount = min(1.0, cap, remaining)
        result[i] = amount
        remaining = round(remaining - amount, 6)

    def add(i: int, desired: float) -> None:
        nonlocal remaining
        extra = min(max(0.0, floor_half(desired) - result[i]), remaining,
                    max(0.0, cap - result[i]))
        result[i] += extra
        remaining = round(remaining - extra, 6)

    # A one-run week uses the reviewed single-session cap. The role changes its
    # internal structure, not the amount the athlete has explicitly made room for.
    if count == 1 and free:
        add(free[0], min(target, cap))

    quality_indices = [i for i in free if session_roles[i] == "quality"]
    long_indices = [i for i in free if session_roles[i] == "long"]
    easy_indices = [i for i in free if session_roles[i] == "easy"]
    for i in quality_indices:
        add(i, min(max(3.0, round_half(reference * quality_share)), quality_total))
    for i in long_indices:
        add(i, round_half(reference * long_share))

    # Distribute remaining easy volume evenly. Long/easy ordering is an allocation
    # constraint; it never overrides the session cap or an explicit fixed run.
    while remaining >= 0.5:
        long_distances = [result[i] for i in range(count) if session_roles[i] == "long"]
        easy_cap = min(cap, max(long_distances)) if long_distances else cap
        eligible = [i for i in easy_indices if result[i] + 0.5 <= easy_cap + 1e-9]
        if eligible:
            add(min(eligible, key=lambda i: (result[i], i)),
                min(result[i] for i in eligible) + 0.5)
        else:
            eligible = [i for i in long_indices if result[i] + 0.5 <= cap + 1e-9]
            if not eligible:
                break
            i = min(eligible, key=lambda i: (result[i], i))
            add(i, result[i] + 0.5)
    notes = []
    if abs(sum(result) - target) > 0.05:
        notes.append(f"Requested {target:g} km; allocated {sum(result):g} km because fixed quantities, practical workouts or individual-session limits take priority over percentages.")
    if any(amount is not None and session_cap is not None and amount > session_cap
           for amount in fixed):
        notes.append("A fixed run exceeds the recent single-session review limit; its explicit distance is preserved for review.")
    if any(session_roles[i] == "easy" and result[i] > max(
            (result[j] for j in range(count) if session_roles[j] == "long"), default=result[i])
           for i in range(count)):
        notes.append("Fixed run quantities prevent the usual long/easy distance ordering.")
    return DistanceAllocation(tuple(float(x) for x in result), tuple(notes))
