#!/usr/bin/env python3
import difflib
import os
import subprocess
import threading
import urllib.error
import urllib.request

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

LOCAL_NOW_PATH = "/usr/share/OH-Tools/updater/now.txt"
SOURCES_LIST_PATH = "/etc/apt/sources.list"
OS_RELEASE_PATH = "/etc/os-release"

GITHUB_RAW_URL = (
    "https://raw.githubusercontent.com/BinWorm256/OpenHash-Tools/main/updater/now.txt"
)


def parse_now_format(content: str) -> dict:
    """
    Parse now.txt while preserving its structure:
    repos:
    <lines...>

    os.r:
    <lines...>
    """
    sections = {"repos": [], "os.r": []}
    current_section = None

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line == "repos:":
            current_section = "repos"
            continue
        if line == "os.r:":
            current_section = "os.r"
            continue

        if current_section is not None and line != "":
            sections[current_section].append(line)

    return sections


def format_now_content(repos_lines: list, os_r_lines: list) -> str:
    """Rebuild the file content keeping the exact now.txt structure."""
    parts = ["repos:"]
    parts.extend(repos_lines)
    parts.append("")
    parts.append("os.r:")
    parts.extend(os_r_lines)
    parts.append("")
    return "\n".join(parts)


def build_section_diff(section_name: str, old_lines: list, new_lines: list) -> str:
    """Create a readable visual summary of line changes for a section."""
    diff = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"{section_name} (local)",
            tofile=f"{section_name} (remote)",
            lineterm="",
        )
    )
    if not diff:
        return f"[{section_name}] No changes detected.\n"

    formatted = [f"=== {section_name} changes ==="]
    for line in diff:
        if line.startswith("---") or line.startswith("+++") or line.startswith("@@"):
            continue
        if line.startswith("-"):
            formatted.append(f"  - Removed: {line[1:]}")
        elif line.startswith("+"):
            formatted.append(f"  + Added:   {line[1:]}")
    formatted.append("")
    return "\n".join(formatted)


class PasswordDialog(Gtk.Dialog):
    def __init__(self, parent=None):
        super().__init__(
            title="Authentication Required - OpenHash Updater",
            transient_for=parent,
            flags=0,
        )
        self.add_buttons(
            Gtk.STOCK_CANCEL,
            Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK,
            Gtk.ResponseType.OK,
        )
        self.set_default_response(Gtk.ResponseType.OK)
        self.set_border_width(12)
        self.set_modal(True)

        box = self.get_content_area()
        box.set_spacing(8)

        label = Gtk.Label(
            label="Enter your user password to apply system changes:"
        )
        label.set_xalign(0)
        box.add(label)

        self.entry = Gtk.PasswordEntry() if hasattr(Gtk, "PasswordEntry") else Gtk.Entry()
        if isinstance(self.entry, Gtk.Entry):
            self.entry.set_visibility(False)
            self.entry.set_activates_default(True)
        box.add(self.entry)

        self.show_all()

    def get_password(self) -> str:
        return self.entry.get_text()


class ChangesSummaryDialog(Gtk.Dialog):
    """Visual summary of detected changes before applying them."""

    def __init__(self, parent, summary_text: str):
        super().__init__(
            title="Detected Changes Summary - OpenHash Updater",
            transient_for=parent,
            flags=0,
        )
        self.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "Apply Changes",
            Gtk.ResponseType.OK,
        )
        self.set_default_response(Gtk.ResponseType.OK)
        self.set_default_size(620, 360)
        self.set_border_width(12)
        self.set_modal(True)

        box = self.get_content_area()
        box.set_spacing(8)

        info_label = Gtk.Label(
            label="The following differences were found between local now.txt and GitHub:"
        )
        info_label.set_xalign(0)
        box.add(info_label)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)

        text_view = Gtk.TextView()
        text_view.set_editable(False)
        text_view.set_cursor_visible(False)
        text_view.set_monospace(True)
        text_view.get_buffer().set_text(summary_text)

        scrolled.add(text_view)
        box.add(scrolled, expand=True, fill=True, padding=0)

        self.show_all()


class UpdaterWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="OpenHash GNU/Linux - Updater")
        self.set_default_size(680, 450)
        self.set_border_width(14)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(vbox)

        header = Gtk.Label()
        header.set_markup("<b>OpenHash GNU/Linux — Repository &amp; System Updater</b>")
        header.set_xalign(0)
        vbox.pack_start(header, False, False, 0)

        self.status_label = Gtk.Label(label="Status: Waiting for authentication...")
        self.status_label.set_xalign(0)
        vbox.pack_start(self.status_label, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)

        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_cursor_visible(False)
        self.log_view.set_monospace(True)
        self.log_buffer = self.log_view.get_buffer()

        scrolled.add(self.log_view)
        vbox.pack_start(scrolled, True, True, 0)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_box.set_halign(Gtk.Align.END)

        self.retry_btn = Gtk.Button(label="Retry")
        self.retry_btn.set_sensitive(False)
        self.retry_btn.connect("clicked", self.on_retry_clicked)
        btn_box.pack_start(self.retry_btn, False, False, 0)

        self.close_btn = Gtk.Button(label="Close")
        self.close_btn.connect("clicked", lambda *_: Gtk.main_quit())
        btn_box.pack_start(self.close_btn, False, False, 0)

        vbox.pack_start(btn_box, False, False, 0)

        self.connect("destroy", Gtk.main_quit)
        self.show_all()

        # Ask for password right at startup
        GLib.idle_add(self.authenticate_and_run)

    def append_log(self, text: str):
        end_iter = self.log_buffer.get_end_iter()
        self.log_buffer.insert(end_iter, text + "\n")
        mark = self.log_buffer.create_mark(None, end_iter, False)
        self.log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def set_status(self, text: str):
        self.status_label.set_text(f"Status: {text}")

    def authenticate_and_run(self):
        check = subprocess.run(
            ["sudo", "-n", "true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if check.returncode == 0:
            self.start_check_thread()
            return False

        while True:
            dialog = PasswordDialog(self)
            response = dialog.run()
            password = dialog.get_password()
            dialog.destroy()

            if response != Gtk.ResponseType.OK:
                self.set_status("Authentication cancelled")
                self.append_log("[!] Authentication cancelled. No changes were made.")
                self.retry_btn.set_sensitive(True)
                return False

            proc = subprocess.run(
                ["sudo", "-S", "-v"],
                input=(password + "\n").encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if proc.returncode == 0:
                self.append_log("[+] Password verified.")
                self.start_check_thread()
                return False
            else:
                self.append_log("[!] Incorrect password. Please try again.")

    def on_retry_clicked(self, _btn):
        self.retry_btn.set_sensitive(False)
        self.log_buffer.set_text("")
        self.authenticate_and_run()

    def start_check_thread(self):
        self.retry_btn.set_sensitive(False)
        self.set_status("Checking for updates...")
        thread = threading.Thread(target=self.run_check_process, daemon=True)
        thread.start()

    def write_root_file(self, dest_path: str, content: str):
        """Write a protected system file using sudo tee, creating a .oh-bak backup."""
        if os.path.exists(dest_path):
            backup_path = f"{dest_path}.oh-bak"
            subprocess.run(["sudo", "cp", dest_path, backup_path], check=True)

        subprocess.run(
            ["sudo", "tee", dest_path],
            input=content.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            check=True,
        )

    def ensure_local_now_dir(self):
        parent_dir = os.path.dirname(LOCAL_NOW_PATH)
        if parent_dir and not os.path.exists(parent_dir):
            subprocess.run(["sudo", "mkdir", "-p", parent_dir], check=True)

    def run_apt_update(self):
        """Run apt-get update and stream output to the log view."""
        GLib.idle_add(self.set_status, "Running apt-get update...")
        GLib.idle_add(self.append_log, "[*] Running 'sudo apt-get update'...")

        proc = subprocess.Popen(
            ["sudo", "apt-get", "update"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            clean = line.rstrip()
            if clean:
                GLib.idle_add(self.append_log, f"    {clean}")

        return_code = proc.wait()
        if return_code != 0:
            raise subprocess.CalledProcessError(return_code, ["sudo", "apt-get", "update"])

        GLib.idle_add(self.append_log, "[+] 'apt-get update' completed successfully.")

    def run_check_process(self):
        try:
            GLib.idle_add(self.append_log, f"[*] Reading local file: {LOCAL_NOW_PATH}")
            if not os.path.exists(LOCAL_NOW_PATH):
                raise FileNotFoundError(f"Local file not found: {LOCAL_NOW_PATH}")

            with open(LOCAL_NOW_PATH, "r", encoding="utf-8") as f:
                local_raw = f.read()

            local_data = parse_now_format(local_raw)

            GLib.idle_add(self.append_log, f"[*] Fetching remote file: {GITHUB_RAW_URL}")
            req = urllib.request.Request(
                GITHUB_RAW_URL,
                headers={"User-Agent": "OpenHash-Updater/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                remote_raw = resp.read().decode("utf-8")

            remote_data = parse_now_format(remote_raw)

            repos_changed = local_data["repos"] != remote_data["repos"]
            os_r_changed = local_data["os.r"] != remote_data["os.r"]

            if not repos_changed and not os_r_changed:
                GLib.idle_add(self.append_log, "[=] Everything matches. No updates needed.")
                GLib.idle_add(self.set_status, "Up to date (no changes)")
                GLib.idle_add(self.retry_btn.set_sensitive, True)
                return

            summary_parts = []
            if repos_changed:
                summary_parts.append(
                    build_section_diff("repos", local_data["repos"], remote_data["repos"])
                )
            if os_r_changed:
                summary_parts.append(
                    build_section_diff("os.r", local_data["os.r"], remote_data["os.r"])
                )
            summary_text = "\n".join(summary_parts).strip()

            user_confirmed = threading.Event()
            decision = {"apply": False}

            def prompt_summary():
                dialog = ChangesSummaryDialog(self, summary_text)
                resp = dialog.run()
                dialog.destroy()
                decision["apply"] = resp == Gtk.ResponseType.OK
                user_confirmed.set()
                return False

            GLib.idle_add(self.set_status, "Reviewing detected changes...")
            GLib.idle_add(prompt_summary)
            user_confirmed.wait()

            if not decision["apply"]:
                GLib.idle_add(self.append_log, "[!] Update cancelled by user after reviewing changes.")
                GLib.idle_add(self.set_status, "Cancelled (no changes applied)")
                GLib.idle_add(self.retry_btn.set_sensitive, True)
                return

            GLib.idle_add(self.set_status, "Applying changes...")

            if repos_changed:
                GLib.idle_add(self.append_log, "[!] Updating /etc/apt/sources.list...")
                sources_content = "\n".join(remote_data["repos"]) + "\n"
                self.write_root_file(SOURCES_LIST_PATH, sources_content)
                GLib.idle_add(self.append_log, "[+] /etc/apt/sources.list updated.")

            if os_r_changed:
                GLib.idle_add(self.append_log, "[!] Updating /etc/os-release...")
                os_release_content = "\n".join(remote_data["os.r"]) + "\n"
                self.write_root_file(OS_RELEASE_PATH, os_release_content)
                GLib.idle_add(self.append_log, "[+] /etc/os-release updated.")

            GLib.idle_add(self.append_log, f"[*] Syncing {LOCAL_NOW_PATH} with GitHub...")
            self.ensure_local_now_dir()
            updated_now_text = format_now_content(remote_data["repos"], remote_data["os.r"])
            self.write_root_file(LOCAL_NOW_PATH, updated_now_text)
            GLib.idle_add(self.append_log, f"[+] {LOCAL_NOW_PATH} updated.")

            if repos_changed:
                self.run_apt_update()

            GLib.idle_add(self.set_status, "Update completed successfully")
            GLib.idle_add(self.retry_btn.set_sensitive, True)

        except urllib.error.URLError as e:
            GLib.idle_add(self.append_log, f"[X] Network error fetching GitHub file: {e}")
            GLib.idle_add(self.set_status, "Network error")
            GLib.idle_add(self.retry_btn.set_sensitive, True)
        except subprocess.CalledProcessError as e:
            GLib.idle_add(self.append_log, f"[X] Privileged command failed: {e}")
            GLib.idle_add(self.set_status, "Command error")
            GLib.idle_add(self.retry_btn.set_sensitive, True)
        except Exception as e:
            GLib.idle_add(self.append_log, f"[X] Unexpected error: {e}")
            GLib.idle_add(self.set_status, "Error")
            GLib.idle_add(self.retry_btn.set_sensitive, True)


def main():
    app = UpdaterWindow()
    Gtk.main()


if __name__ == "__main__":
    main()
