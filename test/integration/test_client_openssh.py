"""the real local OpenSSH client parses every generated mapping."""

import subprocess
import unittest
from pathlib import Path

from support import load_runner, require
from unit.test_client_mappings import MIXED

st = load_runner()


class LocalOpenSshParsesArguments(unittest.TestCase):
    def setUp(self):
        self.argv = st.build_ssh_argv(st.select_tunnel(st.parse_config(MIXED), "home"), Path("/etc/enigtunnel"))

    def test_local_openssh_parses_every_mapping(self):
        require("ssh")
        argv = list(self.argv)
        argv.insert(1, "-G")
        result = subprocess.run(argv, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        # ssh -G prints every forward address bracketed.
        self.assertIn("remoteforward [127.0.0.1]:7322 [127.0.0.1]:22", lines)
        self.assertIn("localforward [127.0.0.1]:8080 [127.0.0.1]:80", lines)
        self.assertIn("remoteforward [127.0.0.1]:1080 [socks]:0", lines)
        self.assertIn("dynamicforward [127.0.0.1]:1081", lines)
        self.assertIn("remoteforward [*]:7323 [localhost]:23", lines)
        self.assertIn("localforward [::1]:8081 [2001:db8::1]:443", lines)
        self.assertIn("dynamicforward [*]:1082", lines)


if __name__ == "__main__":
    unittest.main()
