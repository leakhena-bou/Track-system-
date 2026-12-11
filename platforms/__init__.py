"""Platform registry. To add Instagram/YouTube later: create platforms/<name>.py
with ACTOR, validate(), build_input(), parse() and add it here."""
from . import facebook, tiktok

PLATFORMS = {m.NAME: m for m in (facebook, tiktok)}


def get(name):
    try:
        return PLATFORMS[name]
    except KeyError:
        raise ValueError(f"Unknown platform: {name}") from None
