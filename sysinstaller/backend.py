#!/usr/bin/env python3
import os
import re
import glob
import json
import shutil
import subprocess
import time


class InstallError(Exception):
    pass


DEFAULT_PATH = "/usr/local/sbin:/usr/sbin:/sbin:/usr/local/bin:/usr/bin:/bin"

SUPPORTED_FILESYSTEMS = {
    "ext4": {
        "label": "ext4 (Recommended)",
        "mkfs": ["mkfs.ext4", "-F"],
        "label_flag": ["-L"],
        "fstab_opts": "errors=remount-ro",
    },
    "btrfs": {
        "label": "Btrfs",
        "mkfs": ["mkfs.btrfs", "-f"],
        "label_flag": ["-L"],
        "fstab_opts": "defaults",
    },
    "xfs": {
        "label": "XFS",
        "mkfs": ["mkfs.xfs", "-f"],
        "label_flag": ["-L"],
        "fstab_opts": "defaults",
    },
    "f2fs": {
        "label": "F2FS (Flash-Friendly)",
        "mkfs": ["mkfs.f2fs", "-f"],
        "label_flag": ["-l"],
        "fstab_opts": "defaults",
    },
}


def build_env(extra_env=None):
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    existing = [p for p in env.get("PATH", "").split(":") if p]
    priority = ["/usr/local/sbin", "/usr/sbin", "/sbin"]
    env["PATH"] = ":".join(priority + [p for p in existing if p not in priority])
    return env


def run_cmd(cmd, log_cb=None, check=True, env=None, input_text=None):
    merged_env = build_env(env)
    if log_cb:
        log_cb(f"$ {' '.join(cmd)}")
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if input_text is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=merged_env,
    )
    output_lines = []
    if input_text is not None and proc.stdin is not None:
        proc.stdin.write(input_text)
        proc.stdin.close()
    for line in proc.stdout:
        line = line.rstrip()
        output_lines.append(line)
        if log_cb and line:
            log_cb(f"  {line}")
    proc.wait()
    if check and proc.returncode != 0:
        raise InstallError(f"Command failed ({proc.returncode}): {' '.join(cmd)}")
    return "\n".join(output_lines)


def get_live_backing_device():
    for mnt in ("/lib/live/mount/medium", "/run/live/medium", "/lib/live/mount/overlay", "/run/live/overlay"):
        try:
            out = subprocess.check_output(["findmnt", "-n", "-o", "SOURCE", mnt], text=True).strip()
            if out and out.startswith("/dev/"):
                return out
        except Exception:
            pass
    return ""


