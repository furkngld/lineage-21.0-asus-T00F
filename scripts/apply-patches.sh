#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Usage: $0 <path-to-lineage-21.0-root>"
    exit 1
fi

TREE="$(realpath "$1")"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

declare -A PATCH_MAP=(
    ["art"]="art.patch"
    ["bionic"]="bionic.patch"
    ["build/make"]="build-make.patch"
    ["external/conscrypt"]="external-conscrypt.patch"
    ["external/e2fsprogs"]="external-e2fsprogs.patch"
    ["external/libavc"]="external-libavc.patch"
    ["external/libhevc"]="external-libhevc.patch"
    ["external/skia"]="external-skia.patch"
    ["external/tinyalsa"]="external-tinyalsa.patch"
    ["frameworks/av"]="frameworks-av.patch"
    ["frameworks/base"]="frameworks-base.patch"
    ["frameworks/native"]="frameworks-native.patch"
    ["hardware/broadcom/wlan"]="hardware-broadcom-wlan.patch"
    ["hardware/interfaces"]="hardware-interfaces.patch"
    ["hardware/ril"]="hardware-ril.patch"
    ["lineage-sdk"]="lineage-sdk.patch"
    ["packages/apps/FMRadio"]="packages-apps-FMRadio.patch"
    ["packages/apps/Trebuchet"]="packages-apps-Trebuchet.patch"
    ["packages/modules/IntentResolver"]="packages-modules-IntentResolver.patch"
    ["packages/services/Mms"]="packages-services-Mms.patch"
    ["system/core"]="system-core.patch"
)

FAILED=0
APPLIED=0
for rel in $(printf '%s\n' "${!PATCH_MAP[@]}" | sort); do
    patch_file="$REPO_ROOT/patches/${PATCH_MAP[$rel]}"
    target="$TREE/$rel"
    if [ ! -f "$patch_file" ]; then
        echo "ERROR: patch file missing: $patch_file" >&2
        FAILED=1
        continue
    fi
    if [ ! -d "$target" ]; then
        echo "ERROR: target directory not found: $target" >&2
        FAILED=1
        continue
    fi
    if git -C "$target" apply --check "$patch_file" 2>/dev/null; then
        echo "APPLY: $rel <- ${PATCH_MAP[$rel]}"
        git -C "$target" apply "$patch_file"
        APPLIED=$((APPLIED + 1))
    elif git -C "$target" apply --reverse --check "$patch_file" 2>/dev/null; then
        echo "SKIP (already applied): $rel <- ${PATCH_MAP[$rel]}"
        APPLIED=$((APPLIED + 1))
    else
        echo "ERROR: ${PATCH_MAP[$rel]} failed to apply in $rel:" >&2
        git -C "$target" apply --check "$patch_file" || true
        FAILED=1
    fi
done

if [ "$FAILED" -ne 0 ]; then
    echo "ERROR: One or more patches failed to apply cleanly." >&2
    exit 1
fi

echo "All $APPLIED Android 14 / LineageOS-UL 21.0 patches applied cleanly."
