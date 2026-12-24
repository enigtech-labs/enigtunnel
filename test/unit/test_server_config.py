"""The sshd drop-in: what it says, and what sshd makes of it."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from support import DROPIN, TEMPLATE, require

ACCOUNT = "enigtunnel-server"
RESTRICTIONS = {
    "AuthorizedKeysFile": "/etc/enigtunnel-server/authorized_keys",
    "AuthorizedKeysCommand": "none",
    "AuthorizedPrincipalsFile": "none",
    "AuthorizedPrincipalsCommand": "none",
    "TrustedUserCAKeys": "none",
    "AuthenticationMethods": "publickey",
    "PubkeyAuthentication": "yes",
    "PasswordAuthentication": "no",
    "KbdInteractiveAuthentication": "no",
    "HostbasedAuthentication": "no",
    "ForceCommand": "/usr/sbin/nologin",
    "PermitTTY": "no",
    "MaxSessions": "0",
    "PermitUserRC": "no",
    "AllowTcpForwarding": "yes",
    "AllowStreamLocalForwarding": "no",
    "AllowAgentForwarding": "no",
    "X11Forwarding": "no",
    "PermitTunnel": "no",
    "GatewayPorts": "clientspecified",
    "ClientAliveInterval": "30",
    "ClientAliveCountMax": "3",
}


def directives(path):
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


class DropIn(unittest.TestCase):
    def test_holds_one_match_block_for_the_account(self):
        lines = directives(DROPIN)
        self.assertEqual(lines[0], f"Match User {ACCOUNT}")
        self.assertEqual(sum(line.lower().startswith("match") for line in lines), 1)

    def test_holds_exactly_the_expected_restrictions(self):
        self.assertEqual(dict(line.split(None, 1) for line in directives(DROPIN)[1:]), RESTRICTIONS)

    def test_template_holds_no_keys(self):
        self.assertEqual(directives(TEMPLATE), [])


class EffectiveConfig(unittest.TestCase):
    """Asks sshd itself, on a host that also trusts a certificate authority."""

    @classmethod
    def setUpClass(cls):
        cls.sshd = require("sshd")
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.hostkey, cls.authority = Path(temp.name) / "hostkey", Path(temp.name) / "authority"
        for key in (cls.hostkey, cls.authority):
            subprocess.run([require("ssh-keygen"), "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        cls.config = Path(temp.name) / "sshd_config"
        # Port comes after Include on purpose: the Match block must end with the file.
        cls.config.write_text(f"Include {DROPIN}\nPort 2222\nPidFile none\n"
                              f"TrustedUserCAKeys {cls.authority}.pub\n", encoding="utf-8")

    def effective(self, user):
        result = subprocess.run(
            [self.sshd, "-T", "-f", str(self.config), "-h", str(self.hostkey),
             "-C", f"user={user},host=client,addr=127.0.0.1"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(line.split(" ", 1) for line in result.stdout.splitlines() if " " in line)

    def test_every_restriction_applies_to_the_account(self):
        settings = self.effective(ACCOUNT)
        for name, value in RESTRICTIONS.items():
            with self.subTest(name=name):
                self.assertEqual(settings[name.lower()], value)

    def test_other_accounts_are_untouched(self):
        settings = self.effective("root")
        self.assertEqual(settings["forcecommand"], "none")
        self.assertNotEqual(settings["maxsessions"], "0")
        self.assertNotEqual(settings["authorizedkeysfile"], RESTRICTIONS["AuthorizedKeysFile"])
        self.assertEqual(settings["trustedusercakeys"], f"{self.authority}.pub")
        self.assertEqual(settings["port"], "2222")


if __name__ == "__main__":
    unittest.main()
