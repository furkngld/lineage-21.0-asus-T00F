#!/usr/bin/env python3
"""
Repacks targeted delta artifacts + optional boot.img onto a base DEXPREOPT=true
LineageOS 21.0 ROM ZIP, producing:
  1) A complete standalone flashable ROM ZIP (--out-zip)
  2) A tiny PBRP/TWRP flashable delta patch ZIP (--delta-zip)
"""

import argparse
import datetime
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

BLOCK_SIZE = 4096
SPARSE_MAGIC = 0xED26FF3A
CHUNK_TYPE_RAW = 0xCAC1
CHUNK_TYPE_FILL = 0xCAC2
CHUNK_TYPE_DONT_CARE = 0xCAC3
CHUNK_TYPE_CRC32 = 0xCAC4
MAX_SYSTEM_BYTES = 1310720000  # 1250 MiB (< 1259 MiB BOARD_SYSTEMIMAGE_PARTITION_SIZE)


def run(cmd: list[str], **kwargs) -> None:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kwargs)


def parse_ranges(range_str: str) -> list[tuple[int, int]]:
    nums = [int(x) for x in range_str.split(",")]
    count = nums[0]
    if count != len(nums) - 1 or count % 2 != 0:
        raise ValueError(f"Malformed range set: {range_str[:80]}")
    return [(nums[i], nums[i + 1]) for i in range(1, len(nums), 2)]


def format_ranges(ranges: list[tuple[int, int]]) -> str:
    # Merge adjacent ranges first
    merged: list[list[int]] = []
    for s, e in sorted(ranges):
        if s >= e:
            continue
        if merged and merged[-1][1] == s:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    nums: list[int] = [len(merged) * 2]
    for s, e in merged:
        nums.append(s)
        nums.append(e)
    return ",".join(str(n) for n in nums)


def sdat2img(transfer_list: Path, new_dat: Path, out_img: Path) -> None:
    lines = [l.strip() for l in transfer_list.read_text(encoding="utf-8").splitlines() if l.strip()]
    version = int(lines[0])
    if version < 1 or version > 4:
        raise ValueError(f"Unsupported transfer.list version: {version}")
    start_idx = 4 if version >= 3 else (2 if version == 1 else 3)

    commands: list[tuple[str, list[tuple[int, int]]]] = []
    max_block = 0
    for line in lines[start_idx:]:
        parts = line.split(" ", 1)
        cmd = parts[0]
        if cmd in ("erase", "new", "zero") and len(parts) == 2:
            r = parse_ranges(parts[1])
            for _, end in r:
                if end > max_block:
                    max_block = end
            commands.append((cmd, r))

    with open(out_img, "wb") as img_f, open(new_dat, "rb") as dat_f:
        for cmd, ranges in commands:
            if cmd == "new":
                for begin, end in ranges:
                    block_count = end - begin
                    img_f.seek(begin * BLOCK_SIZE)
                    remaining = block_count * BLOCK_SIZE
                    while remaining > 0:
                        chunk = dat_f.read(min(remaining, 1024 * 1024))
                        if not chunk:
                            raise EOFError("Unexpected EOF reading system.new.dat")
                        img_f.write(chunk)
                        remaining -= len(chunk)
        img_f.truncate(max_block * BLOCK_SIZE)


