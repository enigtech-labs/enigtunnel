#!/usr/bin/python3
# Copyright 2026 Alvin Yang
# SPDX-License-Identifier: Apache-2.0
"""Run the OpenSSH tunnel for one configured server (one systemd instance).

Usage: enigtunnel.py <tunnel-name>

Reads the Nginx-style /etc/enigtunnel/config, validates the selected
`tunnel` block and the operator-provisioned credentials, then replaces
itself with a single /usr/bin/ssh process so systemd supervises it
directly. Exit status 2 means invalid local configuration or credentials;
systemd does not restart on it.
"""

import grp
import ipaddress
import os
import pwd
import re
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pyparsing as pp

CONFIG_DIR = Path("/etc/enigtunnel")
SERVICE_ACCOUNT = "enigtunnel"
SSH = "/usr/bin/ssh"
EXIT_INVALID = 2

NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
USER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
PORT_RE = re.compile(r"^[0-9]{1,5}$")

CONNECTION = ("host", "port", "user")
# kind -> (endpoint count, side the listener is on, ssh flag)
MAPPINGS = {
    "reverse": (2, "remote", "-R"),
    "forward": (2, "local", "-L"),
    "dynamic-reverse": (1, "remote", "-R"),
    "dynamic-forward": (1, "local", "-D"),
}


class ConfigError(Exception):
    """Invalid configuration; the affected tunnel must not start."""


class CredentialError(Exception):
    """Missing or unsafe operator-provisioned files."""


# --- grammar (bounded Nginx-style subset) ---------------------------------

def _grammar():
    word = pp.Regex(r"[^\s{};#]+")
    directive = pp.Group(word + pp.Group(pp.ZeroOrMore(word)) + pp.Suppress(";"))
    block = pp.Group(
        pp.Suppress(pp.Keyword("tunnel")) + word
        + pp.Suppress("{") + pp.Group(pp.ZeroOrMore(directive)) + pp.Suppress("}")
    )
    config = pp.ZeroOrMore(block)
    config.ignore(pp.Regex(r"#[^\n]*"))
    return config


_GRAMMAR = _grammar()


@dataclass
class Block:
    name: str
    directives: list  # [(name, [values])]


def parse_config(text):
    """Parse the whole file; structural errors and duplicate names fail all starts."""
    try:
        if hasattr(_GRAMMAR, "parse_string"):
            result = _GRAMMAR.parse_string(text, parse_all=True)
        else:  # pyparsing 2.x
            result = _GRAMMAR.parseString(text, parseAll=True)
    except pp.ParseException as exc:
        raise ConfigError(f"configuration syntax error at line {exc.lineno}, column {exc.col}") from None
    blocks, seen = [], set()
    for name, directives in result:
        if name in seen:
            raise ConfigError(f"duplicate tunnel name {name!r}")
        seen.add(name)
        blocks.append(Block(name, [(d[0], list(d[1])) for d in directives]))
    return blocks


# --- values ----------------------------------------------------------------

@dataclass(frozen=True)
class Endpoint:
    address: str
    port: int

    def key(self):
        try:
            return (ipaddress.ip_address(self.address), self.port)
        except ValueError:
            return (self.address.lower(), self.port)

    def __str__(self):
        if ":" in self.address:
            return f"[{self.address}]:{self.port}"
        return f"{self.address}:{self.port}"


def _port(text):
    if not PORT_RE.match(text) or not 1 <= int(text) <= 65535:
        raise ConfigError(f"invalid port {text!r}")
    return int(text)


def _host(text, allow_ipv6=True):
    """Validate a DNS name, IPv4 literal or (unbracketed) IPv6 literal."""
    if ":" in text:
        if not allow_ipv6 or "%" in text:
            raise ConfigError(f"invalid address {text!r}")
        try:
            ipaddress.IPv6Address(text)
        except ValueError:
            raise ConfigError(f"invalid address {text!r}") from None
        return text
    if re.match(r"^[0-9.]+$", text):
        try:
            ipaddress.IPv4Address(text)
        except ValueError:
            raise ConfigError(f"invalid address {text!r}") from None
        return text
    labels = text.split(".")
    if len(text) > 253 or not all(LABEL_RE.match(label) for label in labels):
        raise ConfigError(f"invalid host name {text!r}")
    return text


