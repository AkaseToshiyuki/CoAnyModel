"""Temporary home for CLI tests that may start short-lived background helpers."""
import tempfile
import time


class CodexHome(tempfile.TemporaryDirectory):
    def cleanup(self):
        # Windows keeps files and the current directory locked until helpers exit.
        deadline=time.monotonic()+20
        while True:
            try:
                return super().cleanup()
            except OSError as exc:
                if getattr(exc,"winerror",None) not in (5,32,145) or time.monotonic()>=deadline:
                    raise
                time.sleep(.25)
