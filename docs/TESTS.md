# Validation performed for builder v1

## Passed in the preparation environment

- Handoff inspected directly; `configs/kernel-a51.config` is byte-identical to `linux-a51/.config` in the upload. All three exact source revisions are retained. The supplied loopback initramfs was inspected; the new test path differs intentionally and the early unauthenticated shell was removed.
- Bash syntax checks of every host and chroot script, POSIX shell syntax checks of both initramfs scripts, and Python AST parsing of the recovery tree builder.
- Static assertions for the supplied kernel configuration and preserved ZRAM/Droidloom overlays.
- Non-root fixture tests of the actual boot packaging script with synthetic Git trees and a stub repacker/uniLoader (no real kernel build). Verified all four archive member names and extracted payloads, checksums, refusal of an invalid username, refusal to overwrite the original loopback path, refusal of a mismatched Git revision, rejection of an oversized BOOT image, and the rendered loopback/native initramfs scripts with no unresolved template placeholders.

Run the fixture test yourself from the project root:

```bash
./tests/test-builders.sh
```

These are host script tests, not device validation. The real kernel, uniLoader, firmware blobs, rootfs tarball and static BusyBox were not included in the handoff, and the preparation environment has no working ARM ALARM pacman chroot. Therefore compilation, current package resolution, `mkfs.ext4 -d`, recovery ELF copying/runtime checks, package postinstall scripts, actual boot image fit, SDDM/PAM, KWin, Droidloom, Wi-Fi, USB and native boot have not been executed here. The recovery builder itself runs ARM64 command smoke tests on the user's host before packing. Package list and repo configuration were checked against public documentation; optional packages are checked in the real target pacman repository by the builder.

## Intentional scope / remaining work

- No kernel driver changes, no actual GPT writes, no automatic flashing, no firmware extraction from stock AP, and no changes to current working phone installation.
- The exact local kernel revision may not be reachable from a public Git clone because git-am created local commits; the builder requires the existing source trees from the handoff. A clean checkout/reconstruction script is future work.
- AArch64 guest pacman sandbox is bypassed only during the build by default, not on the target device. Official repo signature settings are unchanged. Droidloom alone has an unsigned repository. Running package hooks as root inside chroot is not isolated from the host.
- The recovery variant is experimental and uses the same boot wrapper as normal BOOT; RECOVERY-specific compatibility and size are not known until building and physical testing. It must first be tested through BOOT (if it fits), retaining original TWRP and rollback archives.
- SDDM chosen in place of earlier tentative greetd, autologin is configurable and first session applies scale using kscreen-doctor. The touch keyboard on the SDDM greeter is unverified; default autologin is intended to avoid dependence on it.
- Userland is built and provisioned reproducibly as a procedure, but rolling package versions are not pinned to an immutable repository snapshot. Device-specific pacman packages, kernel update hooks, installer and destructive GPT conversion are future work. No instructions to change partition geometry are executable in this release.
