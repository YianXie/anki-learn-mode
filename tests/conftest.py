import sys
import types
from pathlib import Path

# Import learn_mode.engine/textutil without running the add-on's Anki entry point.
root = Path(__file__).resolve().parent.parent
pkg = types.ModuleType("learn_mode")
pkg.__path__ = [str(root / "learn_mode")]
sys.modules.setdefault("learn_mode", pkg)
