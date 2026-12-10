#!/usr/bin/env bash
source "$(dirname "$0")/a51-common.sh"
"$PROJECT/scripts/build-kernel.sh" loopback
"$PROJECT/scripts/build-boot.sh" loopback
"$PROJECT/scripts/build-rootfs.sh"
"$PROJECT/scripts/build-kernel.sh" native
"$PROJECT/scripts/build-boot.sh" native
if [[ $BUILD_RECOVERY_IMAGE == yes ]]; then "$PROJECT/scripts/build-recovery.sh"; fi
"$PROJECT/scripts/checksums.sh"
