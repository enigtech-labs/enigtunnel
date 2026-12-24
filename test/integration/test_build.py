"""The build script and the packages it makes."""

import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import PROJECT, require

EPOCH = "1700000000"
CONTENTS = {
    "enigtunnel": {
        "usr/lib/enigtunnel/enigtunnel.py": "-rwxr-xr-x",
        "usr/lib/systemd/system/enigtunnel@.service": "-rw-r--r--",
        "usr/share/doc/enigtunnel/README": "-rw-r--r--",
        "usr/share/doc/enigtunnel/config.example": "-rw-r--r--",
        "usr/share/doc/enigtunnel/copyright": "-rw-r--r--",
        "usr/share/enigtunnel/config.template": "-rw-r--r--",
        "usr/share/enigtunnel/host-keys.template": "-rw-r--r--",
    },
    "enigtunnel-server": {
        "etc/ssh/sshd_config.d/10-enigtunnel-server.conf": "-rw-r--r--",
        "usr/share/doc/enigtunnel-server/README": "-rw-r--r--",
        "usr/share/doc/enigtunnel-server/copyright": "-rw-r--r--",
        "usr/share/enigtunnel-server/authorized_keys.template": "-rw-r--r--",
    },
}
SCRIPTS = {
    "enigtunnel": {"control", "postinst", "postrm", "prerm"},
    "enigtunnel-server": {"conffiles", "control", "postinst", "postrm"},
}


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dpkg = require("dpkg-deb")
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.temp = Path(temp.name)

    def copy(self, name):
        target = self.temp / f"{self.id().rsplit('.', 1)[-1]}-{name}"
        shutil.copytree(PROJECT, target, ignore=shutil.ignore_patterns(".git", "dist"))
        return target

    @staticmethod
    def build(project, *args, epoch=EPOCH):
        env = {k: v for k, v in os.environ.items() if k != "SOURCE_DATE_EPOCH" and not k.startswith("GIT_")}
        env["GIT_CEILING_DIRECTORIES"] = str(project.parent)
        if epoch:
            env["SOURCE_DATE_EPOCH"] = epoch
        return subprocess.run([str(project / "deploy/build/build.sh"), *args],
                              capture_output=True, text=True, env=env)

    def built(self, project, *args, **options):
        result = self.build(project, *args, **options)
        self.assertEqual(result.returncode, 0, result.stderr)
        return project / "dist"

    def replace(self, path, old, new):
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")


