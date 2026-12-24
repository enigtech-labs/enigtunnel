# Client guide: `enigtunnel`

To set up a first tunnel, use the [quick start](../README.md#quick-start).

## Files

| File | Owner and mode | Content |
|---|---|---|
| `/etc/enigtunnel/` | `root:enigtunnel` 0750 | |
| `/etc/enigtunnel/config` | `root:enigtunnel` 0640 | The tunnels |
| `/etc/enigtunnel/known_hosts` | `root:enigtunnel` 0640 | Host keys of the servers |
| `/etc/enigtunnel/identity` | `enigtunnel:enigtunnel` 0600 | The private key, without passphrase |

Installation creates placeholders for files that do not exist, and never changes existing
ones. A tunnel does not start while a placeholder is in place, or when a file is a symbolic
link, has another owner, or has a more open mode.

One key serves all tunnels of the machine.

## Configuration

One `tunnel NAME { ... }` block per SSH server. `NAME` has lower-case letters, digits and
hyphens. Each block needs `host`, `port`, `user` and at least one mapping.

| Mapping | Listens on | Connections go to |
|---|---|---|
| `reverse LISTEN DESTINATION;` | The server | A destination seen from the client |
| `forward LISTEN DESTINATION;` | The client | A destination seen from the server |
| `dynamic-reverse LISTEN;` | The server, as SOCKS proxy | Anything that the client can reach |
| `dynamic-forward LISTEN;` | The client, as SOCKS proxy | Anything that the server can reach |

```text
tunnel office {
    host ssh.example.com;
    port 22;
    user enigtunnel-server;

    reverse         127.0.0.1:7322 127.0.0.1:22;
    forward         127.0.0.1:8080 127.0.0.1:80;
    dynamic-forward 127.0.0.1:1081;
}
```

- A block can have any number of mappings. IPv6 addresses are written `[address]:port`.
- `127.0.0.1` keeps a listener on the machine. `*` or `0.0.0.0` opens it to the network.
- On `enigtunnel-server` a listener needs port 1024 or higher.
- **SOCKS listeners have no login.** `dynamic-reverse` gives everyone who can reach its port
  on the server, local users included, access to everything the client can reach.
- For another SSH port than 22, write the host in `known_hosts` as `[host]:port`.

An invalid value stops only its own tunnel. A syntax error or a duplicate name stops every
new start, reconnects included, so check your edit by restarting one tunnel.

## Daily use

```sh
sudo systemctl enable --now enigtunnel@office    # start now and at boot
sudo systemctl restart enigtunnel@office         # after a change in config
systemctl list-units 'enigtunnel@*'              # all tunnels
journalctl -u enigtunnel@office                  # log
sudo systemctl disable --now enigtunnel@office   # stop
```

Tunnels are independent. After a failed connection, a tunnel tries again every 30 seconds. A
dead connection is noticed after about 90 seconds.

## Troubleshooting

Look at the log first. A line that starts with `enigtunnel:` comes from the check before the
start; other lines come from `ssh`.

| Message | Meaning |
|---|---|
| `enigtunnel: ...`, and the service has status 2 | A problem in the configuration or files. It is not tried again: correct it, then restart the tunnel |
| `Host key verification failed` | The server's key is missing from `known_hosts`, or is different. Compare it with the key on the server before you change anything |
| `Permission denied (publickey)` | The public key is not on the server, or `user` is wrong |
| `remote port forwarding failed` | The port is in use on the server, or is below 1024 |

## Upgrade and removal

An upgrade keeps your files. Running tunnels continue on the old version until you restart
them.

`sudo apt remove enigtunnel` stops and disables all its tunnels. Your files in
`/etc/enigtunnel` and the account `enigtunnel` stay, also after `apt purge`. To delete them:

```sh
sudo rm -r /etc/enigtunnel
sudo deluser --system enigtunnel
```

Also delete the client's line on each server.
