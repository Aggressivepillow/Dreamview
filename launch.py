"""Starts Dreamview. DREAMVIEW_SMOKE=1 opens the window, loads what the packaged program needs and closes it again."""
import os
import sys

from dreamview.startup import MINIMIZED
from dreamview.window import main

if __name__=='__main__':
    smoke=os.environ.get('DREAMVIEW_SMOKE')=='1'
    if smoke:
        import ssl  # noqa: F401

        import grpc  # noqa: F401

        from dreamview.game_telemetry import messages
        messages()
    sys.exit(main(smoke,MINIMIZED in sys.argv[1:]))
