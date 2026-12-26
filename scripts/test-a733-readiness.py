#!/usr/bin/env python3
"""Run all tests in tests/. They use no card, serial port or raw device.

One file: python3 tests/test_ota.py
"""

import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent.parent / "tests"

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover(str(TESTS))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
