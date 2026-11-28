"""Executable rules from a Protocol Condition Inventory (Issues 5-10).

Reads the inventory (``conditions/inventory.json``), a base schema v3 definition (frame and activities from
the v3 pipeline) and the step-1 page records, and produces dynamic inputs (v3 facts), executable rules,
event-only activities and a traceability file. The v3 schema and engine are used as they are; nothing
here changes them. See docs/protocol-v3-executable-rules-design-2026-11-27.md.
"""
