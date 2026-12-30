"""The default bar that InPods maintains. Each organization gets a copy to edit and publish.

Add new default controls here. Organizations pick up the ones they lack with "Add default controls".
Only what has been decided is filled in: the CIO sets the rest before publishing.
"""

DEFAULT_CONTROLS = [
    {
        "domain": "G", "short_name": "G1",
        "statement": "The agent or AI usage is in the register with an owner, purpose, platform and tier.",
        "lowest_tier": "low",
        "stage": "plan", "tested_by": "A1", "evidence": "Register entry with a named owner", "mapping": "Govern",
    },
    {
        "domain": "D", "short_name": "D1",
        "statement": "AI answers only from approved, authoritative sources, each with an owner.",
    },
    {
        "domain": "D", "short_name": "D2",
        "statement": "Documents pass readiness rules before indexing (naming, dates, owner); failures are blocked.",
    },
    {
        "domain": "D", "short_name": "D3",
        "statement": "Superseded or deleted content is removed from the index within a set time.",
    },
]