def img2sdat_v4(sparse_img: Path, out_transfer_list: Path, out_new_dat: Path) -> None:
    """Convert an Android sparse image (from img2simg) into OTA v4 transfer.list + new.dat."""
    new_ranges: list[tuple[int, int]] = []
    zero_ranges: list[tuple[int, int]] = []
    erase_ranges: list[tuple[int, int]] = []

    with open(sparse_img, "rb") as sf, open(out_new_dat, "wb") as df:
        hdr = sf.read(28)
        magic, major, minor, file_hdr_sz, chunk_hdr_sz, blk_sz, total_blks, total_chunks, _ = (
            struct.unpack("<IHHHHIIII", hdr)
        )
        if magic != SPARSE_MAGIC:
            raise ValueError(f"Not an Android sparse image (magic={hex(magic)})")
        if blk_sz != BLOCK_SIZE:
            raise ValueError(f"Unexpected sparse block size {blk_sz} != {BLOCK_SIZE}")
        if file_hdr_sz > 28:
            sf.seek(file_hdr_sz - 28, os.SEEK_CUR)

        cur_blk = 0
        for _ in range(total_chunks):
            ch = sf.read(12)
            chunk_type, _, chunk_sz, total_sz = struct.unpack("<HHII", ch)
            if chunk_hdr_sz > 12:
                sf.seek(chunk_hdr_sz - 12, os.SEEK_CUR)
            data_sz = total_sz - chunk_hdr_sz

            if chunk_type == CHUNK_TYPE_RAW:
                expected = chunk_sz * BLOCK_SIZE
                if data_sz != expected:
                    raise ValueError(f"RAW chunk size mismatch {data_sz} != {expected}")
                new_ranges.append((cur_blk, cur_blk + chunk_sz))
                remaining = data_sz
                while remaining > 0:
                    buf = sf.read(min(remaining, 1024 * 1024))
                    if not buf:
                        raise EOFError("Unexpected EOF in sparse RAW chunk")
                    df.write(buf)
                    remaining -= len(buf)
            elif chunk_type == CHUNK_TYPE_FILL:
                fill_bytes = sf.read(4)
                fill_val = struct.unpack("<I", fill_bytes)[0]
                if data_sz > 4:
                    sf.seek(data_sz - 4, os.SEEK_CUR)
                if fill_val == 0:
                    zero_ranges.append((cur_blk, cur_blk + chunk_sz))
                else:
                    new_ranges.append((cur_blk, cur_blk + chunk_sz))
                    block_data = fill_bytes * (BLOCK_SIZE // 4)
                    for _ in range(chunk_sz):
                        df.write(block_data)
            elif chunk_type == CHUNK_TYPE_DONT_CARE:
                if data_sz > 0:
                    sf.seek(data_sz, os.SEEK_CUR)
                erase_ranges.append((cur_blk, cur_blk + chunk_sz))
            elif chunk_type == CHUNK_TYPE_CRC32:
                if data_sz > 0:
                    sf.seek(data_sz, os.SEEK_CUR)
                continue
            else:
                raise ValueError(f"Unknown sparse chunk type {hex(chunk_type)}")
            cur_blk += chunk_sz

    total_new_blocks = sum(e - s for s, e in new_ranges)
    # Chunk large new ranges into <= 1024-block commands for recovery progress + memory safety
    cmd_lines = [
        "4",
        str(total_new_blocks),
        "0",
        "0",
    ]
    if erase_ranges:
        cmd_lines.append(f"erase {format_ranges(erase_ranges)}")

    batch: list[tuple[int, int]] = []
    batch_blocks = 0
    for s, e in new_ranges:
        pos = s
        while pos < e:
            take = min(e - pos, 1024 - batch_blocks)
            batch.append((pos, pos + take))
            batch_blocks += take
            pos += take
            if batch_blocks >= 1024:
                cmd_lines.append(f"new {format_ranges(batch)}")
                batch = []
                batch_blocks = 0
    if batch:
        cmd_lines.append(f"new {format_ranges(batch)}")

    if zero_ranges:
        cmd_lines.append(f"zero {format_ranges(zero_ranges)}")

    out_transfer_list.write_text("\n".join(cmd_lines) + "\n", encoding="utf-8")


def installed_to_sysroot_rel(inst_path: str) -> str | None:
    """Convert 'out/target/product/T00F/...' to a path relative to system.img root."""
    p = inst_path.replace("\\", "/")
    marker = "out/target/product/T00F/"
    if marker in p:
        p = p.split(marker, 1)[1]
    p = p.lstrip("/")
    if p.startswith("root/"):
        return p[len("root/"):]
    if p.startswith("system/"):
        return p
    if p.startswith("vendor/"):
        return "system/" + p
    if p.startswith("product/"):
        return "system/" + p
    if p.startswith("system_ext/"):
        return "system/" + p
    return None


def parse_prop_file(path: Path) -> dict[str, str]:
    props: dict[str, str] = {}
    if not path.is_file():
        return props
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        props[k.strip()] = v.strip()
    return props


def merge_props_into(target_prop_file: Path, updates: dict[str, str]) -> None:
    if not updates:
        return
    if target_prop_file.is_file():
        lines = target_prop_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    else:
        target_prop_file.parent.mkdir(parents=True, exist_ok=True)
        lines = []
    seen: set[str] = set()
    out_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in updates:
                out_lines.append(f"{k}={updates[k]}")
                seen.add(k)
                continue
        out_lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            out_lines.append(f"{k}={v}")
    target_prop_file.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def infer_mode_and_owner(rel_path: str) -> tuple[int, int, int]:
    """Return (uid, gid, mode) defaults for new Android system/vendor files."""
    if "/bin/" in f"/{rel_path}":
        return 0, 2000, 0o755
    if rel_path.endswith(".sh"):
        return 0, 2000, 0o755
    if rel_path.startswith("init.") and rel_path.endswith(".rc"):
        return 0, 0, 0o750
    return 0, 0, 0o644


def copy_into_mnt(src: Path, dst: Path, rel_path: str) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    saved_selinux = None
    saved_uid = None
    saved_gid = None
    saved_mode = None

    if dst.exists() or dst.is_symlink():
        st = os.lstat(dst)
        saved_uid, saved_gid, saved_mode = st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)
        try:
            saved_selinux = os.getxattr(dst, "security.selinux", follow_symlinks=False)
        except OSError:
            pass
        dst.unlink()
    else:
        # Borrow SELinux label from a sibling file in the same directory if available
        if dst.parent.is_dir():
            for sib in dst.parent.iterdir():
                if sib.is_file() and not sib.is_symlink():
                    try:
                        saved_selinux = os.getxattr(sib, "security.selinux", follow_symlinks=False)
                        break
                    except OSError:
                        pass
        saved_uid, saved_gid, saved_mode = infer_mode_and_owner(rel_path)

    if src.is_symlink():
        os.symlink(os.readlink(src), dst)
    else:
        shutil.copy2(src, dst)
        os.chmod(dst, saved_mode)
        os.chown(dst, saved_uid, saved_gid)

    if saved_selinux is not None:
        try:
            os.setxattr(dst, "security.selinux", saved_selinux, follow_symlinks=False)
        except OSError:
            pass


