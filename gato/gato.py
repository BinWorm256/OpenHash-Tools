#!/usr/bin/env python3
import gi
import os
import sys
import shutil
import subprocess
import threading
import re

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, Pango, GdkPixbuf

ABOUT_ICON_PATH = "/usr/share/icons/OH-Local/gato.png"

CATALOG = {
    "Featured": [
        ("firefox-esr", "Firefox ESR", "Web Browser", "firefox"),
        ("simplescreenrecorder", "SimpleScreenRecorder", "A x11 Screen Recorder", "multimedia"),
        ("vlc", "VLC Media Player", "Multimedia player and streamer", "vlc"),
        ("gimp", "GIMP", "GNU Image Manipulation Program", "gimp"),
        ("libreoffice", "LibreOffice", "Full-featured office productivity suite", "libreoffice-startcenter"),
        ("htop", "htop", "Interactive process viewer", "utilities-system-monitor"),
        ("geany", "Geany", "Fast and lightweight IDE", "geany"),
    ],
    "Office": [
        ("libreoffice", "LibreOffice", "Complete office suite (Writer, Calc, Impress)", "libreoffice-startcenter"),
        ("abiword", "AbiWord", "Fast and lightweight word processor", "abiword"),
        ("gnumeric", "Gnumeric", "Fast and accurate spreadsheet application", "gnumeric"),
        ("onlyoffice-desktopeditors", "ONLYOFFICE", "Office suite for documents, spreadsheets and slides", "onlyoffice-desktopeditors"),
        ("calligra", "Calligra Suite", "Office and graphic art suite", "calligrawords"),
        ("galculator", "Galculator", "Lightweight scientific and financial calculator", "galculator"),
        ("gnome-calculator", "GNOME Calculator", "Desktop calculator with basic and advanced modes", "gnome-calculator"),
    ],
    "Internet": [
        ("firefox-esr", "Firefox ESR", "Browse the World Wide Web", "firefox"),
        ("chromium", "Chromium", "Open Source web browser by Google", "chromium"),
        ("falkon", "Falkon", "lightweight browser based on QtWebEngine", "falkon"),
        ("netsurf-gtk", "NetSurf", "Ultra lightweight browser for old pc's", "netsurf-gtk"),
        ("thunderbird", "Thunderbird", "Mozilla Email client", "thunderbird"),
        ("transmission-gtk", "Transmission", "Lightweight BitTorrent client", "transmission"),
        ("filezilla", "FileZilla", "Full-featured graphical FTP/SFTP client", "filezilla"),
        ("hexchat", "HexChat", "IRC client based on XChat", "hexchat"),
        ("amule", "aMule", "client for the eD2k and Kad networks, like eMule", "amule")
    ],
    "Multimedia": [
        ("vlc", "VLC", "Play all your multimedia files", "vlc"),
        ("shortwave", "ShortWave", "listen to internet radio", "radio"),
        ("audacity", "Audacity", "Multi-track audio editor", "audacity"),
        ("simplescreenrecorder", "SimpleScreenRecorder", "A x11 Screen Recorder", "multimedia"),
        ("obs-studio", "OBS Studio", "Live streaming and screen recording", "obs"),
        ("rhythmbox", "Rhythmbox", "Music player and organizer", "rhythmbox"),
        ("mpv", "mpv", "Minimalist command-line based media player", "mpv"),
    ],
    "Graphics": [
        ("gimp", "GIMP", "Edit images and create digital art", "gimp"),
        ("inkscape", "Inkscape", "Vector graphics editor", "inkscape"),
        ("krita", "Krita", "Digital painting and illustration", "krita"),
        ("kolourpaint", "Kolourpaint", "KDE Draw Program", "kolourpaint"),
        ("ristretto", "Ristretto", "Fast and lightweight image viewer", "image-x-generic"),
    ],
    "Development": [
        ("geany", "Geany", "Lightweight IDE and text editor", "geany"),
        ("git", "Git", "Fast, scalable distributed revision control", "git"),
        ("meld", "Meld", "Visual diff and merge tool", "meld"),
        ("kate", "Kate", "KDE code editor", "kate"),
        ("python3-pip", "Python Pip", "Python package installer", "text-x-python"),
        ("build-essential", "Build Essential", "Compiler and build tools for C/C++", "applications-development"),
    ],
    "System": [
        ("gparted", "GParted", "GNOME Partition Editor", "gparted"),
        ("wine", "Wine", "Run windows apps on linux", "wine"),
        ("kitty", "kitty", "Simple terminal emulator", "kitty"),
        ("htop", "htop", "Interactive terminal process viewer", "utilities-system-monitor"),
        ("bleachbit", "BleachBit", "System cleaner and privacy manager", "edit-clear"),
        ("fastfetch", "Fastfetch", "CLI system information tool", "utilities-terminal"),
    ],
    "Extras": [
        ("cmatrix", "cmatrix", "simulates the display from the matrix", "cmatrix"),
        ("bibletime", "BibleTime", "bible study tool for Qt", "bibletime"),
    ]
}

