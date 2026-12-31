#!/usr/bin/env bash
# Compile a kernel-free TWRP ramdisk. No physical device is accessed.
set -eo pipefail
PORT=$(cd "$(dirname "$0")/.." && pwd)
ROOT=$(realpath "${1:?Android source root is required}")
cd "$ROOT"
test -f build/envsetup.sh
test "$(git -C bootable/recovery rev-parse HEAD)" = 426b747737e7ce9e9e17da5b4d2ba883f296aec7
if [[ -e device/xiaomi/zizhan ]]; then
    echo 'A dedicated source tree without an existing zizhan target is required.' >&2
    exit 1
fi
mkdir -p device/xiaomi
cp -a "$PORT/device/xiaomi/zizhan" device/xiaomi/
for patch in "$PORT"/patches/*.patch; do
    git -C bootable/recovery apply --check "$patch"
    git -C bootable/recovery apply "$patch"
done
export ALLOW_MISSING_DEPENDENCIES=true
export BUILD_USERNAME=builder BUILD_HOSTNAME=zizhan
export OUT_DIR=out
unset ANDROID_ROOT
source build/envsetup.sh
lunch twrp_zizhan-ap2a-user
NINJA_ARGS="-k 16" m -j4 recoveryimage
test -s out/target/product/zizhan/recovery.img
sha256sum out/target/product/zizhan/recovery.img
