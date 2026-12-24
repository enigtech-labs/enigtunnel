# Contributing

Report problems and ideas in
[GitHub Issues](https://github.com/enigtech-labs/enigtunnel/issues), vulnerabilities only as
described in [SECURITY.md](SECURITY.md). For a larger change, please open an issue first.

## Layout

| Folder | Content |
|---|---|
| `src/<package>/` | Files as they are installed |
| `deploy/package/<package>/` | Package metadata and maintainer scripts |
| `deploy/build/build.sh` | Builds both packages |
| `test/` | Unit and integration tests |

## Test

On Debian or Ubuntu:

```sh
sudo apt install python3-pyparsing openssh-client openssh-server systemd dpkg git
test/run.sh
```

The tests need no root and install nothing. If a tool is missing, they fail; to skip the
affected tests instead, set `ENIGTUNNEL_SKIP_MISSING=1`. A change of behaviour needs a test.

## Build

```sh
deploy/build/build.sh
```

This writes both packages and `SHA256SUMS` to `dist/`. The files depend only on the commit
and on the system's `dpkg` and `xz`, so two builds on the same system release are identical.
Release files are built on the system that the release notes name.

Outside a git checkout, for example from a source archive, set `SOURCE_DATE_EPOCH` to a time
in seconds since 1970. To get the release files, use the time of the release commit.

## License

Contributions are accepted under the [Apache License 2.0](LICENSE).
