"""Shared helpers for the ch347 test suite."""
from __future__ import annotations

import unittest

from ch347 import testing


class FakeBackendTestCase(unittest.TestCase):
    """Installs a :class:`ch347.testing.FakeBackend` for the duration of a test."""

    def setUp(self) -> None:
        self.fake = testing.FakeBackend()
        testing.install(self.fake)

    def tearDown(self) -> None:
        testing.uninstall()