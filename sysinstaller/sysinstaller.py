#!/usr/bin/env python3
import os
import re
import threading
import subprocess
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GdkPixbuf, GLib

import backend

APP_NAME = "SysInstaller"
DISTRO_NAME = "OpenHash"
ICON_PATH = "/usr/share/icons/OH-Local/icon.png"

COMMON_TIMEZONES = [
    "Europe/London",
    "UTC",
    "America/Asuncion",
    "America/Argentina/Buenos_Aires",
    "America/Sao_Paulo",
    "America/New_York",
    "Europe/Madrid",
    "Europe/Berlin",
    "Asia/Tokyo",
]

KEYMAPS = [
    ("gb", "English (UK)"),
    ("us", "English (US)"),
    ("es", "Spanish (Spain)"),
    ("latam", "Spanish (Latin America)"),
    ("br", "Portuguese (Brazil)"),
    ("de", "German"),
    ("fr", "French"),
]

TEST_PROMPTS = [
    "Type here: !@#$%^&*()_+ -/[]\\;',.",
    "Accents & special keys: áéíóú ñ ¿? ¡! €",
    "Symbols & brackets: ~`{}|:\"<>",
]


class SysInstallerWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title=f"{APP_NAME} — {DISTRO_NAME}")
        self.set_default_size(760, 540)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_resizable(False)

        if os.path.exists(ICON_PATH):
            try:
                self.set_icon_from_file(ICON_PATH)
            except Exception:
                pass

        self.installing = False
        self.installed_ok = False
        self.disks = []
        self.partitions = []
        self.efi_partitions = []
        self.original_keymap = backend.get_current_live_keymap()
        self.keymap_changed_live = False

        self._build_ui()
        self._load_storage_devices()
        self._apply_selected_keymap_live(initial=True)
        self._update_nav_buttons()

    def _build_ui(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(outer)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        header.set_border_width(14)
        outer.pack_start(header, False, False, 0)

        if os.path.exists(ICON_PATH):
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(ICON_PATH, 44, 44, True)
                logo = Gtk.Image.new_from_pixbuf(pix)
                header.pack_start(logo, False, False, 0)
            except Exception:
                pass

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.lbl_step_title = Gtk.Label(xalign=0)
        self.lbl_step_title.set_markup(f"<span size='large' weight='bold'>Welcome to {DISTRO_NAME}</span>")
        self.lbl_step_sub = Gtk.Label(xalign=0)
        self.lbl_step_sub.set_text(f"{APP_NAME} will guide you through installing {DISTRO_NAME} onto your computer.")
        self.lbl_step_sub.get_style_context().add_class("dim-label")
        title_box.pack_start(self.lbl_step_title, False, False, 0)
        title_box.pack_start(self.lbl_step_sub, False, False, 0)
        header.pack_start(title_box, True, True, 0)

        outer.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(180)
        self.stack.set_border_width(18)
        outer.pack_start(self.stack, True, True, 0)

        self.stack.add_named(self._page_welcome(), "welcome")
        self.stack.add_named(self._page_locale(), "locale")
        self.stack.add_named(self._page_disk(), "disk")
        self.stack.add_named(self._page_user(), "user")
        self.stack.add_named(self._page_install(), "install")

        self.pages = [
            ("welcome", f"Welcome to {DISTRO_NAME} installer", f"{APP_NAME} — Lightweight System Installer"),
            ("locale", "Region & Keyboard", "Select your time zone, test your keyboard live, and choose a layout."),
            ("disk", "Target Storage & Filesystem", "Choose a drive or partition and select the root filesystem."),
            ("user", "User Account & Computer Name", "Create your primary administrator account."),
            ("install", "Summary & Installation", "Review your settings and begin the installation."),
        ]

        outer.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_border_width(12)
        outer.pack_start(footer, False, False, 0)

        self.btn_quit = Gtk.Button(label="Cancel")
        self.btn_quit.connect("clicked", self._on_cancel_clicked)
        footer.pack_start(self.btn_quit, False, False, 0)

        self.lbl_page_num = Gtk.Label()
        self.lbl_page_num.get_style_context().add_class("dim-label")
        footer.pack_start(self.lbl_page_num, True, True, 0)

        self.btn_back = Gtk.Button(label="Back")
        self.btn_back.connect("clicked", self._on_back)
        footer.pack_start(self.btn_back, False, False, 0)

        self.btn_next = Gtk.Button(label="Next")
        self.btn_next.get_style_context().add_class("suggested-action")
        self.btn_next.connect("clicked", self._on_next)
        footer.pack_start(self.btn_next, False, False, 0)

    def _page_welcome(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        intro = Gtk.Label(xalign=0, wrap=True)
        intro.set_markup(
            f"<b>{DISTRO_NAME}</b> is a fast, minimal GNU/Linux distribution powered by Devuan and SysVinit.\n\n"
            "Before continuing, please ensure that:\n"
            "  • Your computer is connected to a power source (if using a laptop).\n"
            "  • You have backed up any important files from the target drive or partition.\n"
            "  • You have at least <b>8 GiB</b> of free storage space available."
        )
        box.pack_start(intro, False, False, 4)

        boot_mode = "UEFI" if backend.is_uefi() else "Legacy BIOS"
        info_frame = Gtk.Frame(label="System Environment")
        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info_box.set_border_width(12)
        info_frame.add(info_box)

        lbl_boot = Gtk.Label(xalign=0)
        lbl_boot.set_markup(f"<b>Firmware Boot Mode:</b> {boot_mode}")
        lbl_lang = Gtk.Label(xalign=0)
        lbl_lang.set_markup("<b>Installer Language:</b> English (UK)")
        info_box.pack_start(lbl_boot, False, False, 0)
        info_box.pack_start(lbl_lang, False, False, 0)

        box.pack_start(info_frame, False, False, 8)
        return box

    def _page_locale(self):
        grid = Gtk.Grid(column_spacing=14, row_spacing=12)

        lbl_tz = Gtk.Label(label="Time Zone:", xalign=1)
        self.combo_tz = Gtk.ComboBoxText()
        for tz in COMMON_TIMEZONES:
            self.combo_tz.append_text(tz)
        self.combo_tz.set_active(0)

        lbl_kb = Gtk.Label(label="Keyboard Layout:", xalign=1)
        self.combo_kb = Gtk.ComboBoxText()
        for code, desc in KEYMAPS:
            self.combo_kb.append(code, f"{desc} [{code}]")
        self.combo_kb.set_active(0)
        self.combo_kb.connect("changed", self._on_keymap_changed)

        lbl_kb_status = Gtk.Label(label="Live Status:", xalign=1)
        self.lbl_kb_status = Gtk.Label(xalign=0, wrap=True)
        self.lbl_kb_status.get_style_context().add_class("dim-label")

        lbl_sample = Gtk.Label(label="Sample Keys:", xalign=1)
        sample_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_sample_text = Gtk.Label(xalign=0, selectable=True)
        self.lbl_sample_text.set_text(TEST_PROMPTS[0])
        btn_cycle_sample = Gtk.Button(label="Next Sample")
        btn_cycle_sample.connect("clicked", self._on_cycle_sample)
        sample_box.pack_start(self.lbl_sample_text, True, True, 0)
        sample_box.pack_start(btn_cycle_sample, False, False, 0)

        lbl_test = Gtk.Label(label="Test Keyboard:", xalign=1)
        test_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry_test = Gtk.Entry()
        self.entry_test.set_placeholder_text("Type symbols, accents, or punctuation to verify live layout...")
        btn_clear_test = Gtk.Button(label="Clear")
        btn_clear_test.connect("clicked", lambda *_: (self.entry_test.set_text(""), self.entry_test.grab_focus()))
        test_box.pack_start(self.entry_test, True, True, 0)
        test_box.pack_start(btn_clear_test, False, False, 0)

        grid.attach(lbl_tz, 0, 0, 1, 1)
        grid.attach(self.combo_tz, 1, 0, 1, 1)
        grid.attach(lbl_kb, 0, 1, 1, 1)
        grid.attach(self.combo_kb, 1, 1, 1, 1)
        grid.attach(lbl_kb_status, 0, 2, 1, 1)
        grid.attach(self.lbl_kb_status, 1, 2, 1, 1)
        grid.attach(lbl_sample, 0, 3, 1, 1)
        grid.attach(sample_box, 1, 3, 1, 1)
        grid.attach(lbl_test, 0, 4, 1, 1)
        grid.attach(test_box, 1, 4, 1, 1)

        self.combo_tz.set_hexpand(True)
        self.combo_kb.set_hexpand(True)
        self.lbl_kb_status.set_hexpand(True)
        sample_box.set_hexpand(True)
        test_box.set_hexpand(True)

        self._sample_idx = 0
        return grid

    def _on_cycle_sample(self, *_):
        self._sample_idx = (self._sample_idx + 1) % len(TEST_PROMPTS)
        self.lbl_sample_text.set_text(TEST_PROMPTS[self._sample_idx])
        self.entry_test.grab_focus()

    def _on_keymap_changed(self, *_):
        self._apply_selected_keymap_live(initial=False)
        self.entry_test.grab_focus()

    def _apply_selected_keymap_live(self, initial=False):
        code = self.combo_kb.get_active_id()
        if not code:
            return
        applied = backend.apply_live_keymap(code)
        if not initial:
            self.keymap_changed_live = True
        if applied:
            self.lbl_kb_status.set_text(f"Active live layout: '{code}' (tested in session and saved for target).")
        else:
            self.lbl_kb_status.set_text(f"Selected '{code}' (live session tool unavailable; will be written to target system).")

    def _page_disk(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl_mode = Gtk.Label(label="Installation Target:", xalign=0)
        self.radio_whole_disk = Gtk.RadioButton.new_with_label(None, "Erase entire disk")
        self.radio_partition = Gtk.RadioButton.new_with_label_from_widget(self.radio_whole_disk, "Use existing partition")
        self.radio_whole_disk.connect("toggled", self._on_target_mode_changed)

        btn_refresh = Gtk.Button(label="Refresh")
        btn_refresh.connect("clicked", lambda *_: self._load_storage_devices())

        mode_box.pack_start(lbl_mode, False, False, 0)
        mode_box.pack_start(self.radio_whole_disk, False, False, 0)
        mode_box.pack_start(self.radio_partition, False, False, 0)
        mode_box.pack_end(btn_refresh, False, False, 0)
        box.pack_start(mode_box, False, False, 0)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8)

        self.lbl_target_choice = Gtk.Label(label="Target Drive:", xalign=1)
        self.combo_disk = Gtk.ComboBoxText()
        self.combo_disk.connect("changed", self._on_target_selection_changed)

        self.lbl_part_choice = Gtk.Label(label="Root Partition:", xalign=1)
        self.combo_part = Gtk.ComboBoxText()
        self.combo_part.connect("changed", self._on_target_selection_changed)

        self.lbl_efi_choice = Gtk.Label(label="EFI Partition:", xalign=1)
        self.combo_efi = Gtk.ComboBoxText()
        self.combo_efi.connect("changed", lambda *_: self._update_nav_buttons())

        self.chk_format_efi = Gtk.CheckButton(label="Format selected EFI partition as FAT32")
        self.chk_format_efi.set_active(False)

        self.lbl_fs_choice = Gtk.Label(label="Filesystem:", xalign=1)
        self.combo_fs = Gtk.ComboBoxText()
        for fs_key, fs_meta in backend.SUPPORTED_FILESYSTEMS.items():
            self.combo_fs.append(fs_key, fs_meta["label"])
        self.combo_fs.set_active(0)
        self.combo_fs.connect("changed", self._on_target_selection_changed)

        grid.attach(self.lbl_target_choice, 0, 0, 1, 1)
        grid.attach(self.combo_disk, 1, 0, 1, 1)
        grid.attach(self.lbl_part_choice, 0, 1, 1, 1)
        grid.attach(self.combo_part, 1, 1, 1, 1)
        grid.attach(self.lbl_efi_choice, 0, 2, 1, 1)
        grid.attach(self.combo_efi, 1, 2, 1, 1)
        grid.attach(self.chk_format_efi, 1, 3, 1, 1)
        grid.attach(self.lbl_fs_choice, 0, 4, 1, 1)
        grid.attach(self.combo_fs, 1, 4, 1, 1)

        self.combo_disk.set_hexpand(True)
        self.combo_part.set_hexpand(True)
        self.combo_efi.set_hexpand(True)
        self.combo_fs.set_hexpand(True)

        box.pack_start(grid, False, False, 2)

        self.lbl_disk_plan = Gtk.Label(xalign=0, wrap=True)
        box.pack_start(self.lbl_disk_plan, False, False, 2)

        warn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        warn_box.set_border_width(4)
        warn_icon = Gtk.Image.new_from_icon_name("dialog-warning", Gtk.IconSize.DIALOG)
        self.lbl_warn_text = Gtk.Label(xalign=0, wrap=True)
        warn_box.pack_start(warn_icon, False, False, 0)
        warn_box.pack_start(self.lbl_warn_text, True, True, 0)
        box.pack_start(warn_box, False, False, 2)

        self.chk_erase_confirm = Gtk.CheckButton(
            label="I understand that all data on the selected target will be erased."
        )
        self.chk_erase_confirm.connect("toggled", lambda *_: self._update_nav_buttons())
        box.pack_start(self.chk_erase_confirm, False, False, 2)

        self._sync_target_mode_visibility()
        return box

    def _on_target_mode_changed(self, *_):
        self._sync_target_mode_visibility()
        self._on_target_selection_changed()

    def _sync_target_mode_visibility(self):
        whole_disk = self.radio_whole_disk.get_active()
        uefi = backend.is_uefi()

        self.lbl_target_choice.set_visible(whole_disk)
        self.combo_disk.set_visible(whole_disk)

        self.lbl_part_choice.set_visible(not whole_disk)
        self.combo_part.set_visible(not whole_disk)

        show_efi = (not whole_disk) and uefi
        self.lbl_efi_choice.set_visible(show_efi)
        self.combo_efi.set_visible(show_efi)
        self.chk_format_efi.set_visible(show_efi)

    def _page_user(self):
        grid = Gtk.Grid(column_spacing=14, row_spacing=12)

        self.entry_fullname = Gtk.Entry()
        self.entry_fullname.set_placeholder_text("e.g. Alex Taylor")

        self.entry_username = Gtk.Entry()
        self.entry_username.set_placeholder_text("e.g. alex")
        self.entry_username.connect("changed", lambda *_: self._update_nav_buttons())

        self.entry_hostname = Gtk.Entry()
        self.entry_hostname.set_text("openhash")
        self.entry_hostname.connect("changed", lambda *_: self._update_nav_buttons())

        self.entry_pass1 = Gtk.Entry()
        self.entry_pass1.set_visibility(False)
        self.entry_pass1.connect("changed", lambda *_: self._update_nav_buttons())

        self.entry_pass2 = Gtk.Entry()
        self.entry_pass2.set_visibility(False)
        self.entry_pass2.connect("changed", lambda *_: self._update_nav_buttons())

        self.lbl_user_err = Gtk.Label(xalign=0)

        rows = [
            ("Full Name:", self.entry_fullname),
            ("Username:", self.entry_username),
            ("Computer Name:", self.entry_hostname),
            ("Password:", self.entry_pass1),
            ("Confirm Password:", self.entry_pass2),
        ]
        for idx, (label_text, widget) in enumerate(rows):
            lbl = Gtk.Label(label=label_text, xalign=1)
            widget.set_hexpand(True)
            grid.attach(lbl, 0, idx, 1, 1)
            grid.attach(widget, 1, idx, 1, 1)

        grid.attach(self.lbl_user_err, 1, len(rows), 1, 1)
        return grid

    def _page_install(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        self.lbl_summary = Gtk.Label(xalign=0, wrap=True)
        box.pack_start(self.lbl_summary, False, False, 0)

        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(True)
        self.progress.set_text("Ready to install")
        box.pack_start(self.progress, False, False, 4)

        expander = Gtk.Expander(label="Installation Details (Log)")
        scroll = Gtk.ScrolledWindow()
        scroll.set_min_content_height(150)
        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_monospace(True)
        self.log_buf = self.log_view.get_buffer()
        scroll.add(self.log_view)
        expander.add(scroll)
        box.pack_start(expander, True, True, 0)

        self.btn_reboot = Gtk.Button(label="Restart Now")
        self.btn_reboot.get_style_context().add_class("suggested-action")
        self.btn_reboot.set_no_show_all(True)
        self.btn_reboot.connect("clicked", self._on_reboot_clicked)
        box.pack_end(self.btn_reboot, False, False, 0)

        return box

    def _load_storage_devices(self):
        self.combo_disk.remove_all()
        self.disks = backend.list_target_disks()
        if not self.disks:
            self.combo_disk.append("", "No suitable storage drives detected")
            self.combo_disk.set_active(0)
        else:
            for d in self.disks:
                self.combo_disk.append(d["device"], f"{d['device']} — {d['model']} ({d['size_str']})")
            self.combo_disk.set_active(0)

        self.combo_part.remove_all()
        self.partitions = backend.list_target_partitions()
        if not self.partitions:
            self.combo_part.append("", "No suitable partitions detected")
            self.combo_part.set_active(0)
        else:
            for p in self.partitions:
                meta = [p["size_str"], p["fstype"]]
                if p["label"]:
                    meta.append(p["label"])
                self.combo_part.append(p["device"], f"{p['device']} ({', '.join(meta)})")
            self.combo_part.set_active(0)

        self.combo_efi.remove_all()
        self.efi_partitions = backend.list_efi_partitions()
        if not self.efi_partitions:
            self.combo_efi.append("", "No EFI partition detected")
            self.combo_efi.set_active(0)
        else:
            for e in self.efi_partitions:
                self.combo_efi.append(e["device"], f"{e['device']} ({e['size_str']}, {e['fstype']})")
            self.combo_efi.set_active(0)

        self._on_target_selection_changed()

    def _on_target_selection_changed(self, *_):
        whole_disk = self.radio_whole_disk.get_active()
        fs = self.combo_fs.get_active_id() or "ext4"
        uefi = backend.is_uefi()

        if whole_disk:
            dev = self.combo_disk.get_active_id()
            if not dev:
                self.lbl_disk_plan.set_text("Attach a drive of at least 8 GiB and click Refresh.")
            elif uefi:
                self.lbl_disk_plan.set_text(
                    f"Partition Layout for {dev} (UEFI / GPT):\n"
                    f"  • Partition 1: 512 MiB FAT32 (/boot/efi — EFI System Partition)\n"
                    f"  • Partition 2: Remaining space {fs} (/ — OpenHash Root)"
                )
            else:
                self.lbl_disk_plan.set_text(
                    f"Partition Layout for {dev} (Legacy BIOS / GPT):\n"
                    f"  • Partition 1: 2 MiB BIOS Boot Partition\n"
                    f"  • Partition 2: Remaining space {fs} (/ — OpenHash Root)"
                )
            self.lbl_warn_text.set_markup(
                "<b>Warning:</b> Automatic partitioning will erase <b>all existing partitions and data</b> "
                "on the selected drive."
            )
        else:
            part = self.combo_part.get_active_id()
            efi = self.combo_efi.get_active_id()
            if not part:
                self.lbl_disk_plan.set_text("Select an existing partition or switch to erasing an entire disk.")
            elif uefi:
                efi_line = f"  • EFI Mount: {efi} -> /boot/efi\n" if efi else "  • EFI Mount: None selected\n"
                self.lbl_disk_plan.set_text(
                    f"Selected Partition Layout (UEFI):\n"
                    f"  • Root Partition: {part} -> / (formatted as {fs})\n"
                    f"{efi_line}"
                )
            else:
                self.lbl_disk_plan.set_text(
                    f"Selected Partition Layout (Legacy BIOS):\n"
                    f"  • Root Partition: {part} -> / (formatted as {fs})"
                )
            self.lbl_warn_text.set_markup(
                "<b>Warning:</b> The selected root partition will be <b>formatted</b>, erasing all data on it."
            )

        self._update_nav_buttons()

    def _validate_user_page(self):
        user = self.entry_username.get_text().strip()
        host = self.entry_hostname.get_text().strip()
        p1 = self.entry_pass1.get_text()
        p2 = self.entry_pass2.get_text()

        if not user:
            self.lbl_user_err.set_markup("<span foreground='#cc0000'>Please enter a username.</span>")
            return False
        if not re.match(r"^[a-z_][a-z0-9_-]{0,30}$", user) or user in ("root", "user"):
            self.lbl_user_err.set_markup(
                "<span foreground='#cc0000'>Username must be lowercase letters/numbers (cannot be 'root' or 'user').</span>"
            )
            return False
        if not re.match(r"^[a-zA-Z0-9-]{1,63}$", host):
            self.lbl_user_err.set_markup("<span foreground='#cc0000'>Invalid computer name.</span>")
            return False
        if len(p1) < 4:
            self.lbl_user_err.set_markup("<span foreground='#cc0000'>Password must be at least 4 characters long.</span>")
            return False
        if p1 != p2:
            self.lbl_user_err.set_markup("<span foreground='#cc0000'>Passwords do not match.</span>")
            return False

        self.lbl_user_err.set_text("")
        return True

    def _current_index(self):
        name = self.stack.get_visible_child_name()
        for idx, (pname, _, _) in enumerate(self.pages):
            if pname == name:
                return idx
        return 0

    def _is_storage_valid(self):
        if not self.chk_erase_confirm.get_active():
            return False
        if not (self.combo_fs.get_active_id() or ""):
            return False
        if self.radio_whole_disk.get_active():
            return bool(self.combo_disk.get_active_id())
        part = self.combo_part.get_active_id()
        if not part:
            return False
        if backend.is_uefi():
            efi = self.combo_efi.get_active_id()
            if not efi or efi == part:
                return False
        return True

    def _update_nav_buttons(self):
        idx = self._current_index()
        pname, title, sub = self.pages[idx]
        self.lbl_step_title.set_markup(f"<span size='large' weight='bold'>{title}</span>")
        self.lbl_step_sub.set_text(sub)
        self.lbl_page_num.set_text(f"Step {idx + 1} of {len(self.pages)}")

        if self.installing:
            self.btn_back.set_sensitive(False)
            self.btn_next.set_sensitive(False)
            self.btn_quit.set_sensitive(False)
            return

        if self.installed_ok:
            self.btn_back.set_sensitive(False)
            self.btn_next.set_sensitive(False)
            self.btn_quit.set_label("Close")
            self.btn_quit.set_sensitive(True)
            return

        self.btn_back.set_sensitive(idx > 0)
        self.btn_quit.set_sensitive(True)

        if pname == "disk":
            self.btn_next.set_label("Next")
            self.btn_next.set_sensitive(self._is_storage_valid())
        elif pname == "user":
            self.btn_next.set_label("Next")
            self.btn_next.set_sensitive(self._validate_user_page())
        elif pname == "install":
            self.btn_next.set_label("Install Now")
            self.btn_next.set_sensitive(True)
            self._populate_summary()
        else:
            self.btn_next.set_label("Next")
            self.btn_next.set_sensitive(True)

    def _populate_summary(self):
        whole_disk = self.radio_whole_disk.get_active()
        fs = self.combo_fs.get_active_id() or "ext4"
        tz = self.combo_tz.get_active_text()
        kb = self.combo_kb.get_active_id()
        user = self.entry_username.get_text().strip()
        host = self.entry_hostname.get_text().strip()
        mode = "UEFI" if backend.is_uefi() else "Legacy BIOS"

        if whole_disk:
            target_desc = f"{self.combo_disk.get_active_id()} (entire drive wiped)"
        else:
            part = self.combo_part.get_active_id()
            efi = self.combo_efi.get_active_id()
            if backend.is_uefi() and efi:
                efi_fmt = "formatted" if self.chk_format_efi.get_active() else "kept"
                target_desc = f"Root {part} + EFI {efi} ({efi_fmt})"
            else:
                target_desc = f"Partition {part}"

        self.lbl_summary.set_markup(
            f"<b>Target:</b> {target_desc}\n"
            f"<b>Root Filesystem:</b> {fs} | <b>Boot Mode:</b> {mode}\n"
            f"<b>Time Zone &amp; Keyboard:</b> {tz} / {kb}\n"
            f"<b>User &amp; Hostname:</b> {user}@{host}"
        )

    def _on_back(self, *_):
        idx = self._current_index()
        if idx > 0:
            self.stack.set_visible_child_name(self.pages[idx - 1][0])
            self._update_nav_buttons()

    def _on_next(self, *_):
        idx = self._current_index()
        pname = self.pages[idx][0]
        if pname == "install":
            self._start_installation()
            return
        if idx + 1 < len(self.pages):
            self.stack.set_visible_child_name(self.pages[idx + 1][0])
            self._update_nav_buttons()

    def _on_cancel_clicked(self, *_):
        if self.installed_ok:
            Gtk.main_quit()
            return
        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.YES_NO,
            text=f"Quit {APP_NAME}?",
        )
        dlg.format_secondary_text(f"{DISTRO_NAME} has not been installed yet. Are you sure you want to exit?")
        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.YES:
            if self.keymap_changed_live and self.original_keymap:
                backend.apply_live_keymap(self.original_keymap)
            Gtk.main_quit()

    def _append_log(self, text):
        end_iter = self.log_buf.get_end_iter()
        self.log_buf.insert(end_iter, text + "\n")
        mark = self.log_buf.create_mark(None, self.log_buf.get_end_iter(), False)
        self.log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def _update_progress(self, fraction, message):
        self.progress.set_fraction(fraction)
        self.progress.set_text(message)

    def _start_installation(self):
        if os.geteuid() != 0:
            err = Gtk.MessageDialog(
                transient_for=self,
                flags=0,
                message_type=Gtk.MessageType.ERROR,
                buttons=Gtk.ButtonsType.OK,
                text="Administrator Privileges Required",
            )
            err.format_secondary_text(f"Please run {APP_NAME} with root privileges (sudo -E sysinstaller).")
            err.run()
            err.destroy()
            return

        self.installing = True
        self._update_nav_buttons()

        whole_disk = self.radio_whole_disk.get_active()
        config = {
            "install_mode": "disk" if whole_disk else "partition",
            "disk": self.combo_disk.get_active_id(),
            "partition": self.combo_part.get_active_id(),
            "efi_partition": self.combo_efi.get_active_id(),
            "format_efi": self.chk_format_efi.get_active(),
            "filesystem": self.combo_fs.get_active_id() or "ext4",
            "timezone": self.combo_tz.get_active_text(),
            "keymap": self.combo_kb.get_active_id(),
            "fullname": self.entry_fullname.get_text().strip() or self.entry_username.get_text().strip(),
            "username": self.entry_username.get_text().strip(),
            "hostname": self.entry_hostname.get_text().strip(),
            "password": self.entry_pass1.get_text(),
        }

        def worker():
            try:
                backend.perform_installation(
                    config,
                    progress_cb=lambda f, m: GLib.idle_add(self._update_progress, f, m),
                    log_cb=lambda line: GLib.idle_add(self._append_log, line),
                )
                GLib.idle_add(self._on_install_success)
            except Exception as exc:
                GLib.idle_add(self._on_install_failure, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_install_success(self):
        self.installing = False
        self.installed_ok = True
        self._update_nav_buttons()
        self.btn_reboot.show()

        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text="Installation Complete",
        )
        dlg.format_secondary_text(
            f"{DISTRO_NAME} has been installed successfully. You may now restart your computer and remove the installation media."
        )
        dlg.run()
        dlg.destroy()

    def _on_install_failure(self, err_msg):
        self.installing = False
        self._update_nav_buttons()
        self._append_log(f"ERROR: {err_msg}")

        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text="Installation Failed",
        )
        dlg.format_secondary_text(err_msg)
        dlg.run()
        dlg.destroy()

    def _on_reboot_clicked(self, *_):
        subprocess.run(["reboot"], check=False)


def main():
    win = SysInstallerWindow()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    win.combo_part.hide()
    win.lbl_part_choice.hide()
    if not backend.is_uefi() or win.radio_whole_disk.get_active():
        win.combo_efi.hide()
        win.lbl_efi_choice.hide()
        win.chk_format_efi.hide()
    Gtk.main()


if __name__ == "__main__":
    main()
