#!/usr/bin/env python3
"""static checks on .github/workflows/release.yml and release plumbing."""

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github/workflows/release.yml"
RELEASE_NOTES = REPO_ROOT / ".github/release-notes.md"
MAKEFILE = REPO_ROOT / "Makefile"
CARGO_TOML = REPO_ROOT / "Cargo.toml"
BUMP_SCRIPT = REPO_ROOT / "scripts/bump.py"

SHA_USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
FULL_SHA = re.compile(r"^[^@]+@[0-9a-f]{40}$")
BAD_TAG_GLOB = re.compile(r"v\[0-9\]\+")
LOCAL_PATH = re.compile(r"(/home/|/Users/)")


class ReleaseWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.makefile = MAKEFILE.read_text(encoding="utf-8")
        cls.cargo_toml = CARGO_TOML.read_text(encoding="utf-8")

    def test_exists_and_ascii(self):
        self.assertTrue(WORKFLOW.is_file())
        self.assertTrue(self.text.isascii(), "workflow must be ASCII only")

    def test_tag_glob_and_strict_regex_check(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertIsNone(
            BAD_TAG_GLOB.search(top),
            "github actions tag filters use glob syntax, not regex '+'",
        )
        self.assertIn("v[0-9]*.[0-9]*.[0-9]*", top)
        self.assertIn(r"^v[0-9]+\.[0-9]+\.[0-9]+$", self.text)

    def test_actions_pinned_to_full_sha(self):
        uses = [
            m.group(1)
            for line in self.text.splitlines()
            if (m := SHA_USES.match(line))
        ]
        self.assertTrue(uses, "expected at least one uses: step")
        for ref in uses:
            self.assertRegex(ref, FULL_SHA, f"action not pinned to 40-char sha: {ref}")

    def test_concurrency_and_least_privilege(self):
        self.assertIn("cancel-in-progress: false", self.text)
        # top-level permissions must be read-only (write belongs only on publish)
        top = self.text.split("\njobs:", 1)[0]
        self.assertIn("contents: read", top)
        self.assertNotIn("contents: write", top)

    def test_no_workflow_level_secrets(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertNotIn(
            "secrets.", top, "scope secrets to individual steps, not workflow env"
        )

    def test_mise_scoped_install(self):
        if "jdx/mise-action" in self.text:
            self.assertIn('MISE_AUTO_INSTALL: "0"', self.text)
            self.assertIn("install_args:", self.text)

    def test_uses_gh_release_and_checksums(self):
        self.assertNotIn("softprops/action-gh-release", self.text)
        self.assertIn("gh release create", self.text)
        self.assertIn("SHA256SUMS", self.text)

    def test_cargo_build_locked_and_remapped(self):
        # build flags may live in the workflow or in the forge-portable Makefile
        # target that the workflow invokes.
        combined = self.text + "\n" + self.makefile
        if "cargo build" in self.text:
            self.assertIn("--locked", self.text)
            self.assertIn("--remap-path-prefix", self.text)
        else:
            self.assertIn("--locked", combined)
            self.assertIn("--remap-path-prefix", combined)

    def test_no_local_paths(self):
        self.assertIsNone(LOCAL_PATH.search(self.text))
        self.assertIsNone(LOCAL_PATH.search(self.makefile))

    def test_release_profile_strips_symbols(self):
        profile = self.cargo_toml.split("[profile.release]", 1)[-1]
        self.assertIn("strip = true", profile)

    def test_manifest_version_matches_tag(self):
        self.assertIn(
            "GITHUB_REF_NAME#v",
            self.text,
            "check job must verify manifest version == tag",
        )

    def test_no_build_rs_version_override(self):
        build_rs = REPO_ROOT / "crates/sextant-cli/build.rs"
        self.assertFalse(
            build_rs.exists(),
            "use CARGO_PKG_VERSION instead of a build.rs git-describe override",
        )

    def test_make_bump_target(self):
        self.assertIn("\nbump:", self.makefile)
        self.assertIn("LEVEL ?= minor", self.makefile)
        bump_text = BUMP_SCRIPT.read_text(encoding="utf-8")
        self.assertTrue(bump_text.isascii(), "bump script must be ASCII only")
        self.assertNotIn("cargo metadata", bump_text)
        self.assertNotIn("cargo update", bump_text)

    def test_bump_patches_cargo_lock_with_empty_cargo_home(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            tempfile.TemporaryDirectory() as empty_cargo_home,
        ):
            t = pathlib.Path(tmp)
            shutil.copy2(REPO_ROOT / "Cargo.toml", t / "Cargo.toml")
            shutil.copy2(REPO_ROOT / "Cargo.lock", t / "Cargo.lock")
            for member_toml in (REPO_ROOT / "crates").glob("*/Cargo.toml"):
                dest = t / member_toml.relative_to(REPO_ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(member_toml, dest)

            env = {**os.environ, "CARGO_HOME": empty_cargo_home}
            subprocess.run(
                [sys.executable, str(BUMP_SCRIPT), "--root", str(t), "--version", "9.9.9"],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )

            before = tomllib.loads((REPO_ROOT / "Cargo.lock").read_text("utf-8"))["package"]
            after = tomllib.loads((t / "Cargo.lock").read_text("utf-8"))["package"]
            local_pkgs = [p for p in after if "source" not in p]
            self.assertEqual(len(local_pkgs), 6)
            for pkg in local_pkgs:
                self.assertEqual(pkg["version"], "9.9.9", pkg["name"])
            # every third-party package (with source =) stays bit-for-bit unchanged.
            before_ext = [(p["name"], p["version"]) for p in before if "source" in p]
            after_ext = [(p["name"], p["version"]) for p in after if "source" in p]
            self.assertEqual(before_ext, after_ext)

    def test_bump_script_semantics(self):
        cases = [
            ([], "0.9.6", "0.10.0"),
            (["--level", "patch"], "0.1.0", "0.1.1"),
            (["--level", "major"], "0.9.6", "1.0.0"),
            (["--version", "v1.2.3"], "0.1.0", "1.2.3"),
        ]
        for extra_args, start, expected in cases:
            with tempfile.TemporaryDirectory() as tmp:
                manifest = pathlib.Path(tmp) / "Cargo.toml"
                manifest.write_text(
                    f'[workspace.package]\nversion = "{start}"\n', encoding="utf-8"
                )
                proc = subprocess.run(
                    [sys.executable, str(BUMP_SCRIPT), "--root", tmp, *extra_args],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertIn(f'version = "{expected}"', manifest.read_text("utf-8"))
                self.assertIn(f'git commit -am "release v{expected}"', proc.stdout)
                self.assertIn(f"git tag v{expected}", proc.stdout)

    def test_release_notes_template(self):
        self.assertTrue(RELEASE_NOTES.is_file(), ".github/release-notes.md must exist")
        notes = RELEASE_NOTES.read_text(encoding="utf-8")
        self.assertTrue(notes.isascii(), "release notes must be ASCII only")
        self.assertIsNone(LOCAL_PATH.search(notes))
        self.assertIn("## install", notes)
        self.assertIn("reap install github.com/khimaros/sextant", notes)
        self.assertIn("SHA256SUMS", notes)
        self.assertIn("## quick start", notes)

    def test_publish_uses_release_notes(self):
        publish = self.text.split("\n  publish:\n", 1)[1]
        self.assertIn("actions/checkout@", publish)
        self.assertIn(".github/release-notes.md", publish)
        self.assertIn("--notes", publish)
        self.assertIn("--generate-notes", publish)

    def test_reap_compatible_linux_tarballs(self):
        self.assertIn("x86_64-unknown-linux-musl", self.text)
        self.assertIn("aarch64-unknown-linux-musl", self.text)
        self.assertIn("sextant-$(DIST_TAG)-$(DIST_TARGET)", self.makefile)
        self.assertIn(".tar.gz", self.makefile)

    def test_make_build_retains_release_binary(self):
        build_block = self.makefile.split("\nbuild:", 1)[1].split("\n", 2)[1]
        self.assertIn("--release", build_block)
        clean_block = self.makefile.split("\nclean-intermediates:", 1)[1].split(
            "\n#", 1
        )[0]
        self.assertIn("target/debug", clean_block)
        self.assertIn(".fingerprint", clean_block)

    def test_makefile_explicit_prerequisites_and_mise_pins(self):
        self.assertIn("\nprecommit: lint build test", self.makefile)
        self.assertIn("\nrelease: dist dist-checksums", self.makefile)
        self.assertIn("\ntest-e2e: build", self.makefile)
        mise = (REPO_ROOT / "mise.toml").read_text(encoding="utf-8")
        self.assertTrue(mise.isascii())
        self.assertNotIn('"latest"', mise, "pin explicit tool versions in mise.toml")
        tools = tomllib.loads(mise).get("tools", {})
        for tool in ("rust", "python", "uv"):
            self.assertIn(tool, tools)


if __name__ == "__main__":
    unittest.main()
