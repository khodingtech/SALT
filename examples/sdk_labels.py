"""Normalize stock labels locally and reuse results across runs."""
from salt_runtime.sdk import Client


def main():
    client = Client("labels.db")
    report = client.transform("uppercase", ["Acornhoek", "Khoding Technologies", "SALT"])
    print(report["results"])
    print("New labels processed", report["newly_processed"])


if __name__ == "__main__":
    main()
