"""Run the local checkout with the selected portable workspace."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root), str(root / "vendor-stable")]
import manager

if __name__ == "__main__":
    sys.exit(manager.main(sys.argv[1]))