def build_delta_zip(
    delta_zip: Path,
    overlay_dir: Path,
    boot_img: Path | None,
    remove_paths: list[str],
    sys_prop_updates: dict[str, str],
    vnd_prop_updates: dict[str, str],
) -> None:
    """Create a tiny PBRP/TWRP flashable delta update ZIP."""
    lines = [
        "#!/sbin/sh",
        "OUTFD=$2",
        "ZIPFILE=$3",
        'ui_print() { echo "ui_print $1" >&"$OUTFD"; echo "ui_print" >&"$OUTFD"; }',
        'ui_print "========================================"',
        'ui_print " LineageOS 21.0 T00F/T00J Delta Patch"',
        'ui_print "========================================"',
        "TMP=/tmp/los21_delta",
        "rm -rf $TMP && mkdir -p $TMP",
        'unzip -o "$ZIPFILE" -d "$TMP" >/dev/null 2>&1',
    ]

    if boot_img is not None and boot_img.is_file():
        lines += [
            'ui_print "Flashing boot.img..."',
            'BOOT_DEV=""',
            'for p in /dev/block/by-name/boot /dev/block/platform/*/by-name/boot /dev/block/pci/*/by-name/boot; do',
            '  [ -e "$p" ] && BOOT_DEV="$p" && break',
            "done",
            'if [ -n "$BOOT_DEV" ]; then',
            '  dd if="$TMP/boot.img" of="$BOOT_DEV" bs=4096 || exit 1',
            "else",
            '  ui_print "ERROR: boot block device not found!"',
            "  exit 1",
            "fi",
        ]

    has_sys_changes = (
        any(overlay_dir.rglob("*"))
        or bool(remove_paths)
        or bool(sys_prop_updates)
        or bool(vnd_prop_updates)
    )
    if has_sys_changes:
        lines += [
            'ui_print "Mounting /system_root..."',
            "SYS_MNT=/system_root",
            'mount -o rw "$SYS_MNT" 2>/dev/null || mount -o remount,rw "$SYS_MNT" 2>/dev/null || true',
            'if [ ! -d "$SYS_MNT/system" ]; then',
            "  mkdir -p /tmp/sys_mnt",
            "  mount -t ext4 -o rw /dev/block/mmcblk0p9 /tmp/sys_mnt || exit 1",
            "  SYS_MNT=/tmp/sys_mnt",
            "fi",
        ]
        for rp in remove_paths:
            lines.append(f'rm -f "$SYS_MNT/{rp}"')
        if any(overlay_dir.rglob("*")):
            lines += [
                'ui_print "Applying updated system/vendor files..."',
                'cp -af "$TMP/overlay/." "$SYS_MNT/"',
            ]
            for f in sorted(overlay_dir.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(overlay_dir).as_posix()
                    uid, gid, mode = infer_mode_and_owner(rel)
                    lines.append(f'chmod {oct(mode)[2:]} "$SYS_MNT/{rel}" 2>/dev/null || true')
                    lines.append(f'chown {uid}:{gid} "$SYS_MNT/{rel}" 2>/dev/null || true')
        for prop_file, updates in (
            ("system/build.prop", sys_prop_updates),
            ("system/vendor/build.prop", vnd_prop_updates),
        ):
            for k, v in updates.items():
                esc_k = k.replace(".", "\\.")
                lines += [
                    f'if grep -q "^{esc_k}=" "$SYS_MNT/{prop_file}" 2>/dev/null; then',
                    f'  sed -i "s|^{esc_k}=.*|{k}={v}|" "$SYS_MNT/{prop_file}"',
                    "else",
                    f'  echo "{k}={v}" >> "$SYS_MNT/{prop_file}"',
                    "fi",
                ]
        lines += [
            "sync",
            'umount "$SYS_MNT" 2>/dev/null || true',
        ]

    lines += [
        "rm -rf $TMP",
        'ui_print "Delta patch applied cleanly!"',
        "exit 0",
    ]

    with zipfile.ZipFile(delta_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
        info.external_attr = 0o755 << 16
        zf.writestr(info, "\n".join(lines) + "\n")
        zf.writestr("META-INF/com/google/android/updater-script", "# Dummy\n")
        if boot_img is not None and boot_img.is_file():
            zf.write(boot_img, "boot.img")
        for f in sorted(overlay_dir.rglob("*")):
            if f.is_file():
                rel = f.relative_to(overlay_dir).as_posix()
                zf.write(f, f"overlay/{rel}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--repo-dir", required=True)
    ap.add_argument("--build-root", default="")
    ap.add_argument("--base-zip", required=True)
    ap.add_argument("--boot-img", default="")
    ap.add_argument("--out-zip", required=True)
    ap.add_argument("--delta-zip", default="")
    ap.add_argument("--img2simg", default="img2simg")
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    repo = Path(args.repo_dir).resolve()
    build_root = Path(args.build_root).resolve() if args.build_root else None
    base_zip = Path(args.base_zip).resolve()
    out_zip = Path(args.out_zip).resolve()
    boot_img = Path(args.boot_img).resolve() if args.boot_img else None
    if boot_img is not None and not boot_img.is_file():
        boot_img = None

    with tempfile.TemporaryDirectory(prefix="los21_repack_") as tmp:
        work = Path(tmp)
        overlay = work / "overlay"
        overlay.mkdir()

        # 1. Direct file copies from repo
        for src_rel, dst_rels in plan.get("direct_copies", {}).items():
            src = repo / src_rel
            if not src.is_file():
                raise FileNotFoundError(f"Direct copy source missing: {src}")
            for dst_rel in dst_rels:
                dst = overlay / dst_rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                print(f"[overlay direct] {src_rel} -> {dst_rel}")

        # 2. Collect built files from build_root + module-info.json
        remove_paths: list[str] = []
        module_info: dict = {}
        if build_root is not None:
            mi_path = build_root / "out/target/product/T00F/module-info.json"
            if mi_path.is_file():
                module_info = json.loads(mi_path.read_text(encoding="utf-8"))

            for p_rel in plan.get("collect_paths", []):
                src = build_root / p_rel
                if not src.is_file():
                    raise FileNotFoundError(f"Expected built file missing: {src}")
                dst_rel = installed_to_sysroot_rel(p_rel)
                if not dst_rel:
                    raise ValueError(f"Cannot map built path into system.img: {p_rel}")
                dst = overlay / dst_rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                print(f"[overlay path] {p_rel} -> {dst_rel}")

            for mod in plan.get("collect_modules", []):
                keys = [mod]
                if f"{mod}.rc" in module_info:
                    keys.append(f"{mod}.rc")
                if mod == "rild" and "rild.rc" in module_info:
                    keys.append("rild.rc")
                found_any = False
                for k in keys:
                    entry = module_info.get(k)
                    if not entry:
                        continue
                    for inst in entry.get("installed", []):
                        src = build_root / inst
                        dst_rel = installed_to_sysroot_rel(inst)
                        if not dst_rel or not src.exists():
                            continue
                        dst = overlay / dst_rel
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        if src.is_symlink():
                            if dst.exists() or dst.is_symlink():
                                dst.unlink()
                            os.symlink(os.readlink(src), dst)
                        else:
                            shutil.copy2(src, dst)
                        print(f"[overlay module {k}] {inst} -> {dst_rel}")
                        found_any = True
                if not found_any:
                    raise RuntimeError(f"Module '{mod}' produced no installed files in module-info.json")

            for mod in plan.get("remove_modules", []):
                keys = [mod]
                if f"{mod}.rc" in module_info:
                    keys.append(f"{mod}.rc")
                for k in keys:
                    entry = module_info.get(k)
                    if not entry:
                        continue
                    for inst in entry.get("installed", []):
                        dst_rel = installed_to_sysroot_rel(inst)
                        if dst_rel and dst_rel not in remove_paths:
                            remove_paths.append(dst_rel)
                            print(f"[remove module {k}] {dst_rel}")
                # Fallback for common HIDL service binary + rc if absent from module-info.json
                if mod == "android.hardware.bluetooth@1.1-service":
                    for fb in (
                        "system/vendor/bin/hw/android.hardware.bluetooth@1.1-service",
                        "system/vendor/etc/init/android.hardware.bluetooth@1.1-service.rc",
                    ):
                        if fb not in remove_paths:
                            remove_paths.append(fb)

        # 3. Prop updates
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        sys_prop_updates: dict[str, str] = {}
        if plan.get("merge_system_prop"):
            sys_prop_updates.update(parse_prop_file(repo / "device/asus/T00F/system.prop"))
        sys_prop_updates.update(plan.get("extra_system_props", {}))
        sys_prop_updates["ro.build.date"] = now_utc.strftime("%a %b %d %H:%M:%S UTC %Y")
        sys_prop_updates["ro.build.date.utc"] = str(int(now_utc.timestamp()))
        sys_prop_updates["ro.lineage.version"] = f"21.0-{now_utc.strftime('%Y%m%d')}-UNOFFICIAL-T00F"

        vnd_prop_updates: dict[str, str] = {}
        if plan.get("merge_vendor_prop"):
            vnd_prop_updates.update(parse_prop_file(repo / "device/asus/T00F/vendor.prop"))

        # 4. Build tiny flashable delta ZIP if requested
        if args.delta_zip:
            build_delta_zip(
                Path(args.delta_zip).resolve(),
                overlay,
                boot_img,
                remove_paths,
                sys_prop_updates,
                vnd_prop_updates,
            )
            print(f"Created delta patch ZIP: {args.delta_zip}")

        # 5. Repack full standalone ROM ZIP
        zip_dir = work / "zip"
        zip_dir.mkdir()
        with zipfile.ZipFile(base_zip, "r") as zf:
            zf.extractall(zip_dir)

        if boot_img is not None:
            shutil.copy2(boot_img, zip_dir / "boot.img")
            print("Replaced boot.img in full ROM ZIP")

        has_overlay = any(overlay.rglob("*"))
        need_system_edit = has_overlay or bool(remove_paths) or bool(vnd_prop_updates) or len(sys_prop_updates) > 0

        if need_system_edit:
            new_dat = work / "system.new.dat"
            sys_img = work / "system.img"
            run(["brotli", "-d", str(zip_dir / "system.new.dat.br"), "-o", str(new_dat)])
            sdat2img(zip_dir / "system.transfer.list", new_dat, sys_img)
            new_dat.unlink()

            with open(sys_img, "rb") as f:
                magic = f.read(4)
            is_squashfs = magic == b"hsqs"
            print(f"Detected system.img filesystem: {'squashfs' if is_squashfs else 'ext4'} (magic={magic!r})")

            mnt = work / "mnt"
            if is_squashfs:
                run(["unsquashfs", "-f", "-no-progress", "-d", str(mnt), str(sys_img)])
                sys_img.unlink()
                for rp in remove_paths:
                    target = mnt / rp
                    if target.exists() or target.is_symlink():
                        target.unlink()
                        print(f"[system.img rm] {rp}")

                for f in sorted(overlay.rglob("*")):
                    if f.is_file() or f.is_symlink():
                        rel = f.relative_to(overlay).as_posix()
                        copy_into_mnt(f, mnt / rel, rel)
                        print(f"[system.img put] {rel}")

                merge_props_into(mnt / "system/build.prop", sys_prop_updates)
                if vnd_prop_updates:
                    merge_props_into(mnt / "system/vendor/build.prop", vnd_prop_updates)

                run([
                    "mksquashfs", str(mnt), str(sys_img),
                    "-comp", "lz4", "-Xhc",
                    "-b", "131072",
                    "-xattrs",
                    "-noappend",
                    "-no-progress",
                ])
                shutil.rmtree(mnt)
                sz = sys_img.stat().st_size
                if sz > MAX_SYSTEM_BYTES:
                    raise RuntimeError(f"Repacked squashfs system.img too large: {sz} > {MAX_SYSTEM_BYTES}")
                aligned = ((sz + BLOCK_SIZE - 1) // BLOCK_SIZE) * BLOCK_SIZE
                if aligned != sz:
                    run(["truncate", "-s", str(aligned), str(sys_img)])
            else:
                orig_size = sys_img.stat().st_size
                target_size = min(orig_size + 32 * 1024 * 1024, MAX_SYSTEM_BYTES)
                target_size = (target_size // BLOCK_SIZE) * BLOCK_SIZE
                run(["truncate", "-s", str(target_size), str(sys_img)])
                subprocess.run(["e2fsck", "-fy", str(sys_img)], check=False)
                run(["resize2fs", str(sys_img)])

                mnt.mkdir()
                run(["mount", "-o", "loop", str(sys_img), str(mnt)])
                try:
                    for rp in remove_paths:
                        target = mnt / rp
                        if target.exists() or target.is_symlink():
                            target.unlink()
                            print(f"[system.img rm] {rp}")

                    for f in sorted(overlay.rglob("*")):
                        if f.is_file() or f.is_symlink():
                            rel = f.relative_to(overlay).as_posix()
                            copy_into_mnt(f, mnt / rel, rel)
                            print(f"[system.img put] {rel}")

                    merge_props_into(mnt / "system/build.prop", sys_prop_updates)
                    if vnd_prop_updates:
                        merge_props_into(mnt / "system/vendor/build.prop", vnd_prop_updates)
                finally:
                    run(["sync"])
                    run(["umount", str(mnt)])

                subprocess.run(["e2fsck", "-fy", str(sys_img)], check=False)
                run(["resize2fs", "-M", str(sys_img)])
                sz = sys_img.stat().st_size
                aligned = ((sz + BLOCK_SIZE - 1) // BLOCK_SIZE) * BLOCK_SIZE
                if aligned != sz:
                    run(["truncate", "-s", str(aligned), str(sys_img)])

            sparse_img = work / "system.sparse.img"
            run([args.img2simg, str(sys_img), str(sparse_img)])
            sys_img.unlink()

            img2sdat_v4(sparse_img, zip_dir / "system.transfer.list", new_dat)
            sparse_img.unlink()
            (zip_dir / "system.patch.dat").write_bytes(b"")
            run(["brotli", "-q", "6", "-f", str(new_dat), "-o", str(zip_dir / "system.new.dat.br")])
            new_dat.unlink()

        out_zip.parent.mkdir(parents=True, exist_ok=True)
        if out_zip.exists():
            out_zip.unlink()
        # Keep system.new.dat.br stored uncompressed (ZIP_STORED) just like AOSP OTA zips
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for f in sorted(zip_dir.rglob("*")):
                if f.is_file():
                    arc = f.relative_to(zip_dir).as_posix()
                    comp = zipfile.ZIP_STORED if arc.endswith((".br", ".img", ".dat")) else zipfile.ZIP_DEFLATED
                    zf.write(f, arc, compress_type=comp)
        print(f"Created repacked standalone ROM ZIP: {out_zip} ({out_zip.stat().st_size / (1024*1024):.1f} MiB)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
