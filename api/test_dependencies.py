"""Vercel memasang paket dari pyproject.toml, lokal dari requirements.txt. Keduanya harus sama."""

import tomllib
import unittest
from pathlib import Path

API = Path(__file__).parent


class DependencyTest(unittest.TestCase):
    def test_vercel_installs_the_same_packages(self):
        deployed = tomllib.loads((API / "pyproject.toml").read_text())["project"]["dependencies"]
        lines = (line.split("#")[0].strip() for line in (API / "requirements.txt").read_text().splitlines())
        self.assertEqual(sorted(deployed), sorted(line for line in lines if line))


if __name__ == "__main__":
    unittest.main()
