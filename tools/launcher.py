"""Entry script for the PyInstaller build (remap.spec): runs the app like `python -m remap`."""
import sys

from remap.ui.main_window import main

if __name__ == "__main__":
    sys.exit(main())
