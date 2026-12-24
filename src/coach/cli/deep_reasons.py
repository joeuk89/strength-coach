"""The declared shape of the reasons a check-in is deep, which `status` and the card share."""

from coach.cli.declaration import Json
from coach.core.check_in import DEEP_REASON_KINDS

DEEP_REASONS_SCHEMA: Json = {
    "type": "array",
    "description": "why the tier is deep; empty on light",
    "items": {
        "type": "object",
        "properties": {
            "reason": {"enum": list(DEEP_REASON_KINDS)},
            "about": {"description": "the next step or lift behind it", "type": "string"},
            "on": {
                "description": "the day the condition was met, or the lift first stalled at a "
                "level it has not beaten since",
                "type": "string",
                "format": "date",
            },
        },
        "required": ["reason"],
    },
}