INSTALLED_SECTION = "Installed"

CSS_STYLE = b"""
.sidebar-box {
    background-color: alpha(@theme_base_color, 0.55);
    padding-top: 8px;
    padding-bottom: 8px;
}
.sidebar-header {
    font-weight: bold;
    font-size: 11px;
    letter-spacing: 0.8px;
    opacity: 0.65;
    padding: 6px 16px 8px 16px;
}
.sidebar-list row {
    border-radius: 8px;
    margin: 2px 8px;
    transition: background-color 150ms ease;
}
.sidebar-list row:hover {
    background-color: alpha(@theme_selected_bg_color, 0.14);
}
.sidebar-list row:selected {
    background-color: @theme_selected_bg_color;
    color: @theme_selected_fg_color;
    font-weight: bold;
}
.header-title {
    font-weight: bold;
    font-size: 17px;
}
.app-card {
    background-color: @theme_base_color;
    border: 1px solid @borders;
    border-radius: 10px;
    padding: 12px;
}
.app-card:hover {
    border-color: @theme_selected_bg_color;
}
.app-title {
    font-weight: bold;
    font-size: 14px;
}
.app-desc {
    font-size: 12px;
    opacity: 0.78;
}
.see-btn {
    background-image: none;
    background-color: #1976d2;
    color: white;
    font-weight: bold;
    border-radius: 6px;
}
.see-btn:hover {
    background-color: #1e88e5;
}
.install-btn {
    background-image: none;
    background-color: #2e7d32;
    color: white;
    font-weight: bold;
    border-radius: 6px;
}
.install-btn:hover {
    background-color: #388e3c;
}
.remove-btn {
    background-image: none;
    background-color: #c62828;
    color: white;
    font-weight: bold;
    border-radius: 6px;
}
.remove-btn:hover {
    background-color: #d32f2f;
}
.open-btn {
    background-image: none;
    background-color: #455a64;
    color: white;
    font-weight: bold;
    border-radius: 6px;
}
.open-btn:hover {
    background-color: #546e7a;
}
"""


def verify_sudo_password(password):
    try:
        res = subprocess.run(
            ["sudo", "-S", "-k", "-p", "", "true"],
            input=password + "\n",
            text=True,
            capture_output=True
        )
        return res.returncode == 0, res.stderr.strip()
    except FileNotFoundError:
        return False, "sudo not found."
    except Exception as e:
        return False, str(e)


def prompt_startup_password():
    if os.geteuid() == 0:
        return ""

    while True:
        dialog = Gtk.Dialog(
            title="Authentication Required",
            flags=Gtk.DialogFlags.MODAL
        )
        dialog.set_default_size(360, 140)
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Authenticate", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)

        box = dialog.get_content_area()
        box.set_spacing(10)
        box.set_margin_top(14)
        box.set_margin_bottom(10)
        box.set_margin_start(16)
        box.set_margin_end(16)

        user_name = os.environ.get("USER") or os.environ.get("LOGNAME") or "user"
        lbl = Gtk.Label(label=f"Enter password for '{user_name}' to run GATO:", xalign=0)
        entry = Gtk.Entry()
        entry.set_visibility(False)
        entry.set_activates_default(True)

        box.pack_start(lbl, False, False, 0)
        box.pack_start(entry, False, False, 0)
        dialog.show_all()

        response = dialog.run()
        password = entry.get_text()
        dialog.destroy()

        if response != Gtk.ResponseType.OK:
            return None

        ok, err_msg = verify_sudo_password(password)
        if ok:
            return password

        err_dialog = Gtk.MessageDialog(
            flags=Gtk.DialogFlags.MODAL,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text="Authentication failed"
        )
        err_dialog.format_secondary_text(err_msg or "Incorrect password. Please try again.")
        err_dialog.run()
        err_dialog.destroy()


