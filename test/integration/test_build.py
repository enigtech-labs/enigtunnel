"""The packages that dpkg-buildpackage makes."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import PROJECT, require

VERSION = "0.1.0-1"
CONTENTS = {
    "enigtunnel": {
        "usr/lib/enigtunnel/enigtunnel.py": "-rwxr-xr-x",
        "usr/lib/systemd/system/enigtunnel@.service": "-rw-r--r--",
        "usr/share/doc/enigtunnel/changelog.Debian.gz": "-rw-r--r--",
        "usr/share/doc/enigtunnel/README": "-rw-r--r--",
        "usr/share/doc/enigtunnel/config.example": "-rw-r--r--",
        "usr/share/doc/enigtunnel/copyright": "-rw-r--r--",
        "usr/share/enigtunnel/config.template": "-rw-r--r--",
        "usr/share/enigtunnel/host-keys.template": "-rw-r--r--",
    },
    "enigtunnel-server": {
        "etc/ssh/sshd_config.d/10-enigtunnel-server.conf": "-rw-r--r--",
        "usr/share/doc/enigtunnel-server/changelog.Debian.gz": "-rw-r--r--",
        "usr/share/doc/enigtunnel-server/README": "-rw-r--r--",
        "usr/share/doc/enigtunnel-server/copyright": "-rw-r--r--",
        "usr/share/enigtunnel-server/authorized_keys.template": "-rw-r--r--",
    },
}
SCRIPTS = {
    "enigtunnel": {"control", "md5sums", "postinst", "postrm", "prerm"},
    "enigtunnel-server": {"conffiles", "control", "md5sums", "postinst", "postrm"},
}


def copy(target):
    shutil.copytree(PROJECT, target, ignore=shutil.ignore_patterns(".git"))
    return target


def build(project):
    """Build in a private folder; the packages are written beside the project."""
    require("dh")
    env = {k: v for k, v in os.environ.items()
           if k != "SOURCE_DATE_EPOCH" and not k.startswith(("DEB_", "DH_", "GIT_"))}
    result = subprocess.run([require("dpkg-buildpackage"), "-us", "-uc", "-b"], cwd=project,
                            capture_output=True, text=True, env=env)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return project.parent


class Packages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dpkg = require("dpkg-deb")
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.temp = Path(temp.name)
        project = copy(cls.temp / "one/enigtunnel")
        # Leftovers and odd modes of a working copy must not reach a package.
        cache = project / "src/enigtunnel/usr/lib/enigtunnel/__pycache__"
        cache.mkdir(exist_ok=True)
        (cache / "enigtunnel.cpython-312.pyc").write_bytes(b"x")
        os.chmod(project / "src/enigtunnel/usr/lib/systemd/system/enigtunnel@.service", 0o666)
        cls.dist = build(project)

    def deb(self, name):
        return self.dist / f"{name}_{VERSION}_all.deb"

    def output(self, *args):
        return subprocess.run([self.dpkg, *map(str, args)], check=True, capture_output=True, text=True).stdout

    def test_makes_exactly_these_packages(self):
        self.assertEqual({p.name for p in self.dist.glob("*.*deb")}, {self.deb(name).name for name in CONTENTS})

    def test_metadata(self):
        for name in CONTENTS:
            with self.subTest(package=name):
                self.assertEqual(self.output("-f", self.deb(name), "Package").strip(), name)
                self.assertEqual(self.output("-f", self.deb(name), "Version").strip(), VERSION)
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
                    mode = 0o644 if path.name in ("control", "conffiles", "md5sums") else 0o755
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

    def test_the_drop_in_is_the_only_conffile(self):
        self.assertEqual(self.output("-I", self.deb("enigtunnel-server"), "conffiles").split(),
                         ["/etc/ssh/sshd_config.d/10-enigtunnel-server.conf"])

    def test_debhelper_adds_no_service_commands(self):
        for name in CONTENTS:
            for script in ("postinst", "postrm"):
                with self.subTest(package=name, script=script):
                    text = self.output("-I", self.deb(name), script)
                    self.assertNotIn("deb-systemd", text)
                    self.assertNotIn("#DEBHELPER#", text)

    def test_the_same_source_gives_the_same_packages(self):
        project = copy(self.temp / "two/enigtunnel")
        for path in project.rglob("*"):
            os.utime(path, (1, 1), follow_symlinks=False)
        again = build(project)
        for name in CONTENTS:
            self.assertEqual(self.deb(name).read_bytes(), (again / self.deb(name).name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
