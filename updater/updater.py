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
OH_OS_RELEASE_STORE = "/usr/share/OH-Tools/updater/os-release.oh"
OH_SOURCES_PATH = "/etc/apt/sources.list.d/openhash.list"
MAIN_SOURCES_PATH = "/etc/apt/sources.list"
OS_RELEASE_PATH = "/etc/os-release"
APT_HOOK_PATH = "/etc/apt/apt.conf.d/99openhash-os-release"

GITHUB_RAW_URL = (
    "https://raw.githubusercontent.com/BinWorm256/OpenHash-Tools/main/updater/now.txt"
)

APT_HOOK_CONTENT = """DPkg::Post-Invoke {
    "if [ -f /usr/share/OH-Tools/updater/os-release.oh ] && ! cmp -s /usr/share/OH-Tools/updater/os-release.oh /etc/os-release; then install -m 644 /usr/share/OH-Tools/updater/os-release.oh /etc/os-release; fi";
};
"""


def parse_now_format(content: str) -> dict:
    """Parse now.txt while keeping its exact visible structure."""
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
        if current_section is not None and line:
            sections[current_section].append(line)

    return sections


def format_now_content(repos_lines: list[str], os_r_lines: list[str]) -> str:
    """Rebuild now.txt content preserving section order and spacing."""
    lines = ["repos:", *repos_lines, "", "os.r:", *os_r_lines, ""]
    return "\n".join(lines)


def build_section_diff(section_name: str, old_lines: list[str], new_lines: list[str]) -> str:
    """Build a readable summary of added and removed lines for a section."""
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

    output = [f"=== {section_name} changes ==="]
    for line in diff:
        if line.startswith(("---", "+++", "@@")):
            continue
        if line.startswith("-"):
            output.append(f"  - Removed: {line[1:]}")
        elif line.startswith("+"):
            output.append(f"  + Added:   {line[1:]}")
    output.append("")
    return "\n".join(output)


class PasswordDialog(Gtk.Dialog):
    def __init__(self, parent: Gtk.Window | None = None):
        super().__init__(
            title="Authentication Required - OpenHash Updater",
            transient_for=parent,
            modal=True,
            flags=0,
        )
        self.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "OK",
            Gtk.ResponseType.OK,
        )
        self.set_default_response(Gtk.ResponseType.OK)
        self.set_border_width(12)

        box = self.get_content_area()
        box.set_spacing(8)

        label = Gtk.Label(label="Enter your user password to apply system changes:")
        label.set_xalign(0.0)
        box.pack_start(label, False, False, 0)

        if hasattr(Gtk, "PasswordEntry"):
            self.entry = Gtk.PasswordEntry()
            self.entry.set_activates_default(True)
        else:
            self.entry = Gtk.Entry()
            self.entry.set_visibility(False)
            self.entry.set_activates_default(True)

        box.pack_start(self.entry, False, False, 0)
        self.show_all()

    def get_password(self) -> str:
        return self.entry.get_text()


