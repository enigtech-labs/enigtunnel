"""credentials, host trust and package key absence."""

import os
import re
import unittest

from support import CLIENT, SERVER, CredentialDir, load_runner

st = load_runner()


class NoLiveKeyInPackage(unittest.TestCase):
    def test_no_private_key_material_in_package_tree(self):
        pattern = re.compile(rb"PRIVATE KEY|OPENSSH PRIVATE")
        for path in (*CLIENT.rglob("*"), *SERVER.rglob("*")):
            if path.is_file():
                with self.subTest(path=path):
                    self.assertIsNone(pattern.search(path.read_bytes()))
                    self.assertNotIn(path.name, ("identity", "id_rsa", "id_ed25519", "known_hosts"))


class CredentialChecks(unittest.TestCase):
    def setUp(self):
        self.creds = CredentialDir()
        self.addCleanup(self.creds.cleanup)

    def check(self, ids=None):
        st.check_files(self.creds.path, *(ids or self.creds.ids))

    def test_approved_layout_passes(self):
        self.check()

    def test_missing_files_fail_closed(self):
        for name in ("identity", "known_hosts", "config"):
            with self.subTest(name=name):
                creds = CredentialDir()
                self.addCleanup(creds.cleanup)
                (creds.path / name).unlink()
                with self.assertRaises(st.CredentialError):
                    st.check_files(creds.path, *creds.ids)

    def test_package_placeholders_fail_closed(self):
        self.creds.write("identity", "", 0o600)
        with self.assertRaisesRegex(st.CredentialError, "identity is empty"):
            self.check()
        self.creds.write("identity", "not a real key\n", 0o600)
        self.creds.write("known_hosts", (CLIENT / "usr/share/enigtunnel/host-keys.template").read_text(), 0o640)
        with self.assertRaisesRegex(st.CredentialError, "pins no host keys"):
            self.check()

    def test_runner_exits_2_on_placeholder_config(self):
        self.creds.write("config", (CLIENT / "usr/share/enigtunnel/config.template").read_text(), 0o640)
        calls = []
        status = st.run(["home"], self.creds.path, self.creds.ids, calls.append)
        self.assertEqual(status, st.EXIT_INVALID)
        self.assertEqual(calls, [])

    def test_permissive_private_key_is_rejected(self):
        for mode in (0o640, 0o604, 0o700, 0o660):
            with self.subTest(mode=oct(mode)):
                os.chmod(self.creds.path / "identity", mode)
                with self.assertRaises(st.CredentialError):
                    self.check()

    def test_permissive_config_known_hosts_and_directory_are_rejected(self):
        for name, mode in (("config", 0o644), ("known_hosts", 0o660), ("known_hosts", 0o646)):
            with self.subTest(name=name, mode=oct(mode)):
                creds = CredentialDir()
                self.addCleanup(creds.cleanup)
                os.chmod(creds.path / name, mode)
                with self.assertRaises(st.CredentialError):
                    st.check_files(creds.path, *creds.ids)
        os.chmod(self.creds.path, 0o755)
        with self.assertRaises(st.CredentialError):
            self.check()

    def test_symlinked_credentials_are_rejected(self):
        target = self.creds.path / "identity"
        real = self.creds.path.parent / "real-identity"
        target.rename(real)
        target.symlink_to(real)
        with self.assertRaises(st.CredentialError):
            self.check()

    def test_wrong_owner_or_group_is_rejected(self):
        root_uid, gid, service_uid = self.creds.ids
        for ids in ((root_uid + 1, gid, service_uid), (root_uid, gid + 1, service_uid),
                    (root_uid, gid, service_uid + 1)):
            with self.subTest(ids=ids):
                with self.assertRaises(st.CredentialError):
                    self.check(ids)


class StrictHostTrust(unittest.TestCase):
    def test_ssh_arguments_pin_provisioned_trust_and_key(self):
        creds = CredentialDir()
        self.addCleanup(creds.cleanup)
        tunnel = st.select_tunnel(st.parse_config((creds.path / "config").read_text()), "alpha")
        argv = st.build_ssh_argv(tunnel, creds.path)
        joined = " ".join(argv)
        self.assertEqual(argv[0], "/usr/bin/ssh")
        for option in ("BatchMode=yes", "IdentitiesOnly=yes", "PasswordAuthentication=no",
                       "ChallengeResponseAuthentication=no", "StrictHostKeyChecking=yes",
                       f"UserKnownHostsFile={creds.path}/known_hosts", "GlobalKnownHostsFile=/dev/null",
                       "ExitOnForwardFailure=yes", "ServerAliveInterval=30", "ServerAliveCountMax=3"):
            with self.subTest(option=option):
                self.assertIn(option, argv)
                self.assertEqual(argv[argv.index(option) - 1], "-o")
        self.assertIn(f"-i {creds.path}/identity", joined)
        self.assertIn("-F /dev/null", joined)
        self.assertNotIn("StrictHostKeyChecking=no", joined)
        self.assertNotIn("accept-new", joined)

    def test_runner_exits_2_without_exec_on_bad_credentials(self):
        creds = CredentialDir()
        self.addCleanup(creds.cleanup)
        (creds.path / "known_hosts").unlink()
        calls = []
        self.assertEqual(st.run(["alpha"], creds.path, creds.ids, calls.append), 2)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
