# EnigTunnel

Keep SSH tunnels open between Linux machines, without your own scripts.
EnigTunnel uses the OpenSSH that your system already has. It adds a supervised client and
a server account that can only open tunnels.

A typical use: a computer behind a home or office router opens a tunnel to a server, and
you reach the computer through that server.

There are two Debian packages. Each works without the other.

| Package | Install it on | What it does |
|---|---|---|
| `enigtunnel` | The machine that opens tunnels | Runs one systemd service per SSH server, checks its files before each start, and reconnects after a failure |
| `enigtunnel-server` | The SSH server | Adds the account `enigtunnel-server`, which accepts listed keys and TCP forwards, and nothing else |

The client can also use an ordinary account on any OpenSSH server.

## Requirements

Tested on Ubuntu 24.04, Ubuntu 26.04 and Debian 13, on amd64. Other releases and
architectures, arm64 included, are untested. The server needs OpenSSH 8.2 or later.

## Quick start

This opens port 7322 on the server. Connections to it reach the SSH server of the client
machine. Replace `server.example.com` and the two `REPLACE_WITH_...` texts. Lines that start
with `#` are explanations.

### Download

On both machines, into the same folder that you use for the next steps:

```sh
base=https://github.com/enigtech-labs/enigtunnel/releases/download/v0.1.0
curl -fLO "$base/SHA256SUMS"
curl -fLO "$base/enigtunnel-server_0.1.0-1_all.deb"   # on the server
curl -fLO "$base/enigtunnel_0.1.0-1_all.deb"          # on the client
```

### 1. Server: install

```sh
sha256sum --ignore-missing -c SHA256SUMS
sudo apt install ./enigtunnel-server_0.1.0-1_all.deb
```

Check that the restrictions are active. The command must print these four lines:
`authorizedkeysfile /etc/enigtunnel-server/authorized_keys`,
`forcecommand /usr/sbin/nologin`, `maxsessions 0` and `trustedusercakeys none`.

```sh
sudo sshd -T -C user=enigtunnel-server,host=client,addr=127.0.0.1 |
    grep -E '^(authorizedkeysfile|forcecommand|maxsessions|trustedusercakeys) ' | sort
```

Show the server's host key. The client needs it in step 4.

```sh
cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub
```

### 2. Client: install and make a key

```sh
sha256sum --ignore-missing -c SHA256SUMS
sudo apt install ./enigtunnel_0.1.0-1_all.deb
# Delete the placeholder, but only if it is still empty.
sudo find /etc/enigtunnel/identity -empty -delete
sudo ssh-keygen -q -t ed25519 -N '' -C "$(hostname)" -f /etc/enigtunnel/identity
sudo chown enigtunnel:enigtunnel /etc/enigtunnel/identity
sudo cat /etc/enigtunnel/identity.pub
```

### 3. Server: allow the client

Use the line that the last command printed on the client.

```sh
echo 'REPLACE_WITH_CLIENT_PUBLIC_KEY' | sudo tee -a /etc/enigtunnel-server/authorized_keys
```

### 4. Client: configure and start

Use the host key that the server printed in step 1. It is how the client recognises the
server, so copy it over a connection that you trust.

```sh
echo 'server.example.com REPLACE_WITH_SERVER_HOST_KEY' | sudo tee -a /etc/enigtunnel/known_hosts
sudo tee -a /etc/enigtunnel/config <<'EOF'
tunnel office {
    host server.example.com;
    port 22;
    user enigtunnel-server;

    # SERVER_LISTENER LOCAL_DESTINATION
    reverse 127.0.0.1:7322 127.0.0.1:22;
}
EOF
sudo systemctl enable --now enigtunnel@office
systemctl status --no-pager enigtunnel@office
```

### 5. Server: use the tunnel

The first line shows the listener. The second logs in to the client machine; use an account
that exists there.

```sh
ss -ltn 'sport = :7322'
ssh -p 7322 YOUR_ACCOUNT@127.0.0.1
```

If something does not work, see [client troubleshooting](doc/client.md#troubleshooting)
and [server troubleshooting](doc/server.md#troubleshooting).

## Security

- Keys only. The client never accepts an unknown host key, and refuses key and
  configuration files that others could read or change.
- The server account has no shell, commands, terminal, file transfer or agent forwarding.
- Installing the client starts nothing. Installing the server checks the whole sshd
  configuration before it reloads ssh, and never restarts it.
- **Clients of one server are not isolated from each other.** A listed key can reach
  everything that the server can reach. Read the
  [limitations](doc/server.md#security-limitations) before you add keys of other people.
- The packages are not signed. `SHA256SUMS` detects a damaged download, not a compromised
  release page.

Please report vulnerabilities [privately](SECURITY.md).

## More

- [Client guide](doc/client.md) and [server guide](doc/server.md): all settings, status and
  logs, removal, troubleshooting
- [Changes](debian/changelog)
- [Build and contribute](CONTRIBUTING.md)
- Questions and problems: [GitHub Issues](https://github.com/enigtech-labs/enigtunnel/issues)

## License

Copyright 2026 Alvin Yang. Published by EnigTech LLC under the
[Apache License 2.0](LICENSE).
