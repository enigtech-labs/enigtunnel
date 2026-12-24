"""systemd accepts the client's unit file."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import CLIENT, require


class UnitSyntax(unittest.TestCase):
    def test_systemd_accepts_the_unit(self):
        analyze = require("systemd-analyze")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(CLIENT / "usr", root / "usr")
            units = root / "usr/lib/systemd/system"
            for target in ("sysinit", "basic", "shutdown", "multi-user", "network-online"):
                (units / f"{target}.target").write_text("[Unit]\nDescription=Test target\n", encoding="utf-8")
            result = subprocess.run([analyze, f"--root={root}", "verify", "enigtunnel@alpha.service"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
