"""Shared helpers. Nothing here needs root, installs a package or uses the network."""

import importlib.util
import os
import shutil
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
DEBIAN = PROJECT / "debian"

CLIENT = PROJECT / "src/enigtunnel"
RUNNER = CLIENT / "usr/lib/enigtunnel/enigtunnel.py"
UNIT = CLIENT / "usr/lib/systemd/system/enigtunnel@.service"
EXAMPLE = CLIENT / "usr/share/doc/enigtunnel/config.example"

SERVER = PROJECT / "src/enigtunnel-server"
DROPIN = SERVER / "etc/ssh/sshd_config.d/10-enigtunnel-server.conf"
TEMPLATE = SERVER / "usr/share/enigtunnel-server/authorized_keys.template"

SEARCH_PATH = os.environ.get("PATH", "") + ":/usr/sbin:/sbin"


def require(tool):
    """Return the path of a tool. A missing one fails, unless skipping is asked for."""
    path = shutil.which(tool, path=SEARCH_PATH)
    if path:
        return path
    if os.environ.get("ENIGTUNNEL_SKIP_MISSING") == "1":
        raise unittest.SkipTest(f"{tool} is not installed")
    raise AssertionError(f"{tool} is not installed; set ENIGTUNNEL_SKIP_MISSING=1 to skip its tests")


def load_runner():
    spec = importlib.util.spec_from_file_location("enigtunnel", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def script(package, name):
    """Path of a maintainer script, for example debian/enigtunnel.postinst."""
    return DEBIAN / f"{package}.{name}"


def control_fields(package):
    """The fields of one package in debian/control, with folded lines joined."""
    for paragraph in (DEBIAN / "control").read_text(encoding="utf-8").split("\n\n"):
        fields, key = {}, None
        for line in paragraph.splitlines():
            if line.startswith(" "):
                fields[key] += line
            else:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
        if fields.get("Package") == package:
            return fields
    raise AssertionError(f"debian/control has no package {package}")


def depends(package):
    return {" ".join(d.split()) for d in control_fields(package)["Depends"].split(",")}


TWO_SERVERS = """
# two independent servers
tunnel alpha {
    host alpha.example;
    port 22;
    user operator;
    reverse localhost:8322 localhost:22;
    reverse 127.0.0.1:8080 127.0.0.1:80;
}

tunnel beta {
    host beta.example;
    port 2222;
    user operator;
    reverse [::1]:9000 [2001:db8::5]:443;
}
"""


class CredentialDir:
    """A temporary /etc/enigtunnel lookalike owned by the current user."""

    def __init__(self, config=TWO_SERVERS):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "enigtunnel"
        self.path.mkdir(mode=0o750)
        os.chmod(self.path, 0o750)
        self.write("config", config, 0o640)
        self.write("known_hosts", "alpha.example ssh-ed25519 AAAAtest\n", 0o640)
        self.write("identity", "not a real key\n", 0o600)
        uid, gid = os.getuid(), os.getgid()
        # (root_uid, group_gid, service_uid) as the runner expects them.
        self.ids = (uid, gid, uid)

    def write(self, name, text, mode):
        target = self.path / name
        target.write_text(text, encoding="utf-8")
        os.chmod(target, mode)
        return target

    def cleanup(self):
        self._tmp.cleanup()