def get_parent_disk(dev_path):
    try:
        out = subprocess.check_output(
            ["lsblk", "-ndo", "PKNAME", dev_path],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if out:
            return f"/dev/{out}"
    except Exception:
        pass
    return re.sub(r"(nvme\d+n\d+|mmcblk\d+)p\d+$", r"\1", re.sub(r"p?\d+$", "", dev_path))


def list_target_disks():
    disks = []
    live_src = get_live_backing_device()
    live_disk = get_parent_disk(live_src) if live_src else ""

    for sys_block in sorted(glob.glob("/sys/block/*")):
        name = os.path.basename(sys_block)
        if name.startswith(("loop", "ram", "sr", "fd", "zram", "dm-", "md")):
            continue
        dev_path = f"/dev/{name}"
        if live_disk and dev_path == live_disk:
            continue

        try:
            with open(f"{sys_block}/size", "r") as f:
                sectors = int(f.read().strip())
            if sectors <= 0:
                continue
            size_gb = (sectors * 512) / (1024 ** 3)
        except Exception:
            continue

        model = "Generic Disk"
        model_file = f"{sys_block}/device/model"
        if os.path.exists(model_file):
            try:
                with open(model_file, "r") as f:
                    model = f.read().strip() or model
            except Exception:
                pass

        disks.append({
            "device": dev_path,
            "model": model,
            "size_str": f"{size_gb:.1f} GiB",
            "size_gb": size_gb,
            "sectors": sectors,
        })
    return disks


def list_target_partitions():
    partitions = []
    live_src = get_live_backing_device()
    live_disk = get_parent_disk(live_src) if live_src else ""

    try:
        raw = subprocess.check_output(
            ["lsblk", "-J", "-o", "PATH,NAME,TYPE,SIZE,FSTYPE,MOUNTPOINT,PARTLABEL,LABEL"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        data = json.loads(raw)
    except Exception:
        return partitions

    def walk(nodes, parent_disk=None):
        for node in nodes:
            ntype = node.get("type", "")
            path = node.get("path") or (f"/dev/{node['name']}" if node.get("name") else "")
            current_disk = path if ntype == "disk" else parent_disk
            if ntype in ("part", "lvm", "crypt"):
                if live_disk and current_disk == live_disk:
                    continue
                if live_src and path == live_src:
                    continue
                if node.get("mountpoint") in ("/", "/lib/live/mount/rootfs", "/run/live/rootfs"):
                    continue
                partitions.append({
                    "device": path,
                    "disk": current_disk or get_parent_disk(path),
                    "size_str": node.get("size") or "Unknown",
                    "fstype": node.get("fstype") or "unknown",
                    "mountpoint": node.get("mountpoint") or "",
                    "label": node.get("label") or node.get("partlabel") or "",
                })
            if node.get("children"):
                walk(node["children"], current_disk)

    walk(data.get("blockdevices", []))
    return partitions


def list_efi_partitions():
    efi_parts = []
    try:
        raw = subprocess.check_output(
            ["lsblk", "-J", "-o", "PATH,TYPE,SIZE,FSTYPE,PARTTYPE,MOUNTPOINT"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        data = json.loads(raw)
    except Exception:
        return efi_parts

    efi_guid = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"

    def walk(nodes):
        for node in nodes:
            path = node.get("path", "")
            fstype = (node.get("fstype") or "").lower()
            parttype = (node.get("parttype") or "").lower()
            if node.get("type") == "part" and (parttype == efi_guid or fstype in ("vfat", "fat32")):
                efi_parts.append({
                    "device": path,
                    "size_str": node.get("size") or "",
                    "fstype": fstype or "vfat",
                })
            if node.get("children"):
                walk(node["children"])

    walk(data.get("blockdevices", []))
    return efi_parts


def get_current_live_keymap():
    env = build_env()
    if shutil.which("setxkbmap") and env.get("DISPLAY"):
        try:
            out = subprocess.check_output(
                ["setxkbmap", "-query"],
                text=True,
                env=env,
                stderr=subprocess.DEVNULL,
            )
            for line in out.splitlines():
                if line.strip().startswith("layout:"):
                    val = line.split(":", 1)[1].strip().split(",")[0].strip()
                    if val:
                        return val
        except Exception:
            pass
    return ""


def apply_live_keymap(keymap, log_cb=None):
    if not keymap:
        return False
    env = build_env()
    applied = False

    if shutil.which("setxkbmap") and env.get("DISPLAY"):
        try:
            subprocess.run(
                ["setxkbmap", keymap],
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            applied = True
            if log_cb:
                log_cb(f"Applied X11 keyboard layout: {keymap}")
        except Exception as exc:
            if log_cb:
                log_cb(f"Could not apply X11 keyboard layout '{keymap}': {exc}")

    if shutil.which("loadkeys"):
        try:
            subprocess.run(
                ["loadkeys", keymap],
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            applied = True
            if log_cb:
                log_cb(f"Applied console keyboard layout: {keymap}")
        except Exception as exc:
            if log_cb:
                log_cb(f"Could not apply console keyboard layout '{keymap}': {exc}")

    return applied


def is_uefi():
    return os.path.isdir("/sys/firmware/efi")


def get_part_path(disk, num):
    if re.search(r"(nvme\d+n\d+|mmcblk\d+)$", disk) or disk[-1].isdigit():
        return f"{disk}p{num}"
    return f"{disk}{num}"


def get_uuid(part):
    return subprocess.check_output(["blkid", "-s", "UUID", "-o", "value", part], text=True).strip()


def find_squashfs():
    candidates = [
        "/lib/live/mount/rootfs/filesystem.squashfs",
        "/lib/live/mount/medium/live/filesystem.squashfs",
        "/run/live/medium/live/filesystem.squashfs",
        "/run/live/rootfs/filesystem.squashfs",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path

    for search_root in ("/lib/live", "/run/live", "/media", "/mnt"):
        if os.path.isdir(search_root):
            for root, _, files in os.walk(search_root):
                if "filesystem.squashfs" in files:
                    return os.path.join(root, "filesystem.squashfs")

    try:
        with open("/proc/mounts", "r") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    mnt = parts[1]
                    candidate = os.path.join(mnt, "live", "filesystem.squashfs")
                    if os.path.isfile(candidate):
                        return candidate
    except Exception:
        pass

    return None


def copy_live_system(target, log_cb):
    sq_path = find_squashfs()
    if sq_path:
        log_cb(f"Extracting {sq_path} -> {target}")
        run_cmd(["unsquashfs", "-f", "-d", target, sq_path], log_cb)
        return

    log_cb("No .squashfs file found; copying live system with rsync...")
    excludes = [
        "--exclude=/dev/*",
        "--exclude=/proc/*",
        "--exclude=/sys/*",
        "--exclude=/run/*",
        "--exclude=/tmp/*",
        "--exclude=/var/tmp/*",
        "--exclude=/mnt/*",
        "--exclude=/media/*",
        "--exclude=/lib/live/*",
        "--exclude=/run/live/*",
        "--exclude=/lost+found",
    ]
    run_cmd(["rsync", "-aH", *excludes, "/", f"{target}/"], log_cb)


def format_filesystem(device, fstype, label, log_cb):
    spec = SUPPORTED_FILESYSTEMS.get(fstype)
    if not spec:
        raise InstallError(f"Unsupported filesystem: {fstype}")
    mkfs_cmd = list(spec["mkfs"])
    binary = mkfs_cmd[0]
    if not shutil.which(binary, path=build_env()["PATH"]):
        raise InstallError(f"Missing filesystem tool '{binary}' for {fstype}.")
    if label:
        mkfs_cmd.extend(spec["label_flag"])
        mkfs_cmd.append(label)
    mkfs_cmd.append(device)
    run_cmd(mkfs_cmd, log_cb)


def perform_installation(config, progress_cb, log_cb):
    mode = config.get("install_mode", "disk")
    fstype = config.get("filesystem", "ext4")
    if fstype not in SUPPORTED_FILESYSTEMS:
        raise InstallError(f"Unsupported filesystem selected: {fstype}")

    target = "/mnt/sysinstaller_target"
    uefi_mode = is_uefi()
    efi_part = None
    root_part = None
    grub_disk = None
    format_efi = bool(config.get("format_efi", True))

    try:
        progress_cb(0.05, "Preparing target storage...")
        subprocess.run(["swapoff", "-a"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        if mode == "disk":
            disk = config["disk"]
            grub_disk = disk
            for d in list_target_disks():
                if d["device"] == disk and d.get("size_gb", 0) < 5.5:
                    raise InstallError(
                        f"Selected drive {disk} ({d['size_str']}) is too small. Use at least 6 GiB."
                    )

            log_cb(f"Target disk: {disk} | Filesystem: {fstype} | Boot mode: {'UEFI' if uefi_mode else 'BIOS/Legacy'}")
            for part in sorted(glob.glob(f"{disk}*"), reverse=True):
                if part != disk:
                    subprocess.run(["umount", "-lf", part], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            progress_cb(0.12, "Creating GPT partition table...")
            run_cmd(["parted", "-s", disk, "mklabel", "gpt"], log_cb)

            if uefi_mode:
                run_cmd(["parted", "-s", disk, "mkpart", "EFI", "fat32", "1MiB", "513MiB"], log_cb)
                run_cmd(["parted", "-s", disk, "set", "1", "esp", "on"], log_cb)
                run_cmd(["parted", "-s", disk, "mkpart", "OpenHash", "1MiB", "100%"], log_cb)
                efi_part = get_part_path(disk, 1)
                root_part = get_part_path(disk, 2)
                format_efi = True
            else:
                run_cmd(["parted", "-s", disk, "mkpart", "BIOSBOOT", "1MiB", "3MiB"], log_cb)
                run_cmd(["parted", "-s", disk, "set", "1", "bios_grub", "on"], log_cb)
                run_cmd(["parted", "-s", disk, "mkpart", "OpenHash", "3MiB", "100%"], log_cb)
                root_part = get_part_path(disk, 2)

            run_cmd(["partprobe", disk], log_cb, check=False)
            time.sleep(1.5)
        else:
            root_part = config["partition"]
            grub_disk = get_parent_disk(root_part)
            if uefi_mode:
                efi_part = config.get("efi_partition") or None
                if not efi_part:
                    raise InstallError("An EFI System Partition is required in UEFI mode.")
                if efi_part == root_part:
                    raise InstallError("Root partition and EFI partition cannot be the same device.")
            log_cb(f"Target root partition: {root_part} | Filesystem: {fstype} | Boot mode: {'UEFI' if uefi_mode else 'BIOS/Legacy'}")
            subprocess.run(["umount", "-lf", root_part], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if uefi_mode and efi_part and format_efi:
                subprocess.run(["umount", "-lf", efi_part], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        progress_cb(0.20, "Formatting filesystems...")
        if uefi_mode and efi_part and format_efi:
            run_cmd(["mkfs.vfat", "-F", "32", "-n", "EFI", efi_part], log_cb)
        format_filesystem(root_part, fstype, "OpenHash", log_cb)

        progress_cb(0.25, "Mounting target partitions...")
        os.makedirs(target, exist_ok=True)
        run_cmd(["mount", root_part, target], log_cb)
        if uefi_mode and efi_part:
            os.makedirs(f"{target}/boot/efi", exist_ok=True)
            run_cmd(["mount", efi_part, f"{target}/boot/efi"], log_cb)

        progress_cb(0.32, "Extracting OpenHash system image...")
        copy_live_system(target, log_cb)

        progress_cb(0.65, "Ensuring kernel and initial ramdisk are in place...")
        os.makedirs(f"{target}/boot/grub", exist_ok=True)
        has_vmlinuz = bool(glob.glob(f"{target}/boot/vmlinuz-*"))
        has_initrd = bool(glob.glob(f"{target}/boot/initrd.img-*"))

        if not has_vmlinuz or not has_initrd:
            for src_dir in ("/lib/live/mount/medium/live", "/run/live/medium/live"):
                if os.path.isdir(src_dir):
                    if not has_vmlinuz:
                        for vmlinuz in glob.glob(f"{src_dir}/vmlinuz*"):
                            shutil.copy2(vmlinuz, os.path.join(target, "boot", f"vmlinuz-{os.uname().release}"))
                            has_vmlinuz = True
                            break
                    if not has_initrd:
                        for initrd in glob.glob(f"{src_dir}/initrd*"):
                            shutil.copy2(initrd, os.path.join(target, "boot", f"initrd.img-{os.uname().release}"))
                            has_initrd = True
                            break

        progress_cb(0.72, "Writing /etc/fstab and system identity...")
        root_uuid = get_uuid(root_part)
        root_opts = SUPPORTED_FILESYSTEMS[fstype]["fstab_opts"]
        fstab_lines = [
            "# /etc/fstab: static file system information.",
            f"UUID={root_uuid}  /          {fstype}  {root_opts}  0  1",
        ]
        if uefi_mode and efi_part:
            efi_uuid = get_uuid(efi_part)
            fstab_lines.append(f"UUID={efi_uuid}   /boot/efi  vfat  umask=0077         0  1")

        with open(f"{target}/etc/fstab", "w") as f:
            f.write("\n".join(fstab_lines) + "\n")

        hostname = config["hostname"]
        with open(f"{target}/etc/hostname", "w") as f:
            f.write(f"{hostname}\n")
        with open(f"{target}/etc/hosts", "w") as f:
            f.write(
                "127.0.0.1\tlocalhost\n"
                f"127.0.1.1\t{hostname}\n\n"
                "::1\t\tlocalhost ip6-localhost ip6-loopback\n"
            )

        tz = config["timezone"]
        tz_file = f"/usr/share/zoneinfo/{tz}"
        if os.path.exists(f"{target}{tz_file}"):
            with open(f"{target}/etc/timezone", "w") as f:
                f.write(f"{tz}\n")
            target_localtime = f"{target}/etc/localtime"
            if os.path.lexists(target_localtime):
                os.unlink(target_localtime)
            os.symlink(tz_file, target_localtime)

        keymap = config["keymap"]
        kb_file = f"{target}/etc/default/keyboard"
        os.makedirs(os.path.dirname(kb_file), exist_ok=True)
        if os.path.exists(kb_file):
            with open(kb_file, "r") as f:
                kb_data = f.read()
            if 'XKBLAYOUT="' in kb_data:
                kb_data = re.sub(r'XKBLAYOUT="[^"]*"', f'XKBLAYOUT="{keymap}"', kb_data)
            else:
                kb_data += f'\nXKBLAYOUT="{keymap}"\n'
        else:
            kb_data = f'XKBMODEL="pc105"\nXKBLAYOUT="{keymap}"\nXKBVARIANT=""\nXKBOPTIONS=""\nBACKSPACE="guess"\n'
        with open(kb_file, "w") as f:
            f.write(kb_data)

        progress_cb(0.80, "Configuring user account and permissions...")
        for pseudo in ("dev", "dev/pts", "proc", "sys", "run"):
            os.makedirs(f"{target}/{pseudo}", exist_ok=True)
        run_cmd(["mount", "--bind", "/dev", f"{target}/dev"], log_cb)
        run_cmd(["mount", "--bind", "/dev/pts", f"{target}/dev/pts"], log_cb)
        run_cmd(["mount", "-t", "proc", "proc", f"{target}/proc"], log_cb)
        run_cmd(["mount", "-t", "sysfs", "sysfs", f"{target}/sys"], log_cb)
        if uefi_mode and os.path.isdir("/sys/firmware/efi/efivars"):
            run_cmd(
                ["mount", "--bind", "/sys/firmware/efi/efivars", f"{target}/sys/firmware/efi/efivars"],
                log_cb,
                check=False,
            )

        username = config["username"]
        fullname = config["fullname"]
        password = config["password"]

        for live_user in ("live", "user"):
            if live_user != username:
                run_cmd(["chroot", target, "userdel", "-r", live_user], log_cb, check=False)

        desired_groups = ["sudo", "audio", "video", "netdev", "plugdev"]
        existing_groups = []
        for grp in desired_groups:
            res = subprocess.run(
                ["chroot", target, "getent", "group", grp],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if res.returncode == 0:
                existing_groups.append(grp)

        useradd_cmd = ["chroot", target, "useradd", "-m", "-s", "/bin/bash"]
        if existing_groups:
            useradd_cmd += ["-G", ",".join(existing_groups)]
        useradd_cmd += ["-c", fullname, username]
        run_cmd(useradd_cmd, log_cb)

        run_cmd(["chroot", target, "chpasswd"], log_cb, input_text=f"{username}:{password}\n")

        locale_gen_path = f"{target}/etc/locale.gen"
        if os.path.exists(locale_gen_path):
            with open(locale_gen_path, "r") as f:
                lg = f.read()
            if "en_GB.UTF-8 UTF-8" in lg:
                lg = re.sub(r"^#\s*en_GB\.UTF-8 UTF-8", "en_GB.UTF-8 UTF-8", lg, flags=re.M)
            else:
                lg += "\nen_GB.UTF-8 UTF-8\n"
            with open(locale_gen_path, "w") as f:
                f.write(lg)
            if shutil.which("locale-gen", path=build_env()["PATH"]):
                run_cmd(["chroot", target, "locale-gen"], log_cb, check=False)

        lightdm_conf = f"{target}/etc/lightdm/lightdm.conf"
        if os.path.exists(lightdm_conf):
            with open(lightdm_conf, "r") as f:
                ldm = f.read()
            ldm = re.sub(r"^autologin-user=.*$", "#autologin-user=", ldm, flags=re.M)
            with open(lightdm_conf, "w") as f:
                f.write(ldm)

        for desktop_file in (
            f"{target}/home/{username}/Desktop/refractainstaller.desktop",
            f"{target}/home/{username}/Desktop/sysinstaller.desktop",
            f"{target}/etc/skel/Desktop/refractainstaller.desktop",
            f"{target}/etc/skel/Desktop/sysinstaller.desktop",
        ):
            if os.path.exists(desktop_file):
                os.unlink(desktop_file)

        progress_cb(0.90, "Installing GRUB bootloader...")
        grub_default = f"{target}/etc/default/grub"
        if os.path.exists(grub_default):
            with open(grub_default, "r") as f:
                gd = f.read()
            if "GRUB_DISTRIBUTOR=" in gd:
                gd = re.sub(r"^GRUB_DISTRIBUTOR=.*$", 'GRUB_DISTRIBUTOR="OpenHash"', gd, flags=re.M)
            else:
                gd += '\nGRUB_DISTRIBUTOR="OpenHash"\n'
            with open(grub_default, "w") as f:
                f.write(gd)

        if uefi_mode:
            run_cmd(
                [
                    "chroot", target, "grub-install",
                    "--target=x86_64-efi",
                    "--efi-directory=/boot/efi",
                    "--bootloader-id=OpenHash",
                    "--recheck",
                ],
                log_cb,
            )
        else:
            run_cmd(
                ["chroot", target, "grub-install", "--target=i386-pc", "--recheck", grub_disk],
                log_cb,
            )

        run_cmd(["chroot", target, "update-grub"], log_cb)
        progress_cb(1.0, "Installation completed successfully.")

    finally:
        mount_points = [
            f"{target}/sys/firmware/efi/efivars",
            f"{target}/dev/pts",
            f"{target}/dev",
            f"{target}/proc",
            f"{target}/sys",
            f"{target}/boot/efi",
            target,
        ]
        for mnt in mount_points:
            if os.path.ismount(mnt):
                subprocess.run(["umount", mnt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if os.path.ismount(mnt):
                    subprocess.run(["umount", "-lf", mnt], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
