# Server guide: `enigtunnel-server`

The package adds one account to the OpenSSH server of the host. It starts no second server.
To set it up, use the [quick start](../README.md#quick-start).

| File | Content |
|---|---|
| `/etc/enigtunnel-server/authorized_keys` | Public keys of the clients, one line each |
| `/etc/ssh/sshd_config.d/10-enigtunnel-server.conf` | The restrictions of the account |

The account `enigtunnel-server` logs in with a listed key and opens TCP forwards. It has no
shell, command, terminal, file transfer (sftp), or forwarding of agent, X11, network devices
or Unix sockets. SSH certificates are not accepted, also when the host trusts a certificate
authority. Other accounts are not affected.

The client decides where a listener on the server binds: `127.0.0.1` is reachable only from
the server, `0.0.0.0` from the network. Your firewall still applies.

## Clients

**Add:** add the client's public key as one line, ending with a name for the client. It works
at the next login; no reload is needed. Give each client its own ports.

**Remove:** delete the line. That stops new logins only. To end open tunnels as well:

```sh
sudo pkill -u enigtunnel-server
```

This disconnects all clients. The others connect again after about 30 seconds. If the same
key is also listed for another account, delete it there too.

## Security limitations

- **Clients are not isolated from each other, nor from the server.** A client can reach
  everything that the server can reach: services that listen only on `127.0.0.1`, internal
  networks, the metadata address of a cloud server (169.254.169.254), and the tunnel ports of
  every other client, SOCKS proxies included.
- A client can listen on any free port from 1024, also on one that another client normally
  uses.
- `127.0.0.1` protects a listener from the network, not from local users or other clients.
- With both packages on one host, the clients of the server can also use the host's own
  tunnels.

List only keys that you trust with all of this. Otherwise use separate servers.

## Existing sshd settings

- `/etc/ssh/sshd_config` must include `/etc/ssh/sshd_config.d/*.conf`, as it does by default
  on Debian and Ubuntu.
- An earlier `Match` block that also matches the account can weaken a restriction. Check the
  result with the `sshd -T` command of the quick start.
- If you already use `AllowUsers` or `AllowGroups`, add `enigtunnel-server`. Do not create
  such a line for this account: it would lock out everyone who is not on it.
- An existing system account with the name `enigtunnel-server` is used as it is.

## Troubleshooting

`journalctl -u ssh` shows logins and the reasons for refusals.

### The installation stops with "sshd -t rejected the configuration"

The host's ssh configuration has an error, often an older one in another file. The package
does not reload ssh, but its file stays in place, and ssh may not start again until the
error is gone.

**Keep your session open. Do not restart ssh or reboot.** On systems that use `ssh.socket`,
such as Ubuntu, new connections may already fail.

1. Correct the file that the message names. If it is the package's own file, move
   `/etc/ssh/sshd_config.d/10-enigtunnel-server.conf` away.
2. Run `sudo sshd -t` until it prints nothing.
3. Run `sudo dpkg --configure enigtunnel-server`.

### A listed client is refused

The keys file and its folder must belong to root, and nobody else may be able to write to
them. Check that the key is one complete line, and see `AllowUsers` above.

### A port stays in use after a client disappeared

The server drops a dead connection after about 90 seconds.

## Upgrade and removal

An upgrade keeps the keys and your changes to the drop-in.

| Command | Client keys and restrictions | New logins |
|---|---|---|
| `sudo apt remove enigtunnel-server` | Kept | Still work |
| `sudo apt purge enigtunnel-server` | **Deleted** | Refused |

Open tunnels continue until they are closed; end them with the `pkill` command above. The
account stays after both.