def _endpoint(text, listener):
    if text.startswith("["):
        match = re.match(r"^\[([^\[\]]+)\]:([^:]+)$", text)
        if not match or ":" not in match.group(1):
            raise ConfigError(f"invalid endpoint {text!r}")
        return Endpoint(_host(match.group(1)), _port(match.group(2)))
    address, sep, port = text.rpartition(":")
    if not sep or not address or ":" in address:
        raise ConfigError(f"invalid endpoint {text!r}")
    if address == "*":
        if not listener:
            raise ConfigError(f"wildcard is only allowed for listeners: {text!r}")
        return Endpoint("*", _port(port))
    return Endpoint(_host(address, allow_ipv6=False), _port(port))


@dataclass
class Mapping:
    kind: str
    listen: Endpoint
    dest: Endpoint = None

    def ssh_args(self):
        flag = MAPPINGS[self.kind][2]
        operand = str(self.listen) if self.dest is None else f"{self.listen}:{self.dest}"
        return [flag, operand]


@dataclass
class Tunnel:
    name: str
    host: str
    port: int
    user: str
    mappings: list = field(default_factory=list)


def select_tunnel(blocks, name):
    """Validate and return the named tunnel; other blocks are not validated."""
    if not NAME_RE.match(name or ""):
        raise ConfigError(f"invalid tunnel name {name!r}")
    matches = [b for b in blocks if b.name == name]
    if not matches:
        raise ConfigError(f"no tunnel block named {name!r}")
    errors, settings, mappings, listeners = [], {}, [], set()
    for directive, values in matches[0].directives:
        try:
            if directive in CONNECTION:
                if directive in settings:
                    raise ConfigError(f"duplicate {directive!r}")
                if len(values) != 1:
                    raise ConfigError(f"{directive!r} takes exactly one value")
                settings[directive] = values[0]
            elif directive in MAPPINGS:
                count, side, _ = MAPPINGS[directive]
                if len(values) != count:
                    raise ConfigError(f"{directive!r} takes {count} endpoint(s), got {len(values)}")
                listen = _endpoint(values[0], listener=True)
                dest = _endpoint(values[1], listener=False) if count == 2 else None
                if (side, listen.key()) in listeners:
                    raise ConfigError(f"duplicate {side} listener {listen}")
                listeners.add((side, listen.key()))
                mappings.append(Mapping(directive, listen, dest))
            else:
                raise ConfigError(f"unsupported directive {directive!r}")
        except ConfigError as exc:
            errors.append(str(exc))
    for key in CONNECTION:
        if key not in settings:
            errors.append(f"missing {key!r}")
    tunnel = None
    if not errors:
        try:
            host = _host(settings["host"])
            port = _port(settings["port"])
            if not USER_RE.match(settings["user"]):
                raise ConfigError(f"invalid user {settings['user']!r}")
            tunnel = Tunnel(name, host, port, settings["user"], mappings)
        except ConfigError as exc:
            errors.append(str(exc))
    if not errors and not mappings:
        errors.append("at least one mapping is required")
    if errors:
        raise ConfigError(f"tunnel {name!r}: " + "; ".join(errors))
    return tunnel


# --- credentials -------------------------------------------------------------

# name -> (owner key, mode); owner key selects root_uid or service_uid.
FILES = {
    "config": ("root", 0o640),
    "known_hosts": ("root", 0o640),
    "identity": ("service", 0o600),
}


def _check(path, is_dir, uid, gid, mode):
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        raise CredentialError(f"{path} is missing") from None
    except OSError as exc:
        raise CredentialError(f"{path} is inaccessible: {exc.strerror}") from None
    kind_ok = stat.S_ISDIR(info.st_mode) if is_dir else stat.S_ISREG(info.st_mode)
    if not kind_ok:
        raise CredentialError(f"{path} must be a {'directory' if is_dir else 'regular file'}, not a symlink or other type")
    if info.st_uid != uid or info.st_gid != gid:
        raise CredentialError(f"{path} has unexpected ownership {info.st_uid}:{info.st_gid}")
    if stat.S_IMODE(info.st_mode) & ~mode:
        raise CredentialError(f"{path} mode {oct(stat.S_IMODE(info.st_mode))} is more permissive than {oct(mode)}")


