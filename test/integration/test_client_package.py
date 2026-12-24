"""Client package: metadata, unit file and maintainer scripts."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import CLIENT, CLIENT_SCRIPTS, EXAMPLE, RUNNER, UNIT, control_fields, load_runner


class ControlMetadata(unittest.TestCase):
    def test_architecture_independent_with_runtime_dependencies(self):
        fields = control_fields(CLIENT_SCRIPTS)
        self.assertEqual(fields["Package"], "enigtunnel")
        self.assertEqual(fields["Architecture"], "all")
        depends = {d.strip().split()[0] for d in fields["Depends"].split(",")}
        self.assertTrue({"python3", "python3-pyparsing", "openssh-client", "systemd", "adduser"} <= depends)

    def test_operator_configuration_is_not_a_packaged_conffile(self):
        self.assertFalse((CLIENT / "etc").exists())
        conffiles = CLIENT_SCRIPTS / "conffiles"
        if conffiles.exists():
            self.assertNotIn("/etc/enigtunnel", conffiles.read_text())
        self.assertTrue(EXAMPLE.is_file())
        load_runner().parse_config(EXAMPLE.read_text(encoding="utf-8"))


class InstanceUnit(unittest.TestCase):
    def test_one_sandboxed_instance_per_tunnel(self):
        self.assertTrue(os.access(RUNNER, os.X_OK))
        unit = UNIT.read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/lib/enigtunnel/enigtunnel.py %i", unit)
        for line in ("User=enigtunnel", "Group=enigtunnel", "NoNewPrivileges=yes",
                     "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes"):
            self.assertIn(line, unit.splitlines())
        self.assertNotIn("DynamicUser", unit)
        self.assertNotIn("EnvironmentFile", unit)

    def test_no_os_version_gate(self):
        pattern = re.compile(r"os-release|debian_version|lsb_release|VERSION_ID|VERSION_CODENAME")
        for path in CLIENT.rglob("*"):
            if path.is_file():
                with self.subTest(path=path.relative_to(CLIENT)):
                    self.assertIsNone(pattern.search(path.read_text(encoding="utf-8", errors="replace")))


class MaintainerScripts(unittest.TestCase):
    SCRIPTS = ("postinst", "prerm", "postrm")

    def read(self, name):
        return (CLIENT_SCRIPTS / name).read_text(encoding="utf-8")

    def test_scripts_are_executable_posix_shell(self):
        for name in self.SCRIPTS:
            with self.subTest(script=name):
                path = CLIENT_SCRIPTS / name
                self.assertTrue(os.access(path, os.X_OK))
                self.assertTrue(self.read(name).startswith("#!/bin/sh"))
                subprocess.run(["sh", "-n", str(path)], check=True)

    def test_install_and_upgrade_never_enable_start_or_restart(self):
        verbs = re.compile(r"systemctl[^\n]*\b(enable|start|restart|reload-or-restart|try-restart)\b")
        self.assertIsNone(verbs.search(self.read("postinst")))
        self.assertIn("daemon-reload", self.read("postinst"))

    def test_postinst_never_changes_existing_operator_files(self):
        text = self.read("postinst")
        self.assertNotRegex(text, r"\bchmod\b|\bchown\b|\brm\b")
        self.assertIn("adduser", text)

    def run_placeholders(self, etc):
        """Run postinst's ensure_placeholders against a temporary directory."""
        text = self.read("postinst")
        start = text.index("ensure_placeholders() {")
        body = text[start:text.index("\n}\n", start) + 3]
        body = body.replace("templates=/usr/share/enigtunnel", f"templates={CLIENT / 'usr/share/enigtunnel'}")
        stub_dir = etc.parent / "bin"
        stub_dir.mkdir()
        stub = stub_dir / "install"
        # Drop -o/-g (needs root); keep -m and the copy.
        stub.write_text('#!/bin/sh\nmode=; while [ $# -gt 2 ]; do case "$1" in -m) mode=$2; shift 2;; '
                        '-o|-g) shift 2;; *) shift;; esac; done\ncp "$1" "$2" && chmod "$mode" "$2"\n',
                        encoding="utf-8")
        stub.chmod(0o755)
        script = (f"set -e\nACCOUNT=enigtunnel\nDIR={etc}\n"
                  "field() { printf '%s\\n' \"$1\" | cut -d: -f\"$2\"; }\n" + body + "ensure_placeholders\n")
        env = dict(os.environ, PATH=f"{stub_dir}:{os.environ['PATH']}")
        return subprocess.run(["sh", "-c", script], env=env, check=True, capture_output=True, text=True)

    def test_postinst_creates_inert_placeholders_only_when_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            etc = Path(directory) / "enigtunnel"
            etc.mkdir()
            (etc / "config").write_text("operator config\n", encoding="utf-8")
            os.symlink("/nonexistent", etc / "known_hosts")
            result = self.run_placeholders(etc)
            self.assertEqual((etc / "config").read_text(encoding="utf-8"), "operator config\n")
            self.assertTrue((etc / "known_hosts").is_symlink())
            self.assertEqual((etc / "identity").stat().st_size, 0)
            self.assertEqual((etc / "identity").stat().st_mode & 0o777, 0o600)
            self.assertIn("placeholder", result.stderr)
            self.assertNotIn("config", result.stderr.replace("placeholder", ""))

            fresh = Path(directory) / "fresh"
            fresh.mkdir()
            (Path(directory) / "bin").rename(Path(directory) / "bin-old")
            self.run_placeholders(fresh)
            self.assertEqual(sorted(p.name for p in fresh.iterdir()), ["config", "identity", "known_hosts"])
            for name, mode in (("config", 0o640), ("known_hosts", 0o640), ("identity", 0o600)):
                self.assertEqual((fresh / name).stat().st_mode & 0o777, mode, name)
            runner = load_runner()
            self.assertEqual(runner.parse_config((fresh / "config").read_text(encoding="utf-8")), [])

    def test_postinst_creates_files_only_with_install(self):
        text = self.read("postinst")
        body = text[text.index("ensure_placeholders() {"):]
        self.assertIn('[ -e "$target" ] || [ -L "$target" ]', body)
        self.assertNotRegex(text, r"ssh-keygen|>\s*\"?\$DIR")

    def test_removal_and_purge_preserve_credentials_and_account(self):
        for name in ("prerm", "postrm"):
            text = self.read(name)
            with self.subTest(script=name):
                self.assertNotRegex(text, r"\brm\b|deluser|delgroup|userdel|groupdel")

    def run_prerm(self, action):
        with tempfile.TemporaryDirectory() as directory:
            stub_dir = Path(directory)
            log = stub_dir / "log"
            stub = stub_dir / "systemctl"
            stub.write_text(
                "#!/bin/sh\n"
                f"echo \"$*\" >> {log}\n"
                "case \"$1\" in list-units)\n"
                "  echo 'enigtunnel@alpha.service loaded active running SSH tunnel alpha'\n"
                "  echo 'enigtunnel@beta.service loaded failed failed SSH tunnel beta'\n"
                "  echo 'enigtunnel@bad;name.service loaded active running injected'\n"
                ";; esac\n",
                encoding="utf-8",
            )
            stub.chmod(0o755)
            env = dict(os.environ, PATH=f"{stub_dir}:{os.environ['PATH']}")
            subprocess.run(["sh", str(CLIENT_SCRIPTS / "prerm"), action], check=True, env=env)
            return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def test_removal_stops_and_disables_only_this_packages_instances(self):
        calls = self.run_prerm("remove")
        mutating = [c for c in calls if not c.startswith("list-units")]
        for instance in ("enigtunnel@alpha.service", "enigtunnel@beta.service"):
            self.assertTrue(any(c.split()[0] == "disable" and instance in c.split() for c in mutating), calls)
            if os.path.isdir("/run/systemd/system"):
                self.assertTrue(any(c.split()[0] == "stop" and instance in c.split() for c in mutating), calls)
        for call in mutating:
            for word in call.split()[1:]:
                if not word.startswith("-"):
                    self.assertRegex(word, r"^enigtunnel@[a-z0-9][a-z0-9-]*\.service$")

    def test_upgrade_leaves_instances_running_and_enabled(self):
        calls = self.run_prerm("upgrade")
        self.assertFalse([c for c in calls if not c.startswith("list-units")], calls)


if __name__ == "__main__":
    unittest.main()
