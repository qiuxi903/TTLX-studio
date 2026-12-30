"""TTLX Studio agent: AI solving + UI automation for the TTLX practice client."""

from pathlib import Path as _Path
import sys as _sys

# Ship the two pure-Python libraries we still use (comtypes for Windows UI
# Automation, PyMySQL for the practice database) with the agent.  Putting the
# bundled folder first makes the app independent of whichever Python
# environment happens to launch it and of packages installed on the old PC.
_VENDOR_DIR = _Path(__file__).resolve().parent / "_vendor"
if _VENDOR_DIR.is_dir():
    _vendor_text = str(_VENDOR_DIR)
    if _vendor_text not in _sys.path:
        _sys.path.insert(0, _vendor_text)

__version__ = "1.6.0"
