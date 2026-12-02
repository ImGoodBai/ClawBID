import pathlib
import sys
import unittest


ROOT_DIR = pathlib.Path(__file__).resolve().parents[1]


def _force_utf8_console() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    _force_utf8_console()
    suite = unittest.defaultTestLoader.discover(
        start_dir=str(ROOT_DIR / "tests" / "agent_api"),
        pattern="test_*.py",
        top_level_dir=str(ROOT_DIR),
    )
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
