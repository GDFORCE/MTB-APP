"""Flow maps: a protocol drawn as lanes, steps and arrows, followed deterministically for each participant.

Design: docs/flow-map-design-2026-11-28.md. Keywords: docs/flow-map-keywords-v0-2026-11-28.md.
Separate from the kit app and from protocol_v3 on purpose; nothing in the app calls it yet.
"""

from .check import Problem, check_map, required_inputs
from .follow import follow
from .keywords import KEYWORDS

__all__ = ["KEYWORDS", "Problem", "check_map", "follow", "required_inputs"]
