"""Opt-in SQLite store with durable result events and verified snapshots."""
from .database import Store, StoreError

__all__ = ["Store", "StoreError"]
