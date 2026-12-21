# <img src="docs/media/icon.svg" alt="" width="40"> sextant

host control software, simulator, and experimental AVR firmware for PaletteGear and MonogramCC modular controllers.

![sextant dark OLED modular controller simulator](docs/media/hero.png)

status: active | tags: hardware, embedded, desktop

PaletteGear and MonogramCC controllers snap together dials, buttons, sliders, and a screen over magnetic links, but the vendor apps are closed and leave Linux behind. sextant speaks both USB protocols directly in pure Rust (`nusb`) from a single binary, pairing `.plp` profile switching and HID/MIDI mapping with an offline simulator.

## features

- **PaletteGear and MonogramCC USB support**: speaks legacy JSON (`16D0:09F8`) and `0x7E`-framed msgpack (`0483:A2C5`) over pure-Rust USB without `libusb`.
- **profiles and actions**: parses PaletteApp `.plp` configs with multi-profile switching, cycle/trigger/accumulate/delta behaviors, LED colors, and shell commands (`${SEXTANT_CONFIG}`, `%AMBIT_VALUE%`).
- **device-free simulator**: dark OLED GUI (`--device simulator --display`) rendering `expertkit`, `prokit`, `base-only`, and `monogram` layouts with keyboard input injection.
- **HID, MIDI, and screen assets**: programs USB HID keymaps and MIDI notes onto devices, converts PNG icons to 4bpp `.raw` bitmaps, and uploads them to base screen slots.
- **protocol inspector and LED demos**: decodes live input events or offline usbmon `.pcapng` captures (`tools inspect`) and drives `sinebow`, `lavalamp`, and `lightshow` demos.

## quick start

install a prebuilt Linux or macOS binary via [reap](https://github.com/khimaros/reap) (or download an archive and verify `SHA256SUMS` from [GitHub Releases](https://github.com/khimaros/sextant/releases)):

```sh
reap install github.com/khimaros/sextant
sextant init                                      # seed ~/.config/sextant once
sextant connect --display --device simulator      # launch the GUI with no hardware
```

`sextant init` extracts the bundled profiles, helper scripts, and screen assets into `~/.config/sextant` (`$XDG_CONFIG_HOME/sextant` when set) without overwriting user edits unless `--force` is passed.

## usage

all commands auto-detect the first attached controller, accept `--device VENDOR:PRODUCT` / `--device-index N`, or run against the fake backend with `--device simulator`:

```sh
sextant devices                                              # list attached controllers + simulator
sextant profiles                                             # list profile sets in ~/.config/sextant
sextant connect --profiles multifunction-buttons             # run headless input/keepalive loop
sextant connect --display --device simulator --fake-layout monogram
sextant demo sinebow --display --device simulator            # watch an LED demo in the GUI
sextant map hid --config ~/.config/sextant/profiles/hidmap.plp
sextant resource convert icon.png 23.raw                     # encode 128x128 PNG to device .raw
sextant tools inspect                                        # decode live inputs (or pass a .pcapng)
```

in the GUI window, `Tab` rotates the layout (and core screen), digit keys or `PageUp`/`PageDown` select modules, arrows and `Space` drive simulated inputs, and `?` toggles the keybinding overlay.

## architecture

```text
PaletteGear / MonogramCC USB  (or --device simulator)
  -> sextant-usb (nusb) | sextant-fake (in-memory emulator)
  -> sextant-core (JSON/msgpack codec, layout tree, behaviors, controller)
  -> HID / MIDI / shell commands / LEDs / screen / sextant-sim GUI
```

sextant is a Rust workspace (`sextant-core`, `sextant-fake`, `sextant-usb`, `sextant-sim`, `sextant-cli`, and `no_std` `sextant-failsafe`) evolved from the Python `ambit` and C `ambit-firmware` projects.

caveats:
- prebuilt releases target Linux (`x86_64`/`aarch64` static musl) and macOS (`aarch64`/`x86_64`); Windows is not targeted.
- the alternative `at90usb1286` AVR firmware in [firmware/](firmware/README.md) is early and HIGHLY EXPERIMENTAL -- it has NOT been verified on hardware; do not flash a device you care about.
- the Monogram Orbiter third joystick channel and press-framing center are not yet modeled (see [docs/monogram-protocol.md](docs/monogram-protocol.md)).

## development

toolchains are pinned in [mise.toml](mise.toml):

```sh
mise install
make                      # build stripped release binary (target/release/sextant)
make lint                 # cargo fmt --check + clippy -D warnings
make test                 # rust tests + workflow and media validation
make test-e2e             # python end-to-end suite via uv
make precommit            # full pre-commit gate (lint + build + test)
make media                # regenerate docs/media/hero.png via xvfb-run
make release              # package static musl archive + SHA256SUMS into dist/
make clean-intermediates  # prune debug and build intermediates, keeping release binary
```

see [REQUIREMENTS.md](REQUIREMENTS.md), [DESIGN.md](DESIGN.md), [docs/monogram-protocol.md](docs/monogram-protocol.md), [ROADMAP.md](ROADMAP.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [firmware/README.md](firmware/README.md). licensed under GPL-3.0-or-later ([LICENSE](LICENSE)).
