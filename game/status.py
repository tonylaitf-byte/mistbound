"""Shared status values and labels; duplicate effects keep independent maxima."""
from .data import DOT_DAMAGE, STATUS_NAMES


def dot_damage(status):
    """Read explicit server damage, with compatibility for older snapshots."""
    return max(0, int(status.get("damage", DOT_DAMAGE.get(status["name"], 0))))


def merge_statuses(statuses):
    """Return one live entry per name without mutating the source list."""
    merged = {}
    for status in statuses:
        if status["turns"] <= 0:
            continue
        name = status["name"]
        current = merged.setdefault(name, dict(name=name, power=0, turns=0))
        current["power"] = max(current["power"], status.get("power", 0))
        current["turns"] = max(current["turns"], status["turns"])
        if name in DOT_DAMAGE:
            current["damage"] = max(current.get("damage", 0), dot_damage(status))
    return list(merged.values())


def status_text(status):
    name = status["name"]
    label = STATUS_NAMES.get(name, name)
    if name in DOT_DAMAGE:
        detail = f"{dot_damage(status)} 傷害"
    elif name == "regen":
        detail = f"回復 {int(status['power'])} HP"
    elif name in ("attack", "defense", "weak", "vulnerable"):
        detail = f"{'-' if name == 'weak' else '+'}{status['power'] * 100:g}%"
    else:
        detail = "+40%" if name == "haste" else "-35%" if name == "slow" else ""
    return f"{label} {detail} ({status['turns']} 回合)".replace("  ", " ")


def display_statuses(statuses):
    """Keep DOT and vulnerability visible before less urgent status effects."""
    priority = {"poison": 0, "burn": 1, "vulnerable": 2}
    return sorted(merge_statuses(statuses), key=lambda s: priority.get(s["name"], 3))
