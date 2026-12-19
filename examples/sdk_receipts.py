"""Print pending Flow receipts from a dedicated local Store."""
from pathlib import Path

from salt_runtime.sdk import Client


def main():
    client = Client("receipts.db")
    store = client.open_store()
    report = client.flow(Path(__file__).with_name("hello.flow.json"), parallel=2)
    print(report["outputs"])
    while page := store.events(pending=True):
        for event in page:
            print(event["event_id"], event["execution_id"], event["item_index"], flush=True)
        store.acknowledge_many([event["event_id"] for event in page])


if __name__ == "__main__":
    main()
