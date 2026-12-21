SHELL := /bin/bash

.DEFAULT_GOAL := build

CARGO ?= cargo
CLI := sextant-cli

# run the sextant binary (used by the asset-conversion target)
RUN := $(CARGO) run -q -p $(CLI) --

# embedded resources (layouts, assets, reference firmware) live with the core
# crate so they can be compiled into the binary.
RESOURCES := crates/sextant-core/resources

# dfu / flashing
DFU_MCU := at90usb1286
FIRMWARE_LATEST := 1.4.6136
FIRMWARE_LEDOPT := 1.3.1
ASSET_INDICES := 23 24 25

.PHONY: help
help: ## list available targets
	@grep -hE '^[a-zA-Z0-9_%-]+:.*?## ' $(MAKEFILE_LIST) \
		| sort | awk 'BEGIN{FS=":.*?## "}{printf "  %-22s %s\n", $$1, $$2}'

# --- build / test ---

.PHONY: build
build: ## build the host workspace (release)
	$(CARGO) build --release

# release packaging: defaults to a static linux x86-64 musl archive; override
# DIST_TARGET and DIST_TAG for other targets (used locally and by CI).
DIST_TARGET ?= x86_64-unknown-linux-musl
DIST_TAG ?= $(shell git describe --tags --exact-match 2>/dev/null || echo dev)
DIST_DIR := dist
DIST_NAME := sextant-$(DIST_TAG)-$(DIST_TARGET)
DIST_BIN := target/$(DIST_TARGET)/release/sextant
DIST_ARCHIVE := $(DIST_DIR)/$(DIST_NAME).tar.gz
REMAP_FLAGS := --remap-path-prefix=$(CURDIR)=/src --remap-path-prefix=$(HOME)=/build$(if $(CARGO_HOME), --remap-path-prefix=$(CARGO_HOME)=/cargo,)

.PHONY: dist
dist: ## build and package a release archive (override DIST_TARGET / DIST_TAG)
	rustup target list --installed | grep -qx "$(DIST_TARGET)" || rustup target add "$(DIST_TARGET)"
	RUSTFLAGS="$(REMAP_FLAGS)" \
	CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER="rust-lld" \
	CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS="-C link-self-contained=yes $(REMAP_FLAGS)" \
	CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER="rust-lld" \
	CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_RUSTFLAGS="-C link-self-contained=yes $(REMAP_FLAGS)" \
	$(CARGO) build --release --locked --target $(DIST_TARGET) -p $(CLI)
	rm -rf "$(DIST_DIR)/$(DIST_NAME)"
	mkdir -p "$(DIST_DIR)/$(DIST_NAME)"
	cp "$(DIST_BIN)" "$(DIST_DIR)/$(DIST_NAME)/"
	for f in LICENSE README.md; do \
		[ -f "$$f" ] && cp "$$f" "$(DIST_DIR)/$(DIST_NAME)/"; \
	done
	COPYFILE_DISABLE=1 tar -C "$(DIST_DIR)" -czf "$(DIST_ARCHIVE)" "$(DIST_NAME)"
	rm -rf "$(DIST_DIR)/$(DIST_NAME)"
	@echo "dist: $(DIST_ARCHIVE)"

.PHONY: dist-checksums
dist-checksums: ## write sorted SHA256SUMS for archives in dist/
	( cd "$(DIST_DIR)" && LC_ALL=C sha256sum sextant-* > SHA256SUMS )

.PHONY: release
release: dist dist-checksums ## package release archive and SHA256SUMS into dist/

LEVEL ?= minor
VERSION ?=

.PHONY: bump
bump: ## bump Cargo.toml + Cargo.lock version (LEVEL=minor|patch|major, VERSION=X.Y.Z)
	python3 scripts/bump.py --level "$(LEVEL)" $(if $(VERSION),--version "$(VERSION)",)

.PHONY: check
check: ## type-check the host workspace
	$(CARGO) check

.PHONY: test
test: ## run rust unit + integration tests and workflow/media checks
	$(CARGO) test
	python3 e2e/test_release_workflow.py
	python3 e2e/test_media.py