def format_size_kb(kb_value):
    try:
        kb = float(kb_value)
        if kb >= 1024 * 1024:
            return f"{kb / (1024 * 1024):.2f} GB"
        if kb >= 1024:
            return f"{kb / 1024:.1f} MB"
        return f"{int(kb)} KB"
    except Exception:
        return "Unknown"


class PackageDetailsDialog(Gtk.Dialog):
    def __init__(self, parent, store, pkg_name, display_name, short_desc, icon_name, is_installed):
        super().__init__(
            title=display_name,
            transient_for=parent,
            flags=Gtk.DialogFlags.MODAL
        )
        self.store = store
        self.pkg_name = pkg_name
        self.display_name = display_name
        self.short_desc = short_desc
        self.icon_name = icon_name
        self.is_installed = is_installed

        self.set_default_size(520, 420)
        self.add_button("Close", Gtk.ResponseType.CLOSE)

        box = self.get_content_area()
        box.set_spacing(12)
        box.set_margin_top(16)
        box.set_margin_bottom(12)
        box.set_margin_start(18)
        box.set_margin_end(18)

        top_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        icon_theme = Gtk.IconTheme.get_default()
        if icon_theme.has_icon(icon_name):
            img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.DIALOG)
        else:
            img = Gtk.Image.new_from_icon_name("package-x-generic", Gtk.IconSize.DIALOG)
        img.set_pixel_size(56)
        top_hbox.pack_start(img, False, False, 0)

        name_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        name_vbox.set_valign(Gtk.Align.CENTER)
        title_lbl = Gtk.Label(xalign=0)
        title_lbl.set_markup(f"<b><span size='large'>{GLib.markup_escape_text(display_name)}</span></b>")
        pkg_lbl = Gtk.Label(label=f"Package: {pkg_name}", xalign=0)
        pkg_lbl.get_style_context().add_class("app-desc")
        name_vbox.pack_start(title_lbl, False, False, 0)
        name_vbox.pack_start(pkg_lbl, False, False, 0)
        top_hbox.pack_start(name_vbox, True, True, 0)
        box.pack_start(top_hbox, False, False, 0)

        cats = self.get_package_categories(pkg_name)
        cats_text = ", ".join(cats) if cats else "System / APT"
        self.meta_label = Gtk.Label(label=f"Categories: {cats_text}   |   Size: Loading...", xalign=0)
        self.meta_label.set_line_wrap(True)
        box.pack_start(self.meta_label, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.desc_view = Gtk.TextView()
        self.desc_view.set_editable(False)
        self.desc_view.set_cursor_visible(False)
        self.desc_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.desc_view.set_left_margin(8)
        self.desc_view.set_right_margin(8)
        self.desc_view.set_top_margin(8)
        self.desc_view.set_bottom_margin(8)
        self.desc_view.get_buffer().set_text(short_desc)
        scroll.add(self.desc_view)
        box.pack_start(scroll, True, True, 0)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_box.set_halign(Gtk.Align.END)

        self.action_btn = Gtk.Button()
        self.action_btn.connect("clicked", self.on_action_clicked)
        btn_box.pack_start(self.action_btn, False, False, 0)

        self.open_btn = Gtk.Button(label="Open")
        self.open_btn.get_style_context().add_class("open-btn")
        self.open_btn.connect("clicked", self.on_open_clicked)
        btn_box.pack_start(self.open_btn, False, False, 0)

        self.update_action_buttons()
        box.pack_start(btn_box, False, False, 0)

        self.show_all()
        self.update_open_visibility()
        self.load_package_details()

    def get_package_categories(self, pkg_name):
        found = []
        for cat_name, items in CATALOG.items():
            for item in items:
                if item[0] == pkg_name and cat_name not in found:
                    found.append(cat_name)
        return found

    def update_action_buttons(self):
        for cls in ("install-btn", "remove-btn"):
            self.action_btn.get_style_context().remove_class(cls)

        if self.is_installed:
            self.action_btn.set_label("Remove")
            self.action_btn.get_style_context().add_class("remove-btn")
        else:
            self.action_btn.set_label("Install")
            self.action_btn.get_style_context().add_class("install-btn")

        self.action_btn.set_sensitive(not self.store.is_busy)

    def update_open_visibility(self):
        if self.is_installed:
            self.open_btn.show()
        else:
            self.open_btn.hide()

    def load_package_details(self):
        cats = self.get_package_categories(self.pkg_name)
        cats_text = ", ".join(cats) if cats else "System / APT"

        def worker():
            size_str = "Unknown"
            detailed_desc = self.short_desc
            try:
                out = subprocess.check_output(
                    ["apt-cache", "show", self.pkg_name],
                    text=True,
                    stderr=subprocess.DEVNULL
                )
                inst_size_kb = None
                pkg_size_bytes = None
                desc_lines = []
                in_desc = False

                for line in out.splitlines():
                    if line.startswith("Installed-Size:"):
                        inst_size_kb = line.split(":", 1)[1].strip()
                    elif line.startswith("Size:") and pkg_size_bytes is None:
                        pkg_size_bytes = line.split(":", 1)[1].strip()
                    elif line.startswith("Description"):
                        in_desc = True
                        parts = line.split(":", 1)
                        if len(parts) == 2 and parts[1].strip():
                            desc_lines.append(parts[1].strip())
                    elif in_desc:
                        if line.startswith(" "):
                            raw = line[1:]
                            if raw.strip() == ".":
                                desc_lines.append("")
                            else:
                                desc_lines.append(raw)
                        else:
                            in_desc = False

                if inst_size_kb:
                    size_str = format_size_kb(inst_size_kb)
                elif pkg_size_bytes:
                    try:
                        size_str = format_size_kb(float(pkg_size_bytes) / 1024.0)
                    except Exception:
                        pass

                if desc_lines:
                    detailed_desc = "\n".join(desc_lines).strip()
            except Exception:
                pass

            GLib.idle_add(self.on_details_loaded, cats_text, size_str, detailed_desc)

        threading.Thread(target=worker, daemon=True).start()

    def on_details_loaded(self, cats_text, size_str, detailed_desc):
        self.meta_label.set_text(f"Categories: {cats_text}   |   Size: {size_str}")
        self.desc_view.get_buffer().set_text(detailed_desc)

    def on_action_clicked(self, button):
        action = "remove" if self.is_installed else "install"
        self.action_btn.set_sensitive(False)
        self.store.run_package_action(
            self.pkg_name,
            action,
            on_complete=self.on_package_action_finished
        )

    def on_package_action_finished(self, success):
        self.is_installed = self.pkg_name in self.store.installed_cache
        self.update_action_buttons()
        self.update_open_visibility()
        self.load_package_details()

    def on_open_clicked(self, button):
        launched = self.store.launch_installed_package(self.pkg_name)
        if not launched:
            self.store.show_error_dialog(
                "Unable to open application",
                f"No executable or desktop launcher was found automatically for '{self.pkg_name}'."
            )


class GatoStore(Gtk.Window):
    def __init__(self, sudo_password=""):
        super().__init__(title="GATO - Graphical Apt TOol")
        self.set_default_size(940, 640)
        self.set_position(Gtk.WindowPosition.CENTER)

        self.sudo_password = sudo_password
        self.installed_cache = set()
        self.current_category = "Featured"
        self.is_busy = False

        self.apply_css()
        self.build_ui()
        self.refresh_installed_packages(initial=True)

    def apply_css(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS_STYLE)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def load_gato_pixbuf(self, size=96):
        if os.path.isfile(ABOUT_ICON_PATH):
            try:
                return GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    ABOUT_ICON_PATH, size, size, True
                )
            except Exception:
                pass
        icon_theme = Gtk.IconTheme.get_default()
        for fallback_name in ("system-software-install", "package-x-generic"):
            if icon_theme.has_icon(fallback_name):
                try:
                    return icon_theme.load_icon(fallback_name, size, 0)
                except Exception:
                    pass
        return None

    def build_ui(self):
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.props.title = "GATO"
        header.props.subtitle = "Graphical Apt TOol"
        self.set_titlebar(header)

        refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        refresh_btn.set_tooltip_text("Update Package Lists (apt-get update)")
        refresh_btn.connect("clicked", self.on_apt_update_clicked)
        header.pack_start(refresh_btn)

        full_upgrade_btn = Gtk.Button(label="⇩")
        full_upgrade_btn.set_tooltip_text("Full Update")
        full_upgrade_btn.connect("clicked", self.on_full_upgrade_clicked)
        header.pack_start(full_upgrade_btn)

        about_btn = Gtk.Button.new_from_icon_name("help-about-symbolic", Gtk.IconSize.BUTTON)
        about_btn.set_tooltip_text("About GATO")
        about_btn.connect("clicked", self.on_about_clicked)
        header.pack_start(about_btn)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_image(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        menu_btn.set_tooltip_text("More options")
        menu_btn.set_popover(self.build_menu_popover())
        header.pack_start(menu_btn)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search APT packages...")
        self.search_entry.set_width_chars(28)
        self.search_entry.connect("activate", self.on_search_triggered)
        header.pack_end(self.search_entry)

        main_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(main_vbox)

        content_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        main_vbox.pack_start(content_hbox, True, True, 0)

        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar_box.get_style_context().add_class("sidebar-box")
        sidebar_box.set_size_request(210, -1)

        sidebar_lbl = Gtk.Label(label="CATEGORIES", xalign=0)
        sidebar_lbl.get_style_context().add_class("sidebar-header")
        sidebar_box.pack_start(sidebar_lbl, False, False, 0)

        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.listbox = Gtk.ListBox()
        self.listbox.get_style_context().add_class("sidebar-list")
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-selected", self.on_category_selected)
        sidebar_scroll.add(self.listbox)
        sidebar_box.pack_start(sidebar_scroll, True, True, 0)

        cat_icons = {
            "Featured": "starred-symbolic",
            "Office": "x-office-document-symbolic",
            "Internet": "web-browser-symbolic",
            "Multimedia": "applications-multimedia-symbolic",
            "Graphics": "applications-graphics-symbolic",
            "Development": "applications-development-symbolic",
            "System": "preferences-system-symbolic",
            "Extras": "applications-other-symbolic",
            INSTALLED_SECTION: "emblem-ok-symbolic",
        }

        all_categories = list(CATALOG.keys()) + [INSTALLED_SECTION]
        for cat_name in all_categories:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(9)
            hbox.set_margin_bottom(9)
            hbox.set_margin_start(12)
            hbox.set_margin_end(12)

            icon = Gtk.Image.new_from_icon_name(cat_icons.get(cat_name, "folder-symbolic"), Gtk.IconSize.MENU)
            label = Gtk.Label(label=cat_name, xalign=0)
            hbox.pack_start(icon, False, False, 0)
            hbox.pack_start(label, True, True, 0)
            row.add(hbox)
            row.category_name = cat_name
            self.listbox.add(row)

        content_hbox.pack_start(sidebar_box, False, False, 0)
        content_hbox.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)

        right_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right_vbox.set_margin_top(16)
        right_vbox.set_margin_bottom(16)
        right_vbox.set_margin_start(18)
        right_vbox.set_margin_end(18)

        self.section_label = Gtk.Label(xalign=0)
        self.section_label.get_style_context().add_class("header-title")
        right_vbox.pack_start(self.section_label, False, False, 0)

        apps_scroll = Gtk.ScrolledWindow()
        apps_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.flowbox = Gtk.FlowBox()
        self.flowbox.set_valign(Gtk.Align.START)
        self.flowbox.set_max_children_per_line(2)
        self.flowbox.set_min_children_per_line(1)
        self.flowbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flowbox.set_column_spacing(14)
        self.flowbox.set_row_spacing(14)

        apps_scroll.add(self.flowbox)
        right_vbox.pack_start(apps_scroll, True, True, 0)
        content_hbox.pack_start(right_vbox, True, True, 0)

        self.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.status_bar.set_margin_start(12)
        self.status_bar.set_margin_end(12)
        self.status_bar.set_margin_top(6)
        self.status_bar.set_margin_bottom(6)

        self.spinner = Gtk.Spinner()
        self.status_label = Gtk.Label(label="Ready", xalign=0)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)

        self.status_bar.pack_start(self.spinner, False, False, 0)
        self.status_bar.pack_start(self.status_label, True, True, 0)

        main_vbox.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        main_vbox.pack_start(self.status_bar, False, False, 0)

    def build_menu_popover(self):
        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)

        upgrade_item = Gtk.ModelButton(label="Full Upgrade")
        upgrade_item.connect("clicked", lambda *_: self.on_full_upgrade_clicked(None))
        box.pack_start(upgrade_item, False, False, 0)

        installed_item = Gtk.ModelButton(label="View Installed Packages")
        installed_item.connect("clicked", lambda *_: self.select_category(INSTALLED_SECTION))
        box.pack_start(installed_item, False, False, 0)

        clean_item = Gtk.ModelButton(label="Clean APT Cache")
        clean_item.connect("clicked", lambda *_: self.on_clean_cache_clicked())
        box.pack_start(clean_item, False, False, 0)

        box.show_all()
        popover.add(box)
        return popover

    def select_category(self, cat_name):
        for row in self.listbox.get_children():
            if getattr(row, "category_name", None) == cat_name:
                self.listbox.select_row(row)
                break

    def get_items_for_category(self, cat_name):
        if cat_name == INSTALLED_SECTION:
            catalog_lookup = {}
            for items in CATALOG.values():
                for pkg, disp, desc, icon in items:
                    catalog_lookup.setdefault(pkg, (pkg, disp, desc, icon))
            result = []
            for pkg in sorted(self.installed_cache):
                if pkg in catalog_lookup:
                    result.append(catalog_lookup[pkg])
                else:
                    result.append((pkg, pkg, "Installed APT package", pkg))
            return result
        return CATALOG.get(cat_name, [])

    def on_about_clicked(self, button):
        dialog = Gtk.AboutDialog()
        dialog.set_transient_for(self)
        dialog.set_modal(True)
        dialog.set_program_name("GATO")
        dialog.set_version("0.1")
        dialog.set_comments(
            "Graphical Apt TOol.\n\n"
            "Warning: the size of the packages does not tend to match the final size of the programs; an example of this is LibreOffice ."
        )
        dialog.set_copyright("Made By BinWorm256 for OpenHash, binworm256 in sourceforge & GitHub")
        dialog.set_license_type(Gtk.License.GPL_3_0)
        dialog.set_authors(["GATO by: BinWorm256 - The GlassWare Group"])

        pixbuf = self.load_gato_pixbuf(size=96)
        if pixbuf is not None:
            dialog.set_logo(pixbuf)

        dialog.run()
        dialog.destroy()

    def set_status(self, text, spinning=False):
        self.status_label.set_text(text)
        if spinning:
            self.spinner.start()
        else:
            self.spinner.stop()

    def show_error_dialog(self, title, details):
        dialog = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.CLOSE,
            text=title,
        )
        dialog.format_secondary_text(details[-1500:] if details else "Unknown error.")
        dialog.run()
        dialog.destroy()

    def refresh_installed_packages(self, initial=False):
        def worker():
            try:
                out = subprocess.check_output(
                    ["dpkg-query", "-W", "-f=${Package}\t${Status}\n"],
                    text=True
                )
                installed = set()
                for line in out.splitlines():
                    parts = line.split("\t")
                    if len(parts) == 2 and "install ok installed" in parts[1]:
                        installed.add(parts[0])
                GLib.idle_add(self.on_installed_refreshed, installed, initial)
            except Exception as e:
                GLib.idle_add(self.set_status, f"Error reading dpkg database: {e}", False)

        threading.Thread(target=worker, daemon=True).start()

    def on_installed_refreshed(self, installed_set, initial):
        self.installed_cache = installed_set
        if initial:
            first_row = self.listbox.get_row_at_index(0)
            self.listbox.select_row(first_row)
        else:
            query = self.search_entry.get_text().strip()
            if query:
                self.perform_search(query)
            else:
                self.populate_apps(self.current_category, self.get_items_for_category(self.current_category))

    def on_category_selected(self, listbox, row):
        if row is not None:
            self.search_entry.set_text("")
            self.current_category = row.category_name
            self.populate_apps(self.current_category, self.get_items_for_category(self.current_category))

    def populate_apps(self, title, app_list):
        self.section_label.set_text(title)
        for child in self.flowbox.get_children():
            self.flowbox.remove(child)

        if not app_list:
            lbl = Gtk.Label(label="No packages found.")
            self.flowbox.add(lbl)
            self.flowbox.show_all()
            return

        for pkg_name, display_name, desc, icon_name in app_list:
            card = self.create_app_card(pkg_name, display_name, desc, icon_name)
            self.flowbox.add(card)

        self.flowbox.show_all()

    def create_app_card(self, pkg_name, display_name, desc, icon_name):
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.get_style_context().add_class("app-card")
        card.set_size_request(330, 84)

        icon_theme = Gtk.IconTheme.get_default()
        if icon_theme.has_icon(icon_name):
            img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.DIALOG)
        else:
            img = Gtk.Image.new_from_icon_name("package-x-generic", Gtk.IconSize.DIALOG)
        img.set_pixel_size(48)
        card.pack_start(img, False, False, 0)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_box.set_valign(Gtk.Align.CENTER)

        title_lbl = Gtk.Label(label=display_name, xalign=0)
        title_lbl.get_style_context().add_class("app-title")
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)

        desc_lbl = Gtk.Label(label=desc, xalign=0)
        desc_lbl.get_style_context().add_class("app-desc")
        desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        desc_lbl.set_max_width_chars(32)

        text_box.pack_start(title_lbl, False, False, 0)
        text_box.pack_start(desc_lbl, False, False, 0)
        card.pack_start(text_box, True, True, 0)

        see_btn = Gtk.Button(label="See")
        see_btn.get_style_context().add_class("see-btn")
        see_btn.connect("clicked", self.on_see_package_clicked, pkg_name, display_name, desc, icon_name)
        see_btn.set_valign(Gtk.Align.CENTER)
        see_btn.set_size_request(76, 34)
        card.pack_end(see_btn, False, False, 0)

        return card

    def on_see_package_clicked(self, button, pkg_name, display_name, desc, icon_name):
        is_installed = pkg_name in self.installed_cache
        dlg = PackageDetailsDialog(
            parent=self,
            store=self,
            pkg_name=pkg_name,
            display_name=display_name,
            short_desc=desc,
            icon_name=icon_name,
            is_installed=is_installed
        )
        dlg.run()
        dlg.destroy()

    def launch_installed_package(self, pkg_name):
        candidates = [pkg_name]
        if pkg_name == "libreoffice":
            candidates = ["libreoffice", "soffice"]
        elif pkg_name == "obs-studio":
            candidates = ["obs", "obs-studio"]

        for bin_name in candidates:
            path = shutil.which(bin_name)
            if path:
                try:
                    subprocess.Popen(
                        [path],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True
                    )
                    return True
                except Exception:
                    pass

        desktop_dirs = [
            "/usr/share/applications",
            "/usr/local/share/applications",
            os.path.expanduser("~/.local/share/applications"),
        ]
        for d in desktop_dirs:
            if not os.path.isdir(d):
                continue
            for fname in os.listdir(d):
                if fname.endswith(".desktop") and pkg_name.lower() in fname.lower():
                    desktop_path = os.path.join(d, fname)
                    if shutil.which("gtk-launch"):
                        try:
                            subprocess.Popen(
                                ["gtk-launch", fname[:-8]],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                                start_new_session=True
                            )
                            return True
                        except Exception:
                            pass
                    try:
                        subprocess.Popen(
                            ["gio", "launch", desktop_path],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            start_new_session=True
                        )
                        return True
                    except Exception:
                        pass
        return False

    def on_search_triggered(self, entry):
        query = entry.get_text().strip()
        if not query:
            first_row = self.listbox.get_row_at_index(0)
            self.listbox.select_row(first_row)
            return
        self.listbox.unselect_all()
        self.perform_search(query)

    def perform_search(self, query):
        clean_query = re.sub(r"[^a-zA-Z0-9.+_-]", "", query)
        if not clean_query:
            return

        self.set_status(f"Searching APT cache for '{clean_query}'...", True)

        def worker():
            try:
                out = subprocess.check_output(
                    ["apt-cache", "search", clean_query],
                    text=True
                )
                results = []
                for line in out.splitlines()[:30]:
                    if " - " in line:
                        pkg, summary = line.split(" - ", 1)
                        pkg = pkg.strip()
                        results.append((pkg, pkg, summary.strip(), pkg))
                GLib.idle_add(self.on_search_complete, clean_query, results)
            except Exception as e:
                GLib.idle_add(self.set_status, f"Search failed: {e}", False)

        threading.Thread(target=worker, daemon=True).start()

    def on_search_complete(self, query, results):
        self.set_status(f"Found {len(results)} packages matching '{query}'", False)
        self.populate_apps(f"Search Results: {query}", results)

    def on_apt_update_clicked(self, button):
        if self.is_busy:
            return
        self.run_privileged_apt(["apt-get", "update"], "Updating package repositories...")

    def on_full_upgrade_clicked(self, button):
        if self.is_busy:
            return
        self.run_privileged_apt(
            ["apt-get", "full-upgrade", "-y"],
            "Running full system upgrade...",
            detect_up_to_date=True
        )

    def on_clean_cache_clicked(self):
        if self.is_busy:
            return
        self.run_privileged_apt(
            ["apt-get", "autoclean"],
            "Cleaning APT package cache..."
        )

    def on_package_action(self, button, pkg_name, action):
        self.run_package_action(pkg_name, action)

    def run_package_action(self, pkg_name, action, on_complete=None):
        if self.is_busy:
            return
        if action == "install":
            cmd = ["apt-get", "install", "-y", pkg_name]
            msg = f"Installing {pkg_name}..."
        else:
            cmd = ["apt-get", "remove", "-y", pkg_name]
            msg = f"Removing {pkg_name}..."
        self.run_privileged_apt(cmd, msg, on_complete=on_complete)

    def run_privileged_apt(self, apt_cmd, status_msg, on_complete=None, detect_up_to_date=False):
        self.is_busy = True
        self.set_status(status_msg, True)

        def worker():
            env_prefix = ["env", "DEBIAN_FRONTEND=noninteractive"]
            use_sudo = os.geteuid() != 0
            if use_sudo:
                full_cmd = ["sudo", "-S", "-k", "-p", ""] + env_prefix + apt_cmd
            else:
                full_cmd = env_prefix + apt_cmd

            output_lines = []
            try:
                proc = subprocess.Popen(
                    full_cmd,
                    stdin=subprocess.PIPE if use_sudo else None,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True
                )
                if use_sudo and proc.stdin is not None:
                    proc.stdin.write(self.sudo_password + "\n")
                    proc.stdin.flush()
                    proc.stdin.close()

                last_line = ""
                for line in proc.stdout:
                    clean = line.strip()
                    if clean:
                        last_line = clean
                        output_lines.append(clean)
                        GLib.idle_add(self.set_status, f"{status_msg} ({last_line})", True)
                proc.wait()
                full_log = "\n".join(output_lines)

                if proc.returncode == 0:
                    already_updated = detect_up_to_date and (
                        "0 upgraded, 0 newly installed" in full_log
                    )
                    final_msg = (
                        "Everything is already up to date."
                        if already_updated
                        else "Operation completed successfully."
                    )
                    GLib.idle_add(self.on_apt_finished, True, final_msg, "", on_complete)
                else:
                    detail = full_log or f"APT exited with code {proc.returncode}."
                    GLib.idle_add(self.on_apt_finished, False, f"APT error (code {proc.returncode}).", detail, on_complete)
            except Exception as e:
                GLib.idle_add(self.on_apt_finished, False, f"Execution error: {e}", str(e), on_complete)

        threading.Thread(target=worker, daemon=True).start()

    def on_apt_finished(self, success, message, error_details, on_complete=None):
        self.is_busy = False
        self.set_status(message, False)
        self.refresh_installed_packages(initial=False)
        if not success and error_details:
            self.show_error_dialog(message, error_details)
        if callable(on_complete):
            on_complete(success)


if __name__ == "__main__":
    sudo_pass = prompt_startup_password()
    if sudo_pass is None:
        sys.exit(1)

    win = GatoStore(sudo_password=sudo_pass)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
