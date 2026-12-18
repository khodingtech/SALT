"""Concurrent CLI and isolated worker bootstrap."""
if __name__ == "__main__":
    if not __package__:
        # A worker launched by absolute path must use its parent's package,
        # even for an uninstalled checkout or an unrelated working directory.
        from pathlib import Path
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    from salt_runtime.core.concurrent import cli
    cli()
