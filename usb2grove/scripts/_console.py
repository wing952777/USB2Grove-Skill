"""Keep Chinese diagnostics readable through Windows pipes and agent tools."""
import sys


def configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError):
                # Embedded callers may provide a closed or fixed-encoding stream.
                pass
