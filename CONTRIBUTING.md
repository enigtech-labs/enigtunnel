# Contributing

Report problems and ideas in
[GitHub Issues](https://github.com/enigtech-labs/enigtunnel/issues), vulnerabilities only as
described in [SECURITY.md](SECURITY.md). For a larger change, please open an issue first.

## Layout

| Folder | Content |
|---|---|
| `src/<package>/` | Files as they are installed |
| `debian/` | Standard Debian packaging for both packages, with the [changes](debian/changelog) |
| `test/` | Unit and integration tests |

## Test

On Debian or Ubuntu:

```sh
sudo apt install build-essential debhelper python3-pyparsing openssh-client openssh-server systemd
test/run.sh
```

The tests need no root and install nothing. If a tool is missing, they fail; to skip the
affected tests instead, set `ENIGTUNNEL_SKIP_MISSING=1`. A change of behaviour needs a test.

## Build

With the packages above installed:

```sh
dpkg-buildpackage -us -uc -b
```

This writes both packages to the folder above the repository. `debian/changelog` gives the
version and the build time, so the same source gives identical packages on the same system
release. The release notes name the system that built the release files.

## License

Contributions are accepted under the [Apache License 2.0](LICENSE).
