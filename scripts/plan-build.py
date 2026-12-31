#!/usr/bin/env python3
"""
Automatic smart build planner for LineageOS 21.0 ASUS Zenfone 5 (T00F/T00J).

Inspects git diff between the latest DEXPREOPT=true base release and HEAD,
then picks the fastest safe build mode:
  - "fast"  (~2-6 min, NO repo sync): only kernel and/or direct config/prop files
  - "delta" (~20-30 min, targeted mka): small native HAL/lib/manifest/package changes
  - "full"  (~3.5 hr, mka bacon): framework/ART/overlay/sepolicy/BoardConfig/wide changes
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

IGNORED_PREFIXES = (
    ".github/",
)
IGNORED_EXACT = {
    "README.md",
    "Porting.md",
    "scripts/plan-build.py",
    "scripts/repack-delta-rom.py",
}

# Exact direct file copies (repo_rel_path -> list of paths relative to system.img root)
DIRECT_COPIES = {
    "device/asus/T00F/configs/wpa_supplicant.conf": [
        "system/vendor/etc/wifi/wpa_supplicant.conf",
        "system/etc/wifi/wpa_supplicant.conf",
    ],
    "device/asus/T00F/configs/wpa_supplicant_overlay.conf": [
        "system/vendor/etc/wifi/wpa_supplicant_overlay.conf",
    ],
    "device/asus/T00F/bluetooth/bt_vendor.conf": [
        "system/etc/bluetooth/bt_vendor.conf",
    ],
    "device/asus/T00F/rootdir/etc/ueventd.redhookbay.rc": [
        "ueventd.redhookbay.rc",
        "system/vendor/etc/ueventd.rc",
    ],
    "device/asus/T00F/audio/route_criteria.conf": [
        "system/etc/route_criteria.conf",
    ],
}

# Prefix -> list of mka targets (and module-info names to collect)
DIR_TO_TARGETS = {
    "device/asus/T00F/power/": ["power.redhookbay"],
    "device/asus/T00F/sensors/": ["sensors.redhookbay"],
    "device/asus/T00F/camera/": ["camera.redhookbay"],
    "device/asus/T00F/liblights/": ["lights.redhookbay"],
    "device/asus/T00F/libshims/": [
        "libshim_mmgr",
        "libshim_gps",
        "libshim_sensors",
        "libshim_tcs",
        "libshim_audio",
        "libshim_camera",
        "libshim_camera_parameters",
    ],
    "device/asus/T00F/bspcapability/": ["bspcapability"],
    "device/asus/T00F/overlay/frameworks/base/packages/SystemUI/": ["SystemUI"],
}

# Individual patch file -> list of mka targets (module names or out/ paths)
PATCH_TO_TARGETS = {
    "patches/system-libhidl.patch": [
        "out/target/product/T00F/system/lib/libhidlbase.so",
        "out/target/product/T00F/system/vendor/lib/libhidlbase.so",
    ],
    "patches/hardware-ril.patch": [
        "rild",
        "libril",
        "out/target/product/T00F/system/vendor/etc/init/rild.rc",
    ],
    "patches/hardware-interfaces.patch": [
        "android.hardware.bluetooth@1.0-impl",
        "android.hardware.bluetooth@1.1-service",
        "android.hardware.graphics.composer@2.1-service",
        "android.hardware.graphics.mapper@2.0-impl-2.1",
        "android.hardware.usb@1.0-service",
        "camera.device@1.0-impl",
    ],
    "patches/frameworks-native.patch": ["surfaceflinger", "libui", "libgui"],
    "patches/frameworks-av.patch": [
        "libcodec2_vndk",
        "libcameraservice",
        "libcamera_client",
        "out/target/product/T00F/system/apex/com.android.media.swcodec.apex",
    ],
    "patches/packages-apps-Trebuchet.patch": ["TrebuchetQuickStep"],
    "patches/system-core.patch": ["init", "bootimage"],
}

# Rootdir scripts installed to /system/bin/<name>
ROOTDIR_BIN_SCRIPTS = {
    "config_init.sh",
    "init.class_main.sh",
    "gps_lto.sh",
    "gps_daemon.sh",
}

MAX_DELTA_TARGETS = 18


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
        stderr=subprocess.DEVNULL,
    )


def parse_apply_patches_diff(repo: Path, base_sha: str) -> tuple[bool, list[str], str]:
    """Allow apply-patches.sh edits only when they purely add/remove mapped delta PATCH_MAP entries."""
    diff = git(repo, "diff", "-U0", f"{base_sha}..HEAD", "--", "scripts/apply-patches.sh")
    targets: list[str] = []
    patch_entry_re = re.compile(r'^\s*\["[^"]+"\]="([^"]+\.patch)"\s*$')
    for line in diff.splitlines():
        if line.startswith(("+++", "---", "@@", "diff ", "index ")):
            continue
        if not line or line[0] not in "+-":
            continue
        body = line[1:].strip()
        if not body or body.startswith("#"):
            continue
        m = patch_entry_re.match(body)
        if not m:
            return False, [], f"non-PATCH_MAP change in scripts/apply-patches.sh: {body}"
        patch_rel = f"patches/{m.group(1)}"
        if patch_rel not in PATCH_TO_TARGETS:
            return False, [], f"unmapped patch in scripts/apply-patches.sh: {patch_rel}"
        targets.extend(PATCH_TO_TARGETS[patch_rel])
    return True, targets, ""


def parse_device_mk_diff(repo: Path, base_sha: str) -> tuple[bool, list[str], list[str], dict[str, str], str]:
    """
    Allow device.mk edits only when every changed non-comment line is either:
      - a simple PRODUCT_PACKAGES entry (added -> build, removed -> remove), or
      - a simple PRODUCT_PROPERTY_OVERRIDES key=value assignment.
    """
    diff = git(repo, "diff", "-U3", f"{base_sha}..HEAD", "--", "device/asus/T00F/device.mk")
    added_pkgs: list[str] = []
    removed_pkgs: list[str] = []
    prop_updates: dict[str, str] = {}

    pkg_re = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@+-]*\s*\\?$")
    prop_re = re.compile(r"^([A-Za-z0-9_.-]+)\s*=\s*([^\s\\][^\\]*?)\s*\\?$")

    in_packages = False
    in_props = False
    in_copy = False

    for line in diff.splitlines():
        if line.startswith(("+++", "---", "@@", "diff ", "index ")):
            if line.startswith("@@"):
                in_packages = False
                in_props = False
                in_copy = False
            continue
        prefix = line[0] if line else " "
        raw = line[1:] if line else ""
        stripped = raw.strip()

        if prefix == " ":
            if "PRODUCT_PACKAGES" in stripped and "+=" in stripped:
                in_packages = True
                in_props = False
                in_copy = False
            elif "PRODUCT_PROPERTY_OVERRIDES" in stripped and "+=" in stripped:
                in_props = True
                in_packages = False
                in_copy = False
            elif "PRODUCT_COPY_FILES" in stripped and "+=" in stripped:
                in_copy = True
                in_packages = False
                in_props = False
            elif stripped == "" or stripped.startswith(("PRODUCT_", "TARGET_", "BOARD_", "$(call")):
                if "PRODUCT_PACKAGES" not in stripped:
                    in_packages = False
                if "PRODUCT_PROPERTY_OVERRIDES" not in stripped:
                    in_props = False
                if "PRODUCT_COPY_FILES" not in stripped:
                    in_copy = False
            continue

        # Added or removed line
        if not stripped or stripped.startswith("#"):
            continue
        if in_packages and pkg_re.match(stripped):
            mod = stripped.rstrip("\\").strip()
            if prefix == "+":
                added_pkgs.append(mod)
            else:
                removed_pkgs.append(mod)
            continue
        if in_props and prop_re.match(stripped):
            m = prop_re.match(stripped)
            if prefix == "+":
                prop_updates[m.group(1)] = m.group(2).strip()
            continue
        if in_copy and ":" in stripped:
            src_rel = stripped.rstrip("\\").strip().split(":", 1)[0].strip()
            if src_rel in DIRECT_COPIES:
                continue

        return False, [], [], {}, f"complex device.mk change requires full build: {stripped}"

    # Don't remove a package that was also re-added (e.g. trailing backslash edit)
    added_set = set(added_pkgs)
    removed_set = set(removed_pkgs)
    net_added = sorted(added_set - removed_set)
    net_removed = sorted(removed_set - added_set)
    return True, net_added, net_removed, prop_updates, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-dir", default=".")
    ap.add_argument("--base-sha", default="")
    ap.add_argument("--base-tag", default="")
    ap.add_argument("--requested-mode", default="auto", choices=["auto", "full", "delta", "fast"])
    ap.add_argument("--manual-targets", default="")
    ap.add_argument("--output-json", default="")
    args = ap.parse_args()

    repo = Path(args.repo_dir).resolve()

    def emit(plan: dict) -> int:
        text = json.dumps(plan, indent=2)
        if args.output_json:
            Path(args.output_json).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0

    if args.requested_mode == "full":
        return emit({"mode": "full", "reason": "manual full build requested"})

    if not args.base_sha or not args.base_tag:
        return emit({"mode": "full", "reason": "no prior DEXPREOPT=true full release found"})

    # Verify base_sha exists in git history and is an ancestor of HEAD
    try:
        git(repo, "merge-base", "--is-ancestor", args.base_sha, "HEAD")
    except subprocess.CalledProcessError:
        return emit({
            "mode": "full",
            "reason": f"base commit {args.base_sha[:8]} is not an ancestor of HEAD",
        })

    if args.requested_mode == "delta" and args.manual_targets.strip():
        targets = args.manual_targets.strip().split()
        return emit({
            "mode": "delta",
            "reason": "manual delta targets requested",
            "base_tag": args.base_tag,
            "base_sha": args.base_sha,
            "needs_kernel": "bootimage" in targets,
            "mka_targets": targets,
            "collect_modules": [t for t in targets if t != "bootimage" and not t.startswith("out/")],
            "collect_paths": [t for t in targets if t.startswith("out/")],
            "remove_modules": [],
            "direct_copies": {},
            "merge_system_prop": False,
            "merge_vendor_prop": False,
            "extra_system_props": {},
            "changed_files": [],
        })

    changed_raw = git(repo, "diff", "--name-only", f"{args.base_sha}..HEAD").splitlines()
    changed = [f.strip() for f in changed_raw if f.strip()]

    effective_changed = []
    for f in changed:
        if f in IGNORED_EXACT or f.startswith(IGNORED_PREFIXES) or f.endswith(".md"):
            continue
        effective_changed.append(f)

    if not effective_changed:
        return emit({
            "mode": "fast",
            "reason": "only CI/docs changed since base release",
            "base_tag": args.base_tag,
            "base_sha": args.base_sha,
            "needs_kernel": False,
            "mka_targets": [],
            "collect_modules": [],
            "collect_paths": [],
            "remove_modules": [],
            "direct_copies": {},
            "merge_system_prop": False,
            "merge_vendor_prop": False,
            "extra_system_props": {},
            "changed_files": [],
        })

    needs_kernel = False
    mka_targets: set[str] = set()
    collect_modules: set[str] = set()
    collect_paths: set[str] = set()
    remove_modules: set[str] = set()
    direct_copies: dict[str, list[str]] = {}
    merge_system_prop = False
    merge_vendor_prop = False
    extra_system_props: dict[str, str] = {}

    for f in effective_changed:
        if f.startswith("kernel/asus/T00F/"):
            needs_kernel = True
            continue

        if f == "device/asus/T00F/system.prop":
            merge_system_prop = True
            continue

        if f == "device/asus/T00F/vendor.prop":
            merge_vendor_prop = True
            continue

        if f in DIRECT_COPIES:
            direct_copies[f] = DIRECT_COPIES[f]
            continue

        if f.startswith("device/asus/T00F/rootdir/etc/"):
            base = os.path.basename(f)
            if base == "init.recovery.redhookbay.rc":
                # Recovery-only; ignored for ROM system/boot
                continue
            if base == "fstab.redhookbay":
                # Lives in both root and boot ramdisk -> needs bootimage
                needs_kernel = True
                mka_targets.add("bootimage")
                direct_copies[f] = ["fstab.redhookbay"]
                continue
            if base.startswith("init.") and base.endswith(".rc"):
                direct_copies[f] = [base]
                continue
            if base in ROOTDIR_BIN_SCRIPTS:
                direct_copies[f] = [f"system/bin/{base}"]
                continue
            return emit({"mode": "full", "reason": f"unmapped rootdir file: {f}", "changed_files": effective_changed})

        if f == "device/asus/T00F/manifest.xml":
            p = "out/target/product/T00F/system/vendor/etc/vintf/manifest.xml"
            mka_targets.add(p)
            collect_paths.add(p)
            continue

        if f == "device/asus/T00F/compatibility_matrix.xml":
            p = "out/target/product/T00F/system/vendor/etc/vintf/compatibility_matrix.xml"
            mka_targets.add(p)
            collect_paths.add(p)
            continue

        matched_dir = False
        for prefix, targets in DIR_TO_TARGETS.items():
            if f.startswith(prefix):
                for t in targets:
                    mka_targets.add(t)
                    collect_modules.add(t)
                matched_dir = True
                break
        if matched_dir:
            continue

        if f in PATCH_TO_TARGETS:
            for t in PATCH_TO_TARGETS[f]:
                mka_targets.add(t)
                if t == "bootimage":
                    needs_kernel = True
                elif t.startswith("out/"):
                    collect_paths.add(t)
                else:
                    collect_modules.add(t)
            continue

        if f == "scripts/apply-patches.sh":
            ok, targets, reason = parse_apply_patches_diff(repo, args.base_sha)
            if not ok:
                return emit({"mode": "full", "reason": reason, "changed_files": effective_changed})
            for t in targets:
                mka_targets.add(t)
                if t == "bootimage":
                    needs_kernel = True
                elif t.startswith("out/"):
                    collect_paths.add(t)
                else:
                    collect_modules.add(t)
            continue

        if f == "device/asus/T00F/device.mk":
            ok, added, removed, props, reason = parse_device_mk_diff(repo, args.base_sha)
            if not ok:
                return emit({"mode": "full", "reason": reason, "changed_files": effective_changed})
            for mod in added:
                mka_targets.add(mod)
                collect_modules.add(mod)
            for mod in removed:
                remove_modules.add(mod)
            extra_system_props.update(props)
            continue

        return emit({
            "mode": "full",
            "reason": f"wide-impact or unmapped file changed: {f}",
            "changed_files": effective_changed,
        })

    if needs_kernel and (mka_targets or remove_modules):
        mka_targets.add("bootimage")

    if len(mka_targets) > MAX_DELTA_TARGETS:
        return emit({
            "mode": "full",
            "reason": f"too many delta targets ({len(mka_targets)} > {MAX_DELTA_TARGETS})",
            "changed_files": effective_changed,
        })

    if not mka_targets and not remove_modules:
        mode = "fast"
        reason = "kernel and/or direct config/prop changes only (no repo sync needed)"
    else:
        mode = "delta"
        reason = f"targeted delta build ({len(mka_targets)} mka targets, {len(remove_modules)} removals)"

    if args.requested_mode == "fast" and mode != "fast":
        return emit({"mode": "full", "reason": f"requested fast mode but {reason}", "changed_files": effective_changed})

    return emit({
        "mode": mode,
        "reason": reason,
        "base_tag": args.base_tag,
        "base_sha": args.base_sha,
        "needs_kernel": needs_kernel,
        "mka_targets": sorted(mka_targets),
        "collect_modules": sorted(collect_modules),
        "collect_paths": sorted(collect_paths),
        "remove_modules": sorted(remove_modules),
        "direct_copies": direct_copies,
        "merge_system_prop": merge_system_prop,
        "merge_vendor_prop": merge_vendor_prop,
        "extra_system_props": extra_system_props,
        "changed_files": effective_changed,
    })


if __name__ == "__main__":
    sys.exit(main())