def check_files(config_dir, root_uid, group_gid, service_uid):
    """Fail closed unless the operator-provisioned layout matches the design."""
    config_dir = Path(config_dir)
    _check(config_dir, True, root_uid, group_gid, 0o750)
    for name, (owner, mode) in FILES.items():
        uid = root_uid if owner == "root" else service_uid
        _check(config_dir / name, False, uid, group_gid, mode)
        if not os.access(config_dir / name, os.R_OK):
            raise CredentialError(f"{config_dir / name} is not readable by the service")
    _check_provisioned(config_dir)


def _check_provisioned(config_dir):
    """Reject the package's inert placeholders (empty key, no pinned host keys)."""
    identity = config_dir / "identity"
    if os.lstat(identity).st_size == 0:
        raise CredentialError(f"{identity} is empty (package placeholder); provision the private key")
    known_hosts = config_dir / "known_hosts"
    try:
        lines = known_hosts.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise CredentialError(f"{known_hosts} is inaccessible: {exc.strerror}") from None
    if not any(line.strip() and not line.lstrip().startswith("#") for line in lines):
        raise CredentialError(f"{known_hosts} pins no host keys (package placeholder); add verified server keys")


def service_ids():
    try:
        return 0, grp.getgrnam(SERVICE_ACCOUNT).gr_gid, pwd.getpwnam(SERVICE_ACCOUNT).pw_uid
    except KeyError:
        raise CredentialError(f"service account or group {SERVICE_ACCOUNT!r} is missing") from None


# --- ssh -------------------------------------------------------------------

def build_ssh_argv(tunnel, config_dir=CONFIG_DIR):
    config_dir = Path(config_dir)
    options = (
        "BatchMode=yes",
        "IdentitiesOnly=yes",
        "PasswordAuthentication=no",
        "ChallengeResponseAuthentication=no",
        "StrictHostKeyChecking=yes",
        f"UserKnownHostsFile={config_dir / 'known_hosts'}",
        "GlobalKnownHostsFile=/dev/null",
        "ExitOnForwardFailure=yes",
        "ServerAliveInterval=30",
        "ServerAliveCountMax=3",
    )
    argv = [SSH, "-F", "/dev/null", "-N", "-T", "-i", str(config_dir / "identity")]
    for option in options:
        argv += ["-o", option]
    argv += ["-l", tunnel.user, "-p", str(tunnel.port)]
    for mapping in tunnel.mappings:
        argv += mapping.ssh_args()
    return argv + ["--", tunnel.host]


def run(argv, config_dir, ids, exec_fn):
    """Validate, then hand off to exec_fn(ssh_argv). Returns an exit status."""
    if len(argv) != 1:
        print("usage: enigtunnel.py <tunnel-name>", file=sys.stderr)
        return EXIT_INVALID
    try:
        if not NAME_RE.match(argv[0]):
            raise ConfigError(f"invalid tunnel name {argv[0]!r}")
        check_files(config_dir, *ids)
        text = (Path(config_dir) / "config").read_text(encoding="utf-8")
        tunnel = select_tunnel(parse_config(text), argv[0])
    except (ConfigError, CredentialError, OSError, UnicodeDecodeError) as exc:
        print(f"enigtunnel: {exc}", file=sys.stderr)
        return EXIT_INVALID
    ssh_argv = build_ssh_argv(tunnel, config_dir)
    print(f"enigtunnel: starting {tunnel.name}: {tunnel.user}@{tunnel.host}:{tunnel.port} "
          f"with {len(tunnel.mappings)} mapping(s)", file=sys.stderr, flush=True)
    exec_fn(ssh_argv)
    return 0


def _exec(ssh_argv):
    try:
        os.execv(ssh_argv[0], ssh_argv)
    except OSError as exc:
        print(f"enigtunnel: cannot execute {ssh_argv[0]}: {exc.strerror}", file=sys.stderr)
        sys.exit(1)


def main():
    try:
        ids = service_ids()
    except CredentialError as exc:
        print(f"enigtunnel: {exc}", file=sys.stderr)
        return EXIT_INVALID
    return run(sys.argv[1:], CONFIG_DIR, ids, _exec)


if __name__ == "__main__":
    sys.exit(main())