.PHONY: test-e2e
test-e2e: build ## run python end-to-end tests against the release binary (uv)
	@if [ -f e2e/pyproject.toml ]; then cd e2e && SEXTANT_BIN="$(CURDIR)/target/release/sextant" uv run pytest; \
	else echo "test-e2e: not yet implemented (see ROADMAP.md phase 3)"; fi

.PHONY: fmt
fmt: ## format the code
	$(CARGO) fmt

.PHONY: lint
lint: ## check formatting and run clippy (warnings as errors)
	$(CARGO) fmt --check
	$(CARGO) clippy --all-targets -- -D warnings

.PHONY: precommit
precommit: lint build test ## lint + build + test (run before committing)

.PHONY: setup
setup: ## install toolchains (mise) and fetch dependencies
	mise install
	$(CARGO) fetch

.PHONY: clean
clean: ## remove build artifacts
	$(CARGO) clean
	rm -rf ./out ./dist ./firmware/target ./e2e/.pytest_cache ./e2e/__pycache__

.PHONY: clean-intermediates
clean-intermediates: ## remove debug and heavy build intermediates while keeping release binaries
	rm -rf target/debug \
		target/*/{deps,incremental,build,.fingerprint,examples} \
		target/*/*/{deps,incremental,build,.fingerprint,examples} \
		target/release/lib*.rlib target/release/*.d \
		./out ./e2e/.pytest_cache ./e2e/__pycache__

# the device, demo, console, map, upload, and reboot operations are now `sextant`
# subcommands (see `sextant --help`); they are no longer wrapped as make targets.

.PHONY: media
media: build ## capture deterministic 1280x800 simulator hero screenshot into docs/media/hero.png
	@mkdir -p docs/media
	@tmp_cfg="$$(mktemp -d)"; \
	trap 'rm -rf "$$tmp_cfg"' EXIT; \
	XDG_CONFIG_HOME="$$tmp_cfg" ./target/release/sextant init >/dev/null; \
	XDG_CONFIG_HOME="$$tmp_cfg" \
	LIBGL_ALWAYS_SOFTWARE=1 \
	SEXTANT_SCREENSHOT="$(CURDIR)/docs/media/hero.png" \
	SEXTANT_SELECTED=2 \
	xvfb-run -a -s "-screen 0 1280x800x24" \
		./target/release/sextant --device simulator --fake-layout prokit \
			--profiles multifunction-buttons connect --display
	@if command -v optipng >/dev/null 2>&1; then optipng -o2 -quiet docs/media/hero.png; fi
	@echo "media: docs/media/hero.png"

# --- assets ---

.PHONY: assets
assets: ## build device screen images (.raw) from png sources
	@for i in $(ASSET_INDICES); do \
		$(RUN) resource convert $(RESOURCES)/assets/$$i.png $(RESOURCES)/assets/$$i.raw; \
	done

# --- firmware (avr) ---

FIRMWARE_ELF := firmware/target/avr-none/release/sextant-firmware.elf

.PHONY: firmware
firmware: ## build the avr failsafe firmware image (nightly + avr target)
	cd firmware && cargo +nightly build --release
	@avr-size $(FIRMWARE_ELF)

.PHONY: firmware-hex
firmware-hex: firmware ## produce a flashable intel hex from the firmware elf
	avr-objcopy -O ihex -R .eeprom $(FIRMWARE_ELF) firmware/target/sextant-firmware.hex
	@echo "hex: firmware/target/sextant-firmware.hex"

.PHONY: firmware-test
firmware-test: ## run the host-testable never-brick decision logic
	$(CARGO) test -p sextant-failsafe

.PHONY: flash
flash: flash-reference-$(FIRMWARE_LATEST) ## flash the latest reference factory firmware

.PHONY: flash-ledopt
flash-ledopt: flash-reference-$(FIRMWARE_LEDOPT) ## flash the led-optimized reference firmware (1.3.1)

flash-reference-%: ## flash a specific reference firmware version via dfu-programmer
	dfu-programmer $(DFU_MCU) erase
	dfu-programmer $(DFU_MCU) flash $(RESOURCES)/firmware/firmware-$*.hex
	dfu-programmer $(DFU_MCU) launch