class ChangesSummaryDialog(Gtk.Dialog):
    def __init__(self, parent: Gtk.Window, summary_text: str):
        super().__init__(
            title="Detected Changes Summary - OpenHash Updater",
            transient_for=parent,
            modal=True,
            flags=0,
        )
        self.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "Apply Changes",
            Gtk.ResponseType.OK,
        )
        self.set_default_response(Gtk.ResponseType.OK)
        self.set_default_size(640, 380)
        self.set_border_width(12)

        box = self.get_content_area()
        box.set_spacing(8)

        info_label = Gtk.Label(
            label="The following differences were found between local now.txt and GitHub:"
        )
        info_label.set_xalign(0.0)
        box.pack_start(info_label, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        text_view = Gtk.TextView()
        text_view.set_editable(False)
        text_view.set_cursor_visible(False)
        text_view.set_monospace(True)
        text_view.get_buffer().set_text(summary_text)

        scrolled.add(text_view)
        box.pack_start(scrolled, True, True, 0)

        self.show_all()


class UpdaterWindow(Gtk.Window):
    def __init__(self):
        super().__init__(title="OpenHash GNU/Linux - Updater")
        self.set_default_size(700, 460)
        self.set_border_width(14)

        self._closing = False
        self._pending_event: threading.Event | None = None

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(vbox)

        header = Gtk.Label()
        header.set_markup("<b>OpenHash GNU/Linux — Repository &amp; System Updater</b>")
        header.set_xalign(0.0)
        vbox.pack_start(header, False, False, 0)

        self.status_label = Gtk.Label(label="Status: Waiting for authentication...")
        self.status_label.set_xalign(0.0)
        vbox.pack_start(self.status_label, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        self.log_view = Gtk.TextView()
        self.log_view.set_editable(False)
        self.log_view.set_cursor_visible(False)
        self.log_view.set_monospace(True)
        self.log_buffer = self.log_view.get_buffer()

        scrolled.add(self.log_view)
        vbox.pack_start(scrolled, True, True, 0)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_box.set_halign(Gtk.Align.END)

        self.upgrade_btn = Gtk.Button(label="Full Upgrade")
        self.upgrade_btn.set_sensitive(False)
        self.upgrade_btn.connect("clicked", self.on_full_upgrade_clicked)
        btn_box.pack_start(self.upgrade_btn, False, False, 0)

        self.retry_btn = Gtk.Button(label="Retry")
        self.retry_btn.set_sensitive(False)
        self.retry_btn.connect("clicked", self.on_retry_clicked)
        btn_box.pack_start(self.retry_btn, False, False, 0)

        self.close_btn = Gtk.Button(label="Close")
        self.close_btn.connect("clicked", lambda *_: self.on_close_requested())
        btn_box.pack_start(self.close_btn, False, False, 0)

        vbox.pack_start(btn_box, False, False, 0)

        self.connect("destroy", self.on_destroy)
        self.show_all()

        GLib.idle_add(self.authenticate_and_run)

    def on_close_requested(self):
        self.destroy()

    def on_destroy(self, _widget):
        self._closing = True
        if self._pending_event is not None:
            self._pending_event.set()
        Gtk.main_quit()

    def append_log(self, text: str):
        if self._closing:
            return
        end_iter = self.log_buffer.get_end_iter()
        self.log_buffer.insert(end_iter, text + "\n")
        mark = self.log_buffer.create_mark(None, end_iter, False)
        self.log_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def set_status(self, text: str):
        if not self._closing:
            self.status_label.set_text(f"Status: {text}")

    def set_controls_busy(self, busy: bool):
        if self._closing:
            return
        self.upgrade_btn.set_sensitive(not busy)
        self.retry_btn.set_sensitive(not busy)
        self.close_btn.set_sensitive(not busy)

    def authenticate_and_run(self):
        if self._closing:
            return False

        check = subprocess.run(
            ["sudo", "-n", "true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if check.returncode == 0:
            self.start_check_thread()
            return False

        while not self._closing:
            dialog = PasswordDialog(self)
            response = dialog.run()
            password = dialog.get_password()
            dialog.destroy()

            if self._closing:
                return False

            if response != Gtk.ResponseType.OK:
                self.set_status("Authentication cancelled")
                self.append_log("[!] Authentication cancelled. No changes were made.")
                self.retry_btn.set_sensitive(True)
                self.close_btn.set_sensitive(True)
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

            self.append_log("[!] Incorrect password. Please try again.")

        return False

    def on_retry_clicked(self, _btn):
        self.log_buffer.set_text("")
        self.authenticate_and_run()

    def on_full_upgrade_clicked(self, _btn):
        confirm = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            flags=0,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text="Run Full Upgrade?",
        )
        confirm.format_secondary_text(
            "This will run 'apt-get -y full-upgrade' across installed system packages."
        )
        response = confirm.run()
        confirm.destroy()

        if response != Gtk.ResponseType.OK or self._closing:
            self.append_log("[!] Full upgrade cancelled by user.")
            return

        self.set_controls_busy(True)
        self.set_status("Running full upgrade...")
        threading.Thread(target=self.run_full_upgrade_process, daemon=True).start()

    def start_check_thread(self):
        self.set_controls_busy(True)
        self.set_status("Checking for updates...")
        threading.Thread(target=self.run_check_process, daemon=True).start()

    def write_root_file(self, dest_path: str, content: str, backup: bool = True):
        parent_dir = os.path.dirname(dest_path)
        if parent_dir and not os.path.exists(parent_dir):
            subprocess.run(["sudo", "mkdir", "-p", parent_dir], check=True)

        if backup and os.path.exists(dest_path):
            subprocess.run(["sudo", "cp", dest_path, f"{dest_path}.oh-bak"], check=True)

        subprocess.run(
            ["sudo", "tee", dest_path],
            input=content.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            check=True,
        )

    def cleanup_legacy_sources_list(self, repo_lines: list[str]):
        if not os.path.exists(MAIN_SOURCES_PATH):
            return
        with open(MAIN_SOURCES_PATH, "r", encoding="utf-8") as f:
            existing_lines = f.read().splitlines()

        repo_set = {line.strip() for line in repo_lines}
        filtered = [line for line in existing_lines if line.strip() not in repo_set]

        if filtered != existing_lines:
            new_content = "\n".join(filtered) + ("\n" if filtered else "")
            self.write_root_file(MAIN_SOURCES_PATH, new_content, backup=True)
            GLib.idle_add(
                self.append_log,
                "[*] Cleaned migrated OpenHash entries from /etc/apt/sources.list.",
            )

    def ensure_os_release_protection(self, os_r_lines: list[str]):
        os_release_content = "\n".join(os_r_lines) + "\n"
        self.write_root_file(OH_OS_RELEASE_STORE, os_release_content, backup=False)
        self.write_root_file(OS_RELEASE_PATH, os_release_content, backup=True)
        self.write_root_file(APT_HOOK_PATH, APT_HOOK_CONTENT, backup=False)

    def run_apt_update(self):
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

    def run_full_upgrade_process(self):
        try:
            GLib.idle_add(
                self.append_log,
                "[*] Running 'sudo DEBIAN_FRONTEND=noninteractive apt-get -y full-upgrade'...",
            )
            env = os.environ.copy()
            env["DEBIAN_FRONTEND"] = "noninteractive"

            proc = subprocess.Popen(
                [
                    "sudo",
                    "env",
                    "DEBIAN_FRONTEND=noninteractive",
                    "apt-get",
                    "-y",
                    "-o",
                    "Dpkg::Options::=--force-confdef",
                    "-o",
                    "Dpkg::Options::=--force-confold",
                    "full-upgrade",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                clean = line.rstrip()
                if clean:
                    GLib.idle_add(self.append_log, f"    {clean}")

            return_code = proc.wait()
            if return_code != 0:
                raise subprocess.CalledProcessError(return_code, ["apt-get", "full-upgrade"])

            GLib.idle_add(self.append_log, "[+] Full upgrade completed successfully.")
            GLib.idle_add(self.set_status, "Full upgrade completed")
        except subprocess.CalledProcessError as e:
            GLib.idle_add(self.append_log, f"[X] Full upgrade failed: {e}")
            GLib.idle_add(self.set_status, "Full upgrade error")
        except Exception as e:
            GLib.idle_add(self.append_log, f"[X] Unexpected error during full upgrade: {e}")
            GLib.idle_add(self.set_status, "Error")
        finally:
            GLib.idle_add(self.set_controls_busy, False)

    def run_check_process(self):
        try:
            GLib.idle_add(self.append_log, f"[*] Reading local file: {LOCAL_NOW_PATH}")
            if not os.path.exists(LOCAL_NOW_PATH):
                raise FileNotFoundError(f"Local file not found: {LOCAL_NOW_PATH}")

            with open(LOCAL_NOW_PATH, "r", encoding="utf-8") as f:
                local_data = parse_now_format(f.read())

            GLib.idle_add(self.append_log, f"[*] Fetching remote file: {GITHUB_RAW_URL}")
            req = urllib.request.Request(
                GITHUB_RAW_URL,
                headers={"User-Agent": "OpenHash-Updater/1.0"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                remote_data = parse_now_format(resp.read().decode("utf-8"))

            if self._closing:
                return

            repos_changed = local_data["repos"] != remote_data["repos"]
            os_r_changed = local_data["os.r"] != remote_data["os.r"]

            if not repos_changed and not os_r_changed:
                GLib.idle_add(self.append_log, "[=] Everything matches. No updates needed.")
                GLib.idle_add(self.set_status, "Up to date (no changes)")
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
            self._pending_event = user_confirmed
            decision = {"apply": False}

            def prompt_summary():
                if self._closing:
                    user_confirmed.set()
                    return False
                dialog = ChangesSummaryDialog(self, summary_text)
                resp = dialog.run()
                dialog.destroy()
                decision["apply"] = (not self._closing) and (resp == Gtk.ResponseType.OK)
                user_confirmed.set()
                return False

            GLib.idle_add(self.set_status, "Reviewing detected changes...")
            GLib.idle_add(prompt_summary)
            user_confirmed.wait()
            self._pending_event = None

            if self._closing or not decision["apply"]:
                GLib.idle_add(self.append_log, "[!] Update cancelled by user after reviewing changes.")
                GLib.idle_add(self.set_status, "Cancelled (no changes applied)")
                return

            GLib.idle_add(self.set_status, "Applying changes...")

            if repos_changed:
                GLib.idle_add(self.append_log, f"[!] Updating {OH_SOURCES_PATH}...")
                sources_content = "\n".join(remote_data["repos"]) + "\n"
                self.write_root_file(OH_SOURCES_PATH, sources_content, backup=True)
                self.cleanup_legacy_sources_list(local_data["repos"])
                GLib.idle_add(self.append_log, f"[+] {OH_SOURCES_PATH} updated.")

            if os_r_changed:
                GLib.idle_add(self.append_log, "[!] Updating /etc/os-release and APT persistence hook...")
                self.ensure_os_release_protection(remote_data["os.r"])
                GLib.idle_add(self.append_log, "[+] /etc/os-release and APT hook updated.")

            GLib.idle_add(self.append_log, f"[*] Syncing {LOCAL_NOW_PATH} with GitHub...")
            updated_now_text = format_now_content(remote_data["repos"], remote_data["os.r"])
            self.write_root_file(LOCAL_NOW_PATH, updated_now_text, backup=False)
            GLib.idle_add(self.append_log, f"[+] {LOCAL_NOW_PATH} updated.")

            if repos_changed:
                self.run_apt_update()

            GLib.idle_add(self.set_status, "Update completed successfully")

        except urllib.error.URLError as e:
            GLib.idle_add(self.append_log, f"[X] Network error fetching GitHub file: {e}")
            GLib.idle_add(self.set_status, "Network error")
        except subprocess.CalledProcessError as e:
            GLib.idle_add(self.append_log, f"[X] Privileged command failed: {e}")
            GLib.idle_add(self.set_status, "Command error")
        except Exception as e:
            GLib.idle_add(self.append_log, f"[X] Unexpected error: {e}")
            GLib.idle_add(self.set_status, "Error")
        finally:
            GLib.idle_add(self.set_controls_busy, False)


def main():
    UpdaterWindow()
    Gtk.main()


if __name__ == "__main__":
    main()
