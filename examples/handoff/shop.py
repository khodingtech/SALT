"""Sales application. Submit a single day's orders or verify a returned receipt."""
import json
import sys
from common import Connect, post


def verify(client, delivery, records):
    pending = client.call("shop", "events.pending", topic="relay/accounts/receipts")
    if len(pending) != 1:
        raise RuntimeError("Expected one receipt.")
    event = pending[0]
    expected = dict(delivery=delivery, records=records)
    if event["payload"] != expected:
        raise RuntimeError("Receipt mismatch. The receipt is still pending.")
    if not client.call("shop", "events.ack", event_id=event["event_id"]):
        raise RuntimeError("Another consumer acknowledged the receipt.")
    return expected


if __name__ == "__main__":
    config, mode = sys.argv[1:]
    router = Connect.load(config)
    data = json.load(sys.stdin)
    if mode == "send":
        reply = post(router, "shop", "orders", **data)
    elif mode == "verify":
        reply = verify(router, **data)
    else:
        raise ValueError("Choose send or verify.")
    print(json.dumps(reply))