class Packages(BuildTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        project = cls.temp / "project"
        shutil.copytree(PROJECT, project, ignore=shutil.ignore_patterns(".git", "dist"))
        # Leftovers and odd modes of a working copy must not reach a package.
        cache = project / "src/enigtunnel/usr/lib/enigtunnel/__pycache__"
        cache.mkdir(exist_ok=True)
        (cache / "enigtunnel.cpython-312.pyc").write_bytes(b"x")
        (project / "src/enigtunnel-server/usr/share/.keep").touch()
        os.chmod(project / "src/enigtunnel/usr/lib/systemd/system/enigtunnel@.service", 0o666)
        os.chmod(project / "src/enigtunnel/usr/lib/enigtunnel/enigtunnel.py", 0o600)
        result = cls.build(project)
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.dist = project / "dist"

    def deb(self, name):
        return self.dist / f"{name}_0.1.0-1_all.deb"

    def output(self, *args):
        return subprocess.run([self.dpkg, *map(str, args)], check=True, capture_output=True, text=True).stdout

    def test_only_the_release_files_are_made(self):
        self.assertEqual({p.name for p in self.dist.iterdir()},
                         {"SHA256SUMS", *(self.deb(name).name for name in CONTENTS)})

    def test_metadata(self):
        for name in CONTENTS:
            with self.subTest(package=name):
                self.assertEqual(self.output("-f", self.deb(name), "Package").strip(), name)
                self.assertEqual(self.output("-f", self.deb(name), "Version").strip(), "0.1.0-1")
                self.assertEqual(self.output("-f", self.deb(name), "Architecture").strip(), "all")
                self.assertEqual(self.output("-f", self.deb(name), "Maintainer").strip(),
                                 "EnigTech LLC <enigtunnel@enigtech.com>")
                self.assertEqual(self.output("-f", self.deb(name), "Homepage").strip(),
                                 "https://github.com/enigtech-labs/enigtunnel")

    def test_exact_files_modes_and_owner(self):
        for name, expected in CONTENTS.items():
            with self.subTest(package=name):
                files = {}
                for line in self.output("-c", self.deb(name)).splitlines():
                    mode, owner, rest = line.split(None, 2)
                    path = rest.split()[-1][2:]
                    self.assertEqual(owner, "root/root", path)
                    if mode.startswith("d"):
                        self.assertEqual(mode, "drwxr-xr-x", path)
                    else:
                        files[path] = mode
                self.assertEqual(files, expected)

    def test_control_files(self):
        for name, expected in SCRIPTS.items():
            with self.subTest(package=name):
                control = self.temp / f"control-{name}"
                self.output("-e", self.deb(name), control)
                self.assertEqual({p.name for p in control.iterdir()}, expected)
                for path in control.iterdir():
                    mode = 0o644 if path.name in ("control", "conffiles") else 0o755
                    self.assertEqual(path.stat().st_mode & 0o7777, mode, path.name)

    def test_licence_and_absence_of_keys(self):
        for name in CONTENTS:
            with self.subTest(package=name):
                root = self.temp / f"files-{name}"
                self.output("-x", self.deb(name), root)
                notice = (root / f"usr/share/doc/{name}/copyright").read_text(encoding="utf-8")
                self.assertIn("Apache-2.0", notice)
                self.assertIn("2026 Alvin Yang", notice)
                for path in root.rglob("*"):
                    if path.is_file():
                        self.assertNotIn(b"PRIVATE KEY", path.read_bytes(), path)

    def test_checksums(self):
        lines = (self.dist / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines, [f"{hashlib.sha256(self.deb(n).read_bytes()).hexdigest()}  {self.deb(n).name}"
                                 for n in CONTENTS])


class Builder(BuildTest):
    def test_builds_are_identical(self):
        one, two = self.copy("one"), self.copy("two")
        os.utime(two / "src/enigtunnel/usr/lib/enigtunnel/enigtunnel.py", (1, 1))
        other = self.temp / "elsewhere"
        self.assertEqual(self.build(two, "--output", str(other)).returncode, 0)
        self.assertEqual((self.built(one) / "SHA256SUMS").read_bytes(), (other / "SHA256SUMS").read_bytes())

    def test_uses_the_commit_time(self):
        git = require("git")
        project = self.copy("repo")
        env = dict(os.environ, GIT_COMMITTER_DATE=f"{EPOCH} +0000", GIT_AUTHOR_DATE="1600000000 +0000",
                   GIT_CONFIG_GLOBAL="/dev/null")
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test"]):
            subprocess.run([git, "-C", str(project), *args], check=True, env=env)
        from_commit = (self.built(project, epoch=None) / "SHA256SUMS").read_bytes()
        self.assertEqual(from_commit, (self.built(self.copy("plain")) / "SHA256SUMS").read_bytes())

    def test_refuses_to_guess_the_time(self):
        project = self.copy("no-git")
        result = self.build(project, epoch=None)
        self.assertEqual(result.returncode, 1)
        self.assertIn("SOURCE_DATE_EPOCH", result.stderr)
        self.assertEqual(self.build(project, epoch="yesterday").returncode, 1)
        self.assertFalse((project / "dist").exists())

    def test_refuses_wrong_metadata(self):
        for case, path, old, new in (
                ("version", "enigtunnel-server/control", "Version: 0.1.0-1", "Version: 0.1.0-2"),
                ("name", "enigtunnel/control", "Package: enigtunnel", "Package: other")):
            with self.subTest(case=case):
                project = self.copy(case)
                self.replace(project / "deploy/package" / path, old, new)
                self.assertEqual(self.build(project).returncode, 1)
                self.assertFalse((project / "dist").exists())
        project = self.copy("copyright")
        (project / "deploy/package/enigtunnel/copyright").unlink()
        self.assertEqual(self.build(project).returncode, 1)

    def test_usage_error(self):
        self.assertEqual(self.build(PROJECT, "--install").returncode, 2)
        self.assertEqual(self.build(PROJECT, "--output").returncode, 2)


if __name__ == "__main__":
    unittest.main()
