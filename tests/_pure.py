"""Load the pure-Python modules without Home Assistant installed."""
import importlib
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "plant_brain"
if "pb" not in sys.modules:
    pkg = types.ModuleType("pb")
    pkg.__path__ = [str(ROOT)]
    sys.modules["pb"] = pkg
model = importlib.import_module("pb.model")
consensus = importlib.import_module("pb.consensus")
knowledge = importlib.import_module("pb.knowledge")
taxonomy = importlib.import_module("pb.taxonomy")
lifecycle = importlib.import_module("pb.lifecycle")
solar = importlib.import_module("pb.solar")
microclimate = importlib.import_module("pb.microclimate")
classify = importlib.import_module("pb.classify")
