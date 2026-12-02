#!/usr/bin/env python
"""Back-compat wrapper - the installer lives in ims_ai.install (console script: ims-models)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ims_ai.install import *  # noqa: E402,F401,F403
from ims_ai.install import InstallRefused, check_allowed, install, main, tree_digest  # noqa: E402,F401

if __name__ == "__main__":
    sys.exit(main())
