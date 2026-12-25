"""Server package: metadata and maintainer scripts."""

import os
import re
import subprocess
import unittest

from support import depends, script


class ServerPackage(unittest.TestCase):
    def test_requires_an_openssh_that_reads_the_drop_in(self):
        self.assertEqual(depends("enigtunnel-server"),
                         {"${misc:Depends}", "openssh-server (>= 1:8.2p1)", "adduser"})

    def test_scripts_are_executable_posix_shell(self):
        for name in ("postinst", "postrm"):
            with self.subTest(script=name):
                path = script("enigtunnel-server", name)
                self.assertTrue(os.access(path, os.X_OK))
                subprocess.run(["sh", "-n", str(path)], check=True)

    def test_ssh_is_reloaded_after_a_check_and_never_restarted(self):
        for name in ("postinst", "postrm"):
            with self.subTest(script=name):
                text = script("enigtunnel-server", name).read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"systemctl[^\n]*\b(start|restart|stop|enable|disable)\b", text))
                self.assertLess(text.index("sshd -t"), text.rindex("systemctl reload ssh.service"))


if __name__ == "__main__":
    unittest.main()
