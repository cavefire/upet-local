"""What the event codes of the box mean."""

IDENTIFIED = 3
VISIT_TYPES = (IDENTIFIED, 21)   # 21: the box didn't recognize the cat
CLEANED = (31, 33, 47)   # finished cleanings: automatic after a visit / on schedule / started by hand
JOBS_DONE = {31: "auto", 33: "schedule", 47: "manual", 49: "emptied", 51: "flattened"}

# The same as SQL conditions on the table "events"
IS_VISIT = f"type=0 AND event_type IN {VISIT_TYPES}"
IS_CLEANING = f"event_type IN {CLEANED}"


def kind(event: dict) -> str:
    if event["type"] == 0 and event["event_type"] in VISIT_TYPES:
        return "visit"
    return "cleaned" if event["event_type"] in CLEANED else "other"
