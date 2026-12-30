"""Role matrix and strict JSON reader for local packets."""
import json

KIT_VERSION = "0.4.5"
ALL = {"executor", "planner", "coordinator", "reviewer"}
EXEC = {"executor"}
LEAD = {"coordinator"}
CARDS = {
    "handover": ALL - {"reviewer"}, "dispatch": LEAD,
    "kb-read": ALL, "kb-note": EXEC,
    "paper-writing-pipeline": LEAD, "academic-paper-draft": EXEC,
}
READ_ONLY = {"kb-read", "order-check"}

def read_json(path):
    def no_duplicates(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate key")
        return dict(pairs)
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=no_duplicates)

