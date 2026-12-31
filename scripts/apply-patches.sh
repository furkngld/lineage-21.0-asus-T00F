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
    ["packages/modules/Connectivity"]="packages-modules-Connectivity.patch"
    ["packages/modules/IntentResolver"]="packages-modules-IntentResolver.patch"
    ["packages/services/Mms"]="packages-services-Mms.patch"
    ["system/core"]="system-core.patch"
    ["system/libhidl"]="system-libhidl.patch"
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

# Atom Z2560 (Saltwell) supports up to SSSE3 only (no SSE4.1/SSE4.2/POPCNT).
# Strip SSE4/POPCNT flags from ART and Soong x86 defaults so APEXes (com.android.art)
# do not emit SIGILL instructions like pextrb in libartbase.so / libart.so.
python3 - "$TREE" << 'PYEOF'
import pathlib, re, sys

tree = pathlib.Path(sys.argv[1])
targets = []
art_build = tree / "art" / "build"
if art_build.is_dir():
    for ext in ("*.bp", "*.go", "*.mk"):
        targets.extend(art_build.rglob(ext))
x86_dev = tree / "build" / "soong" / "cc" / "config" / "x86_device.go"
if x86_dev.is_file():
    targets.append(x86_dev)

pat = re.compile(r'"-m(?:sse4\.1|sse4\.2|sse4a|sse4|popcnt)"\s*,?\s*')
changed = 0
for p in targets:
    orig = p.read_text(encoding="utf-8", errors="ignore")
    # In Go maps/slices or Blueprint lists, drop the SSE4/POPCNT flag literals
    new = pat.sub("", orig)
    # Also replace -march=silvermont with -march=atom if present
    new = new.replace('"-march=silvermont"', '"-march=atom"')
    if new != orig:
        p.write_text(new, encoding="utf-8")
        print(f"STRIP-SSE4: {p.relative_to(tree)}")
        changed += 1
print(f"SSE4/POPCNT sanitizer updated {changed} file(s).")

# Linux 3.10.107 lacks memfd_create (ENOSYS). Make PostForkChildAction non-fatal
# when private_region_.Initialize fails instead of aborting system_server/apps.
jcc = tree / "art" / "runtime" / "jit" / "jit_code_cache.cc"
if jcc.is_file():
    jsrc = jcc.read_text(encoding="utf-8", errors="ignore")
    jpat = re.compile(
        r'LOG\(FATAL\)\s*<<\s*"Could not create private region after zygote fork:\s*"\s*<<\s*[^;]+;'
    )
    if jpat.search(jsrc):
        jnew = jpat.sub(
            lambda m: "{ " + m.group(0).replace("LOG(FATAL)", "LOG(WARNING)", 1) + " return; }",
            jsrc,
        )
        jcc.write_text(jnew, encoding="utf-8")
        print("PATCH-JIT: art/runtime/jit/jit_code_cache.cc (non-fatal memfd fallback)")
    elif 'LOG(WARNING) << "Could not create private region after zygote fork:' in jsrc:
        print("SKIP-JIT: art/runtime/jit/jit_code_cache.cc already patched")
    else:
        print("ERROR: Could not find expected LOG(FATAL) in jit_code_cache.cc", file=sys.stderr)
        sys.exit(1)
PYEOF

echo "All $APPLIED Android 14 / LineageOS-UL 21.0 patches applied cleanly."
