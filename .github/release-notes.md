## install

### linux / macos (reap)

```sh
reap install github.com/khimaros/sextant
```

### manual

download the archive for your platform from the assets below, verify checksums, and extract:

```sh
sha256sum -c SHA256SUMS --ignore-missing
tar -xzf sextant-<version>-<target>.tar.gz
install -Dm755 sextant-<version>-<target>/sextant ~/.local/bin/sextant
```

## quick start

```sh
sextant --version
sextant init
sextant devices
sextant connect --display --device simulator
```
