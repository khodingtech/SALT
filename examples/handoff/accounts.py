"""Python-only accounts client. The interruption exits just this demo process."""
import json
import os
import sys
from common import Connect, post


def receive(project, interrupt=False):
    client = Connect.load(project)
    pending = client.call("accounts", "events.pending", topic="relay/shop/orders")
    if len(pending) != 1:
        raise RuntimeError("Expected one pending sales delivery.")
    event = pending[0]
    data = event["payload"]
    result = post(client, "accounts", "receipts", data["delivery"], data["records"])
    if interrupt:
        os._exit(75)
    if not client.call("accounts", "events.ack", event_id=event["event_id"]):
        raise RuntimeError("Another consumer acknowledged this delivery.")
    return result


if __name__ == "__main__":
    print(json.dumps(receive(sys.argv[1], "--interrupt" in sys.argv[2:])))
