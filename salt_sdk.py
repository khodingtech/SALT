"""SALT SDK checkout entry point."""
from _salt_compat import legacy

legacy(__name__, "sdk.cli" if __name__ == "__main__" else "sdk")
