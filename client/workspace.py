"""Desktop workspace views over the existing Session and protocol.

Only the UI thread uses Tk. Network commands are submitted through Session.
The evidence screens deliberately distinguish saved lab artifacts from live state.
"""
from collections import deque
import csv
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from shared.tls import ROOT
from shared.avatar import decode_avatar

NAVY, NAV2, BLUE, ICE, WHITE = "#102342", "#1b3558", "#1959d2", "#f3f6fb", "#ffffff"
PALE, LINE, MUTED, LIGHT = "#e7efff", "#d4dfed", "#536680", "#bbd0ea"
GREEN, GREEN_BG, AMBER, AMBER_BG, RED = "#087f69", "#dcf7ef", "#9b5a0d", "#fff2d7", "#ad3427"
FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans"
MONO = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
INVITATION = re.compile(r"\[LANTalk group invitation: ([A-Za-z0-9_]{1,32})\]")
USER = re.compile(r"[A-Za-z0-9_]{3,32}")
GROUP = re.compile(r"[A-Za-z0-9_]{1,32}")
SAFE_OPEN = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".txt", ".csv", ".wav", ".mp3", ".m4a", ".pcap", ".pcapng"}


def frame(parent, bg=WHITE, **kwargs):
    return tk.Frame(parent, bg=bg, **kwargs)


def label(parent, text="", size=10, color=NAVY, bold=False, **kwargs):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=(FONT, size, "bold" if bold else "normal"), **kwargs)


def btn(parent, text, command, primary=False):
    bg, fg = (BLUE, WHITE) if primary else (PALE, BLUE)
    w = tk.Button(parent, text=text, command=command, font=(FONT, 10, "bold"), bg=bg, fg=fg,
                  activebackground="#c5d9ff", activeforeground=NAVY, padx=12, pady=7,
                  bd=0, highlightthickness=0, relief="flat", cursor="hand2")
    w.bind("<Enter>", lambda e: e.widget.configure(bg="#3475ed" if primary else "#d8e5fc")
           if e.widget["state"] == "normal" else None)
    w.bind("<Leave>", lambda e: e.widget.configure(bg=bg))
    return w


def field(parent, value="", width=18):
    e = tk.Entry(parent, font=(FONT, 11), bg=WHITE, fg=NAVY, relief="flat",
                 highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE, width=width)
    e.insert(0, str(value))
    return e


def panel(parent, title, subtitle="", fill="both", expand=True):
    c = frame(parent, WHITE, highlightthickness=1, highlightbackground=LINE, padx=16, pady=13)
    c.pack(fill=fill, expand=expand, pady=(0, 12))
    label(c, title, 15, NAVY, True).pack(anchor="w")
    if subtitle:
        label(c, subtitle, 10, MUTED, wraplength=600, justify="left").pack(anchor="w", pady=(3, 10))
    return c


def line(parent):
    frame(parent, LINE, height=1).pack(fill="x", pady=7)


def kv(parent, key, value):
    row = frame(parent, parent["bg"])
    row.pack(fill="x", pady=4)
    label(row, key, 10, MUTED).pack(side="left", anchor="w")
    out = label(row, str(value), 10, NAVY, True, justify="right", wraplength=470)
    out.pack(side="right", anchor="e")
    return out


def pretty_bytes(n):
    if n < 1024:
        return f"{n:,} B"
    if n < 1024 ** 2:
        return f"{n / 1024:.1f} KiB"
    return f"{n / 1024 ** 2:.2f} MiB"


def performance_rows(path):
    """Read measured CSV fields; keep feedback and load conditions distinct."""
    with Path(path).open(encoding="utf-8", newline="") as h:
        for r in csv.DictReader(h):
            kind = r.get("kind", "")
            condition = r.get("condition") or (
                r.get("clients", "") + " clients" if kind == "chat"
                else {"typing": "Typing feedback", "read": "Read feedback"}.get(kind, "")
            )
            mean = r.get("mean_ms") or r.get("latency_mean_ms")
            p95 = r.get("p95_ms") or r.get("latency_p95_ms")
            if condition and mean and p95:
                yield condition, r.get("run", ""), float(mean), float(p95), r.get("failed", "")


def _open_path(path):
    """Open a user-selected safe file or its parent, never execute attachments."""
    path = Path(path).resolve()
    if not path.exists():
        raise FileNotFoundError(path)
    if path.is_file() and path.suffix.lower() not in SAFE_OPEN:
        path = path.parent
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def message_text(row):
    return str(row.get("text", ""))


def invitation_name(body):
    m = INVITATION.fullmatch(body)
    return m.group(1) if m else None


def write_history(path, conversation, rows, fmt):
    """Export only records actually loaded by the client."""
    rows = sorted(rows, key=lambda m: (m.get("created_at", ""), m.get("message_id", "")))
    with Path(path).open("w", encoding="utf-8", newline="") as h:
        if fmt == "csv":
            keys = ["created_at", "sender", "message_id", "text", "source", "status"]
            writer = csv.DictWriter(h, fieldnames=keys, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: row.get(k, "") for k in keys})
        else:
            h.write(f"LANTalk — {conversation}\nExport of loaded messages\n\n")
            for row in rows:
                h.write(f"{row.get('created_at','')}  {row.get('sender','')}\n{row.get('text','')}\n\n")
    return len(rows)


def normalized_avatar(path):
    """Downsample local images into the bounded canonical wire representation."""
    from PIL import Image, ImageOps
    with Image.open(path) as original:
        if original.width * original.height > 24_000_000:
            raise ValueError("Photo is too large to preview safely")
        img = ImageOps.exif_transpose(original).convert("RGBA")
        img.info.clear()
        img.thumbnail((96, 96), Image.Resampling.LANCZOS)
        for size in (96, 80, 64, 48):
            img.thumbnail((size, size), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="PNG", optimize=True)
            if len(out.getvalue()) <= 24 * 1024:
                return out.getvalue()
    raise ValueError("Could not reduce the photo to the avatar size limit")


class WorkspaceUI:
    """Mixin used by Desktop. Session objects are unchanged except avatar API."""

    NAV = (
        ("WORKSPACE", (("chats", "◉", "Chats"), ("contacts", "●", "Contacts"),
                       ("groups", "▦", "Groups"), ("history", "◷", "Message history"),
                       ("files", "⇅", "File transfers"), ("activity", "≡", "Session activity"))),
        ("NETWORK & INSIGHTS", (("security", "◆", "Connection & security"),
                               ("network", "⌘", "Network evidence"),
                               ("performance", "▥", "Performance insights"))),
        ("ACCOUNT", (("profile", "◎", "My profile"), ("settings", "⚙", "Settings"))),
    )

    def release_workspace(self):
        # Tk-owned images, widget references and view closures are released on the Tk thread.
        self._page_refresh = None
        self._images = []
        self._page_images = []
        self._chat_avatar_image = None
        self._chat_avatar_key = None
        self._last_presence = None
        self._avatar_cache = {}
        self._avatar_requested = {}
        self._selected_message = None
        self._reply = None
        self._invite_wait = None
        self._invite_queue = deque()
        self._events = deque(maxlen=200)
        self._pings = deque(maxlen=40)
        self._transfer_archive = {}
        self._last_tick = 0
        self._manual_ping = False
        self._presence_known = False
        self._last_transfer_states = {}
        self._inline_signature = None
        self._inline_images = []
        self._refresh_signature = None
        self._named_views = {}
        self._nav_buttons = {}
        self.active_page = "chats"

    def build_workspace(self, bar, tls, peer):
        self.release_workspace()
        self._tls_version, self._peer = tls, peer
        self._record("LOGIN_OK", "Authenticated TLS session")
        self._workspace = frame(self.root, ICE)
        self._workspace.pack(fill="both", expand=True)
        nav = frame(self._workspace, NAVY, width=218, padx=10, pady=10)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        aqua = self.root.tk.call("tk", "windowingsystem") == "aqua"
        for heading, options in self.NAV:
            label(nav, heading, 10 if aqua else 8, WHITE if aqua else LIGHT, True).pack(anchor="w", padx=5, pady=(9, 2))
            for key, glyph, title in options:
                def activate(event=None, key=key):
                    self.show_page(key)

                # Aqua paints a native button face over the requested dark background.
                options_nav = dict(text=f"{glyph}   {title}", anchor="w", bg=NAVY, fg=LIGHT,
                                   font=(FONT, 11 if aqua else 9), bd=0, padx=9, pady=7,
                                   cursor="hand2", relief="flat")
                if aqua:
                    b = tk.Label(nav, **options_nav, takefocus=True, highlightthickness=1,
                                 highlightbackground=NAVY, highlightcolor=WHITE)
                    for sequence in ("<Button-1>", "<Return>", "<space>"):
                        b.bind(sequence, activate)
                else:
                    b = tk.Button(nav, **options_nav, command=activate, highlightthickness=0,
                                  activebackground=NAV2, activeforeground=WHITE)
                b.pack(fill="x", pady=1)
                b.bind("<Enter>", lambda e: e.widget.configure(bg=NAV2))
                b.bind("<Leave>", lambda e, key=key: e.widget.configure(
                    bg=NAV2 if self.active_page == key else NAVY))
                self._nav_buttons[key] = b
        identity = frame(nav, NAV2, padx=8, pady=6)
        identity.pack(side="bottom", fill="x", pady=(9, 0))
        try:
            online_icon = tk.PhotoImage(file=str(Path(__file__).parent / "assets/session-online.png"), master=self.root)
            self._images.append(online_icon)
            label(identity, image=online_icon).pack(side="left", padx=(0, 6))
        except tk.TclError:
            label(identity, "●", 11, "#67dfad", True).pack(side="left")
        ident = frame(identity, NAV2)
        ident.pack(side="left", fill="x", expand=True)
        label(ident, self.user, 11, WHITE, True).pack(anchor="w")
        label(ident, "TLS connected", 8, LIGHT).pack(anchor="w")
        self.chat_area = frame(self._workspace, ICE)
        self.chat_area.pack(side="left", fill="both", expand=True)
        self.page_area = frame(self._workspace, ICE)
        self._nav_buttons["chats"].configure(bg=NAV2, fg=WHITE)
        self._fetch_avatar(self.user, force=True)

    def _record(self, kind, caption):
        self._events.append((datetime.now().strftime("%H:%M:%S"), kind, caption))

    def note_event(self, event):
        k = event.get("type", "")
        if k == "AVATAR":
            name = event.get("username")
            if not name:
                return
            try:
                raw = decode_avatar(event.get("avatar", ""))
            except (ValueError, TypeError):
                return
            self._avatar_cache[name] = raw
            self._avatar_requested[name] = time.monotonic()
            self._record("AVATAR", f"Profile photo received for {name}")
            if name == self.user:
                self._avatar_profile_dirty = True
            return
        labels = {
            "MSG": "Message received" + (" · " + event.get("source", "") if event.get("source") else ""),
            "STORED": "Message committed to server",
            "DELIVERED": "Delivery acknowledged",
            "READ": "Private message read receipt",
            "GROUP_JOINED": "Group membership confirmed",
            "HISTORY_END": "History page received",
            "PONG": "Health probe reply",
            "PING": "Server health probe",
            "ERROR": "Operation rejected — see app status",
            "DISCONNECTED": "Network session closed",
            "ONLINE_LIST": f"Presence snapshot · {len(event.get('users', []))} online",
            "PRESENCE_LOST": "Contact presence unavailable",
        }
        if k in labels:
            # Presence heartbeat repeats; suppress unchanged snapshots.
            if k == "ONLINE_LIST":
                sig = tuple(event.get("users", []))
                if getattr(self, "_last_presence", None) == sig:
                    return
                self._last_presence = sig
            self._record(k, labels[k])

    def _fetch_avatar(self, name, force=False):
        if not self.session or not hasattr(self.session.client, "get_avatar"):
            return
        if force or time.monotonic() - self._avatar_requested.get(name, -9999) > 60:
            self._avatar_requested[name] = time.monotonic()
            self.session.submit("get_avatar", name)

    def _photo(self, raw, size=60):
        if not raw:
            return None
        try:
            from PIL import Image, ImageTk
            im = Image.open(io.BytesIO(raw)).convert("RGBA")
            im.thumbnail((size, size))
            return ImageTk.PhotoImage(im, master=self.root)
        except (ImportError, OSError, tk.TclError, ValueError):
            return None

    def _safe_open(self, path):
        try:
            _open_path(path)
        except (OSError, ValueError) as err:
            messagebox.showerror("Unable to open", str(err), parent=self.root)

    def page_title(self, title, subtitle):
        parent = self._scroll_body
        label(parent, title, 23, NAVY, True).pack(anchor="w")
        label(parent, subtitle, 10, MUTED, wraplength=850, justify="left").pack(anchor="w", pady=(4, 16))
        return parent

    def show_page(self, key):
        if not self.user or self._closed:
            return
        self.active_page = key
        for name, b in self._nav_buttons.items():
            b.configure(bg=NAV2 if name == key else NAVY, fg=WHITE if name == key else LIGHT)
        self._page_refresh = None
        self._page_images = []
        if key == "chats":
            self.page_area.pack_forget()
            self.chat_area.pack(side="left", fill="both", expand=True)
            if getattr(self, "current", None):
                self.dirty = True
            return
        self.chat_area.pack_forget()
        for child in self.page_area.winfo_children():
            child.destroy()
        self.page_area.pack(side="left", fill="both", expand=True)
        canvas = tk.Canvas(self.page_area, bg=ICE, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.page_area, command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(fill="both", expand=True)
        body = frame(canvas, ICE, padx=23, pady=21)
        item = canvas.create_window(0, 0, window=body, anchor="nw")
        body.bind("<Configure>", lambda e, c=canvas: c.configure(scrollregion=c.bbox("all")))
        canvas.bind("<Configure>", lambda e, c=canvas, item=item: c.itemconfigure(item, width=e.width))
        self._scroll_body = body
        actions = {
            "contacts": self.page_contacts, "groups": self.page_groups, "history": self.page_history,
            "files": self.page_files, "activity": self.page_activity, "security": self.page_security,
            "network": self.page_network, "performance": self.page_performance,
            "profile": self.page_profile, "settings": self.page_settings, "media": self.page_media,
        }
        actions.get(key, self.page_contacts)()
        if self._page_refresh:
            self._page_refresh()

    def _known_people(self):
        known = {self.display_name(c) for c in self.rows if c.startswith("p:")}
        return sorted(known | set(self.online))

    def _open_chat(self, name):
        if not USER.fullmatch(name) or name == self.user:
            return
        self.show_page("chats")
        self.select(self.session.client.private_id(name))
        self._fetch_avatar(name)

    def _open_group(self, name):
        if not GROUP.fullmatch(name):
            messagebox.showwarning("Invalid group", "Use 1–32 letters, numbers or underscores.", parent=self.root)
            return
        self.show_page("chats")
        self.session.submit("join", name)

    def page_contacts(self):
        parent = self.page_title("Contacts", "Live LAN presence and previously known private conversations.")
        c = panel(parent, "People on your network", "Contact filter runs locally. Presence unavailable is not assumed offline.")
        search = field(c)
        search.pack(fill="x", pady=(0, 8))
        rows = frame(c)
        rows.pack(fill="both", expand=True)
        sig = None

        def refresh():
            nonlocal sig
            q = search.get().strip().lower()
            names = [n for n in self._known_people() if q in n.lower()]
            state = tuple((n, n in self.online, self._avatar_cache.get(n), self._presence_known) for n in names)
            if sig == (q, state):
                return
            sig = q, state
            for w in rows.winfo_children():
                w.destroy()
            self._page_images = []
            if not names:
                label(rows, "No matching contacts yet. Enter a known username from Chats.", 11, MUTED).pack(pady=15)
            for n in names:
                self._fetch_avatar(n)
                row = frame(rows, WHITE, pady=7)
                row.pack(fill="x")
                img = self._photo(self._avatar_cache.get(n), 40)
                if img:
                    self._page_images.append(img)
                    label(row, image=img).pack(side="left", padx=(0, 10))
                else:
                    initials = frame(row, PALE, width=40, height=40)
                    initials.pack(side="left", padx=(0, 10))
                    initials.pack_propagate(False)
                    label(initials, n[:2].upper(), 13, BLUE, True).pack(expand=True)
                info = frame(row)
                info.pack(side="left", fill="x", expand=True)
                label(info, n, 13, NAVY, True).pack(anchor="w")
                online = n in self.online
                label(info, "Online" if online else "Known · offline" if self._presence_known else "Presence unavailable",
                      10, GREEN if online else MUTED).pack(anchor="w")
                btn(row, "Open chat", lambda n=n: self._open_chat(n), True).pack(side="right")
        self._page_refresh = refresh
        search.bind("<KeyRelease>", lambda _: refresh())

    def page_groups(self):
        p = self.page_title("Groups", "Create or join open groups and invite contacts through private messages.")
        c = panel(p, "Create or join a group", "Names use letters, digits and underscores.")
        name = field(c)
        name.pack(fill="x", pady=5)
        actions = frame(c)
        actions.pack(fill="x", pady=5)
        btn(actions, "Join / create", lambda: self._open_group(name.get().strip()), True).pack(side="left")
        btn(actions, "Create & invite people", lambda: self.invite_dialog(name.get().strip())).pack(side="left", padx=8)
        listing = panel(p, "Your opened groups", "Click a known group to open its conversation.")
        rows = frame(listing)
        rows.pack(fill="x")
        sig = None

        def refresh():
            nonlocal sig
            groups = tuple(c for c in self.rows if c.startswith("g:"))
            if groups == sig:
                return
            sig = groups
            for child in rows.winfo_children():
                child.destroy()
            for cid in groups:
                btn(rows, "# " + cid[2:], lambda cid=cid: (self.show_page("chats"), self.select(cid))).pack(fill="x", pady=3)
            if not groups:
                label(rows, "No group conversation opened in this session.", 10, MUTED).pack(anchor="w")
        self._page_refresh = refresh

    def invite_dialog(self, initial=""):
        win = tk.Toplevel(self.root)
        win.title("Create group and invite")
        win.transient(self.root)
        win.geometry("535x480")
        win.configure(bg=ICE)
        p = panel(win, "Create group & invite", "People choose whether to join; invitations are private messages.")
        e = field(p, initial)
        e.pack(fill="x", pady=5)
        people = self._known_people()
        listbox = tk.Listbox(p, selectmode="multiple", font=(FONT, 11), exportselection=False,
                             bg=WHITE, fg=NAVY, selectbackground=BLUE, selectforeground=WHITE)
        listbox.pack(fill="both", expand=True, pady=7)
        for n in people:
            listbox.insert("end", n + ("  · Online" if n in self.online else "  · Known"))
        label(p, "Select one or more contacts. Anyone can join an open group by name.", 10, MUTED,
              wraplength=470, justify="left").pack(anchor="w")

        def send():
            name = e.get().strip()
            if not GROUP.fullmatch(name):
                messagebox.showwarning("Invalid name", "Use 1–32 letters, numbers or underscores.", parent=win)
                return
            selected = [people[i] for i in listbox.curselection()]
            self._invite_wait = (name, selected)
            self.show_page("chats")
            self.session.submit("join", name)
            win.destroy()

        btn(p, "Create group and send invitations", send, True).pack(fill="x", pady=6)

    def group_joined_ui(self, event):
        if self._invite_wait and event.get("group_id") == self._invite_wait[0]:
            name, targets = self._invite_wait
            self._invite_wait = None
            self._invite_queue.extend((self.session.client.private_id(n), f"[LANTalk group invitation: {name}]")
                                      for n in targets if n != self.user)
            self._record("GROUP_JOINED", f"Open group created; {len(targets)} invitations queued")

    def send_text_to(self, cid, text):
        """Use the one-message-at-a-time existing client, irrespective of current view."""
        if not self.session or not self.user or self.pending or self.loading:
            self.notice.configure(text="Wait for the current message/history request.", fg=AMBER)
            return False
        if not text.strip():
            return False
        # Leave room for returning metadata without risking a frame overflow.
        if len(text.encode("utf-8")) > 60_000:
            self.notice.configure(text="Message is too long.", fg=RED)
            return False
        mid = secrets.token_hex(16)
        self.pending[mid] = (cid, text)
        self.session.submit("message", cid, text, mid)
        return True

    def _chosen_message(self, mid=None):
        if not self.current:
            return None
        rows = self.rows.get(self.current, {})
        if mid is None:
            mid = self._selected_message
        if mid in rows:
            return rows[mid]
        return max(rows.values(), key=lambda r: (r.get("created_at", ""), r.get("message_id", "")), default=None)

    def message_actions(self, mid=None, event=None):
        m = self._chosen_message(mid)
        if not m:
            return
        self._selected_message = m["message_id"]
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Reply as quote", command=lambda: self.reply_message(m))
        menu.add_command(label="Forward copy", command=lambda: self.forward_dialog(m))
        menu.add_command(label="Copy text", command=lambda: self.copy_text(message_text(m)))
        menu.add_command(label="Inspect message", command=lambda: self.inspect_message(m))
        x = event.x_root if event else self.root.winfo_pointerx()
        y = event.y_root if event else self.root.winfo_pointery()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
            menu.destroy()

    def copy_text(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.notice.configure(text="Copied to clipboard.", fg=GREEN)

    def reply_message(self, m):
        self._reply = (self.current, m.get("sender", ""), message_text(m))
        self.reply_banner.configure(text="↩ Replying to " + m.get("sender", "") + ": " + message_text(m)[:90])
        self.reply_box.pack(fill="x", before=self.notice, pady=(0, 4))
        self.compose.focus_set()

    def clear_reply(self):
        self._reply = None
        if hasattr(self, "reply_box") and self.reply_box.winfo_exists():
            self.reply_box.pack_forget()

    def forward_dialog(self, m):
        win = tk.Toplevel(self.root)
        win.title("Forward a copy")
        win.transient(self.root)
        win.geometry("520x400")
        win.configure(bg=ICE)
        c = panel(win, "Forward message", message_text(m)[:120])
        choices = [(self.session.client.private_id(n), n) for n in self._known_people()]
        choices += [(cid, "# " + cid[2:]) for cid in self.rows if cid.startswith("g:")]
        lb = tk.Listbox(c, font=(FONT, 11), exportselection=False)
        lb.pack(fill="both", expand=True)
        for _, name in choices:
            lb.insert("end", name)

        def send():
            pick = lb.curselection()
            if pick and self.send_text_to(choices[pick[0]][0], "[Forwarded] " + message_text(m)):
                win.destroy()
                self.notice.configure(text="Forwarded using normal chat messaging.", fg=GREEN)

        btn(c, "Send forwarded copy", send, True).pack(fill="x", pady=8)

    def inspect_message(self, m):
        win = tk.Toplevel(self.root)
        win.title("Message details")
        win.transient(self.root)
        win.geometry("570x440")
        win.configure(bg=ICE)
        c = panel(win, "Message inspector", "Read-only message metadata and observed receipt state.")
        for key, value in (("Conversation", m.get("conversation_id", self.current)), ("Sender", m.get("sender")),
                           ("Message ID", m.get("message_id")), ("Created", m.get("created_at", "Unavailable")),
                           ("Source", m.get("source", "Local outgoing")), ("Delivery state", m.get("status", "Received"))):
            kv(c, key, value)
        line(c)
        label(c, "Transport is TCP/TLS. Receipt state comes from server acknowledgments.", 10, MUTED, wraplength=480).pack(anchor="w")
        btn(c, "Close", win.destroy).pack(anchor="e", pady=8)

    def page_history(self):
        parent = self.page_title("Message history", "Retrieve older pages from the server and search or export the loaded messages.")
        c = panel(parent, "Conversation history", "Select a conversation, load earlier records, then filter locally.")
        top = frame(c)
        top.pack(fill="x")
        selected = tk.StringVar(value=self.current or "")
        combo = ttk.Combobox(top, textvariable=selected, state="readonly", width=25)
        combo.pack(side="left", padx=(0, 8))
        btn(top, "Load earlier", lambda: self.history() if self.current and self.more.get(self.current) else None).pack(side="left")
        btn(top, "Export loaded chat", self.export_dialog, True).pack(side="right")
        search = field(c)
        search.pack(fill="x", pady=8)
        box = tk.Text(c, height=18, bg=ICE, fg=NAVY, font=(FONT, 10), relief="flat", wrap="word", padx=10, pady=10)
        box.pack(fill="both", expand=True)
        sig = None

        def select(_=None):
            cid = selected.get()
            if cid and cid != self.current:
                self.select(cid)

        def refresh():
            nonlocal sig
            ids = tuple(sorted(self.rows))
            combo.configure(values=ids)
            if self.current and selected.get() != self.current:
                selected.set(self.current)
            q = search.get().casefold()
            rows = sorted(self.rows.get(self.current, {}).values(), key=lambda m: (m.get("created_at", ""), m.get("message_id", "")))
            contents = tuple((m.get("created_at"), m.get("sender"), m.get("text"), m.get("status", m.get("source"))) for m in rows
                             if q in (m.get("text", "") + " " + m.get("sender", "")).casefold())
            if contents == sig:
                return
            sig = contents
            box.configure(state="normal")
            box.delete("1.0", "end")
            for stamp, sender, body, state in contents:
                box.insert("end", f"{stamp or ''}  {sender or ''}  · {state or ''}\n{body}\n\n")
            if not contents:
                box.insert("end", "No loaded matching messages.")
            box.configure(state="disabled")
        combo.bind("<<ComboboxSelected>>", select)
        search.bind("<KeyRelease>", lambda _: refresh())
        self._page_refresh = refresh

    def export_dialog(self):
        if not self.current:
            messagebox.showinfo("Export chat", "Select a conversation first.", parent=self.root)
            return
        path = filedialog.asksaveasfilename(parent=self.root, title="Export loaded messages",
                     initialfile="lantalk_chat.txt", defaultextension=".txt",
                     filetypes=[("Text", "*.txt"), ("CSV", "*.csv")])
        if not path:
            return
        try:
            fmt = "csv" if Path(path).suffix.lower() == ".csv" else "txt"
            count = write_history(path, self.current, self.rows.get(self.current, {}).values(), fmt)
            messagebox.showinfo("Export complete", f"Exported {count} loaded messages.", parent=self.root)
        except OSError as exc:
            messagebox.showerror("Export failed", str(exc), parent=self.root)

    def transfer_snapshot(self, item):
        return {"id": item.id, "name": item.name, "peer": item.peer, "incoming": item.incoming,
                "size": item.size, "done": item.done, "state": item.state, "detail": item.detail,
                "path": str(item.path) if item.path and item.state == "saved" else None, "sha256": item.sha256}

    def record_transfer(self, item):
        state = item.state
        if self._last_transfer_states.get(item.id) != state:
            self._last_transfer_states[item.id] = state
            self._record("FILE", f"{'Incoming' if item.incoming else 'Outgoing'} transfer · {state}")
        if item.ended:
            self._transfer_archive[item.id] = self.transfer_snapshot(item)
            if len(self._transfer_archive) > 100:
                self._transfer_archive.pop(next(iter(self._transfer_archive)))

    def download_folder(self):
        if self.session and self.session.transfers:
            return self.session.transfers.folder
        return Path(self.config.get("downloads") or ROOT / "downloads")

    def _list_file_states(self):
        live = {tid: self.transfer_snapshot(item) for tid, item in list(self.session.transfers.items.items())}
        return dict(self._transfer_archive, **live)

    def page_files(self):
        p = self.page_title("File transfers", "Send, receive, accept, decline or cancel private file offers; verify SHA-256 before saving.")
        c = panel(p, "Transfer centre", "Live file events from the current authenticated session.")
        bar = frame(c)
        bar.pack(fill="x")
        btn(bar, "Media & documents", lambda: self.show_page("media"), True).pack(side="left")
        btn(bar, "Downloads folder", lambda: self._safe_open(self.download_folder())).pack(side="left", padx=7)
        lb = tk.Listbox(c, height=9, font=(FONT, 10), exportselection=False, bg=ICE, fg=NAVY)
        lb.pack(fill="x", pady=8)
        details = label(c, "Select a transfer.", 11, MUTED, wraplength=720, justify="left")
        details.pack(anchor="w", pady=5)
        progress = ttk.Progressbar(c, maximum=100)
        progress.pack(fill="x", pady=5)
        acts = frame(c)
        acts.pack(fill="x", pady=4)
        ids = []
        sig = None
        state_sig = None

        def pick():
            sel = lb.curselection()
            return ids[sel[0]] if sel and sel[0] < len(ids) else None

        def update_detail():
            nonlocal state_sig
            tid = pick()
            st = self._list_file_states().get(tid)
            if not st:
                details.configure(text="Select a transfer.")
                progress.configure(value=0)
                for w in acts.winfo_children(): w.destroy()
                state_sig = None
                return
            percent = 100 if st["state"] in ("saved", "verified") else int(100 * st["done"] / max(st["size"], 1))
            progress.configure(value=max(0, min(100, percent)))
            details.configure(text=f"{st['name']} · {st['peer']} · {'Incoming' if st['incoming'] else 'Outgoing'}\n"
                                   f"{pretty_bytes(st['done'])} / {pretty_bytes(st['size'])} · {st['state']}\n"
                                   f"{st['detail'] or 'SHA-256 checked at completion'}")
            if state_sig == (tid, st["state"]):
                return
            state_sig = tid, st["state"]
            for child in acts.winfo_children(): child.destroy()
            if st["state"] == "offered":
                for label_, action in (("Accept", "ACCEPT"), ("Decline", "DECLINE")):
                    btn(acts, label_, lambda action=action, tid=tid: self.session.transfers.tell(tid, action)
                        if tid in self.session.transfers.items else None, action=="ACCEPT").pack(side="left", padx=4)
            elif st["state"] not in {"saved", "verified", "declined", "failed", "cancelled"}:
                btn(acts, "Cancel", lambda tid=tid: self.session.transfers.tell(tid, "CANCEL")
                    if tid in self.session.transfers.items else None).pack(side="left")
            elif st["path"]:
                btn(acts, "Open verified file", lambda path=st["path"]: self._safe_open(path), True).pack(side="left")
                btn(acts, "Show in folder", lambda path=st["path"]: self._safe_open(Path(path).parent)).pack(side="left", padx=5)

        def refresh():
            nonlocal sig, ids
            states = self._list_file_states()
            new = tuple((id_, st["name"], st["state"], int(100*st["done"]/max(st["size"],1))) for id_, st in states.items())
            if new != sig:
                current = pick()
                sig = new
                ids = [x[0] for x in new]
                lb.delete(0, "end")
                for tid, name, state, pc in new:
                    lb.insert("end", f"{name}   ·   {state}   ·   {min(pc,100)}%")
                if current in ids:
                    lb.selection_set(ids.index(current))
                elif ids:
                    lb.selection_set(len(ids)-1)
            update_detail()
        lb.bind("<<ListboxSelect>>", lambda _: update_detail())
        self._page_refresh = refresh

    def page_media(self):
        p = self.page_title("Media & documents", "Browse the configured local downloads folder. This is not a server file library.")
        c = panel(p, "Local downloads", str(self.download_folder()))
        row = frame(c)
        row.pack(fill="x")
        filters = ttk.Combobox(row, values=["All", "Images", "Documents", "Audio"], state="readonly", width=13)
        filters.set("All")
        filters.pack(side="left")
        search = field(row)
        search.pack(side="left", fill="x", expand=True, padx=7)
        lb = tk.Listbox(c, height=10, exportselection=False, bg=ICE, fg=NAVY, font=(FONT, 10))
        lb.pack(fill="x", pady=8)
        preview = label(c, "Select a file to view details.", 11, MUTED, justify="left")
        preview.pack(anchor="w")
        pic = label(c)
        pic.pack(anchor="w", pady=5)
        actions = frame(c)
        actions.pack(fill="x")
        paths = []

        def selected():
            picked = lb.curselection()
            return paths[picked[0]] if picked and picked[0] < len(paths) else None

        def render_preview():
            f = selected()
            pic.configure(image="", text="")
            self._page_images = []
            if not f:
                return
            try:
                preview.configure(text=f"{f.name}  ·  {pretty_bytes(f.stat().st_size)}")
                if f.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
                    from PIL import Image, ImageTk
                    with Image.open(f) as src:
                        if src.width * src.height > 16_000_000:
                            return
                        img = src.convert("RGB")
                        img.thumbnail((320, 190))
                        photo = ImageTk.PhotoImage(img, master=self.root)
                        self._page_images.append(photo)
                        pic.configure(image=photo)
            except (OSError, ImportError, ValueError, tk.TclError):
                preview.configure(text="Preview unavailable; use Open for a supported type.")

        def refresh():
            nonlocal paths
            q, mode = search.get().casefold(), filters.get()
            ext = {"Images": {".png", ".jpg", ".jpeg", ".gif", ".webp"},
                   "Documents": {".pdf", ".txt", ".csv", ".docx", ".pptx", ".zip"},
                   "Audio": {".wav", ".mp3", ".m4a", ".ogg"}}
            try:
                paths = [f for f in sorted(self.download_folder().iterdir()) if f.is_file() and
                         not f.name.startswith(".") and q in f.name.casefold() and
                         (mode == "All" or f.suffix.lower() in ext.get(mode, set()))]
            except OSError:
                paths = []
            lb.delete(0, "end")
            for f in paths: lb.insert("end", f.name)
            if not paths: preview.configure(text="No downloaded files match.")
        search.bind("<KeyRelease>", lambda _: refresh())
        filters.bind("<<ComboboxSelected>>", lambda _: refresh())
        lb.bind("<<ListboxSelect>>", lambda _: render_preview())
        btn(actions, "Open selected", lambda: self._safe_open(selected()) if selected() else None, True).pack(side="left")
        btn(actions, "Show folder", lambda: self._safe_open(self.download_folder())).pack(side="left", padx=7)
        btn(actions, "Refresh", refresh).pack(side="left")
        refresh()

    def page_activity(self):
        p = self.page_title("Session activity", "Existing protocol events, with safe metadata only. No message bodies or credentials are logged here.")
        c = panel(p, "Protocol timeline", "Recent events in this session; cleared when you sign out.")
        tree = ttk.Treeview(c, columns=("time", "type", "detail"), show="headings", height=16)
        for key, title, width in (("time", "Time", 80), ("type", "Event", 140), ("detail", "Meaning", 480)):
            tree.heading(key, text=title); tree.column(key, width=width, stretch=key=="detail")
        tree.pack(fill="both", expand=True)
        sig = None

        def refresh():
            nonlocal sig
            events = tuple(self._events)
            if events == sig: return
            sig = events
            tree.delete(*tree.get_children())
            for event in reversed(events): tree.insert("", "end", values=event)
        self._page_refresh = refresh

    def page_security(self):
        p = self.page_title("Connection & security", "Inspect the actual TLS session, connection health and application protections.")
        c = panel(p, "Live connection health", "PING/PONG RTT is measured by the existing client; not the benchmark latency.")
        ep = kv(c, "Peer", str(self._peer[0]) + ":" + str(self._peer[1]))
        kv(c, "TLS version", self._tls_version)
        kv(c, "Trusted server name", self.config["tls_server_name"])
        try: cipher = self.session.client.sock.cipher()[0]
        except (AttributeError, OSError, TypeError): cipher = "Unavailable"
        kv(c, "Cipher", cipher)
        last = kv(c, "Latest PING RTT", "Waiting for PONG")
        btn(c, "Check connection now (PING)", self.request_ping, True).pack(anchor="w", pady=6)
        tree = ttk.Treeview(c, columns=("time", "rtt"), show="headings", height=5)
        tree.heading("time", text="Sample time"); tree.heading("rtt", text="RTT (ms)")
        tree.column("time", width=140); tree.column("rtt", width=160); tree.pack(fill="x", pady=6)
        protections = panel(p, "Implemented protections", "Security is checked by existing code, not a vulnerability scanner.")
        for title, detail in (("TLS", "Certificate chain and server-name verification before login."),
                              ("PBKDF2-HMAC-SHA256", "Salted account password hashes."),
                              ("Input validation", "Length-prefixed JSON, field checks and access permissions."),
                              ("SHA-256", "Receiver verifies file size and digest before publishing it.")):
            label(protections, title, 12, NAVY, True).pack(anchor="w")
            label(protections, detail, 10, MUTED, wraplength=600, justify="left").pack(anchor="w", pady=(0, 6))
        sig = None

        def refresh():
            nonlocal sig
            val = self.session.client.last_rtt_ms
            last.configure(text=f"{val:.2f} ms" if val is not None else "Waiting for PONG")
            pings = tuple(self._pings)
            if sig != pings:
                sig = pings
                tree.delete(*tree.get_children())
                for t, rtt in reversed(pings):
                    tree.insert("", "end", values=(t, f"{rtt:.2f}"))
        self._page_refresh = refresh

    def request_ping(self):
        client = self.session.client
        with client.state_lock:
            outstanding = client.probe is not None
        if not outstanding and not self._manual_ping:
            self._manual_ping = True
            self.next_ping = time.monotonic() + 60
            self.session.submit("ping")
            self._record("PING", "Manual connection check requested")

    def page_network(self):
        p = self.page_title("Network evidence", "Open the team's recorded lab captures. No simulated result is presented as a physical measurement.")
        c = panel(p, "Network path", "Reference topology for the required routed lab. Use the correct assigned group number.")
        diagram = tk.Canvas(c, height=165, bg=ICE, highlightthickness=0)
        diagram.pack(fill="x")

        def draw(event):
            w = event.width
            diagram.delete("all")
            nodes = [(w*.17, 48, "Client A", "LAN A"), (w*.5, 48, "LANTalk server", "TCP/TLS"),
                     (w*.5, 128, "R1 router", "IP forwarding"), (w*.83, 128, "Client B", "LAN B")]
            for a,b in ((0,1),(1,2),(2,3)):
                x,y,*_ = nodes[a]; x2,y2,*_ = nodes[b]
                diagram.create_line(x,y,x2,y2,fill=BLUE,width=3,arrow="both")
            for x,y,title,sub in nodes:
                aw=max(48,min(100,w*.12))
                diagram.create_rectangle(x-aw,y-27,x+aw,y+27,fill=NAVY,outline=BLUE,width=2)
                diagram.create_text(x,y-7,text=title,fill=WHITE,font=(FONT,9,"bold"))
                diagram.create_text(x,y+12,text=sub,fill=LIGHT,font=(FONT,8))
        diagram.bind("<Configure>", draw)
        kv(c, "Active server endpoint", f"{self._peer[0]}:{self._peer[1]}")
        kv(c, "Group addressing", "10.1.<group>.0/24 — final assignment needed")
        kv(c, "Physical link", "Record speed and medium on actual lab")
        library = panel(p, "Evidence library", "Open .pcap/.pcapng with Wireshark; saved outputs retain their provenance.")
        lb = tk.Listbox(library, height=12, font=(MONO, 9), bg=ICE, fg=NAVY, exportselection=False)
        lb.pack(fill="x", pady=5)
        candidates = []
        roots = [ROOT/"captures", ROOT/"lab/results", ROOT/"experiments/simulated-network"]

        def fill():
            candidates.clear()
            lb.delete(0, "end")
            for base in roots:
                if not base.exists(): continue
                for f in sorted(base.rglob("*")):
                    if f.is_file() and f.suffix.lower() in {".pcap", ".pcapng", ".txt", ".md"}:
                        candidates.append(f)
                        tag = "Simulation" if "simulated" in str(f).lower() else "Recorded / verify provenance"
                        try: name = str(f.relative_to(ROOT))
                        except ValueError: name = f.name
                        lb.insert("end", f"[{tag}] {name}")

        def choose():
            selection = lb.curselection()
            if selection: self._safe_open(candidates[selection[0]])

        actions = frame(library); actions.pack(fill="x")
        btn(actions, "Open selected capture", choose, True).pack(side="left")
        btn(actions, "Open lab results", lambda: self._safe_open(ROOT/"lab/results")).pack(side="left", padx=6)
        def add_folder():
            path = filedialog.askdirectory(parent=self.root, title="Select final evidence directory")
            if path:
                roots.append(Path(path)); fill()
        btn(actions, "Choose evidence folder", add_folder).pack(side="left")
        fill()

    def page_performance(self):
        p = self.page_title("Performance insights", "Read the team's actual saved measurements, and keep different environments and revisions separate.")
        c = panel(p, "Results and graphs", "Choose saved CSV files. No live performance values are fabricated.")
        results = [
            ("Integrated build · cloud load and GUI feedback", ROOT/"experiments/final-integrated-20270101/loopback/summary.csv"),
            ("Integrated build · unshaped file contention", ROOT/"experiments/final-integrated-20270101/contention/summary.csv"),
            ("Earlier build · cloud loopback", ROOT/"experiments/cloud/summary.csv"),
            ("Cloud simulation · routed conditions", ROOT/"lab/results/simulated/trials/summary.csv"),
        ]
        choice = ttk.Combobox(c, state="readonly", values=[x[0] for x in results])
        choice.current(0)
        choice.pack(fill="x")
        provenance = label(c, "", 10, AMBER, wraplength=760, justify="left")
        provenance.pack(anchor="w", pady=5)
        tree = ttk.Treeview(c, columns=("condition", "run", "mean", "p95", "failed"), show="headings", height=10)
        for k,title,w in [("condition","Condition",150),("run","Run",50),("mean","Mean ms",100),("p95","P95 ms",100),("failed","Failed",70)]:
            tree.heading(k,text=title);tree.column(k,width=w,stretch=k=="condition")
        tree.pack(fill="both", expand=True)
        plot = tk.Canvas(c, height=170, bg=ICE, highlightthickness=0)
        plot.pack(fill="x", pady=8)
        data = []

        def load():
            nonlocal data
            if choice.current() < 0: return
            name, path = results[choice.current()]
            provenance.configure(text=f"{name} · {path.name} · read-only historical/final artifact", fg=AMBER)
            tree.delete(*tree.get_children()); data = []
            try:
                for condition, run, mean, p95, failed in performance_rows(path):
                    tree.insert("", "end", values=(condition, run, f"{mean:.2f}", f"{p95:.2f}", failed))
                    data.append((condition, mean, p95))
                chart()
            except (OSError, ValueError) as exc:
                provenance.configure(text=f"Cannot read selected result: {exc}", fg=RED)
        def chart(_=None):
            plot.delete("all")
            if not data: return
            groups = {}
            for name,mean,p95 in data: groups.setdefault(name, []).append((mean,p95))
            if len(groups)>8: return
            maxv=max(v[1] for arr in groups.values() for v in arr) or 1
            w=max(150,plot.winfo_width()-150)
            for i,(name,arr) in enumerate(groups.items()):
                y=8+i*23
                if y>150: break
                m=sum(x[0] for x in arr)/len(arr); p=sum(x[1] for x in arr)/len(arr)
                plot.create_text(8,y+7,text=name,anchor="w",font=(FONT,8),fill=NAVY)
                plot.create_rectangle(120,y,120+w*m/maxv,y+7,fill=BLUE,outline="")
                plot.create_rectangle(120,y+8,120+w*p/maxv,y+14,fill="#8fafeF",outline="")
            plot.create_text(10,161,anchor="w",text="Blue: mean  /  light blue: p95  ·  averages of saved run statistics (ms)",font=(FONT,8),fill=MUTED)
        choice.bind("<<ComboboxSelected>>",lambda _:load())
        plot.bind("<Configure>",chart)
        def add_csv():
            path=filedialog.askopenfilename(parent=self.root,title="Choose actual result CSV",filetypes=[("CSV","*.csv")])
            if path:
                results.append(("User-selected run · verify provenance",Path(path)))
                choice.configure(values=[x[0] for x in results]);choice.current(len(results)-1);load()
        btn(c,"Choose final CSV",add_csv,True).pack(side="left")
        btn(c,"Open experiment folder",lambda:self._safe_open(results[choice.current()][1].parent)).pack(side="left",padx=8)
        load()

    def page_profile(self):
        p = self.page_title("My profile", "Authenticated account identity and shared profile photo.")
        c = panel(p, "Account profile", "Profile photo is resized and sent over your authenticated TLS session.")
        photo_box = frame(c, PALE, width=118, height=118)
        photo_box.pack(anchor="w", pady=8)
        photo_box.pack_propagate(False)
        avatar = label(photo_box, self.user[:2].upper(), 32, BLUE, True)
        avatar.pack(expand=True)
        label(c, self.user, 24, NAVY, True).pack(anchor="w")
        label(c, "● Online · authenticated account", 10, GREEN, True).pack(anchor="w")
        row=frame(c);row.pack(fill="x", pady=8)
        btn(row, "Change profile photo", self.change_avatar, True).pack(side="left")
        btn(row, "Remove photo", lambda:self.session.submit("set_avatar",None)).pack(side="left",padx=8)
        kv(c, "Username", self.user)
        kv(c, "Authentication", "Server account · hashed password")
        kv(c, "Connection", f"{self._peer[0]}:{self._peer[1]}")
        btn(c,"Settings",lambda:self.show_page("settings")).pack(anchor="w",pady=7)
        btn(c,"Sign out",self.auth).pack(anchor="w")
        last = object()

        def refresh():
            nonlocal last
            raw = self._avatar_cache.get(self.user)
            if raw == last: return
            last=raw
            img=self._photo(raw,106)
            self._page_images=[]
            avatar.configure(image="",text=self.user[:2].upper())
            if img:
                self._page_images.append(img)
                avatar.configure(image=img,text="")
        self._fetch_avatar(self.user, force=True)
        self._page_refresh=refresh

    def change_avatar(self):
        path=filedialog.askopenfilename(parent=self.root,title="Choose profile photo",
                                       filetypes=[("Images","*.png *.jpg *.jpeg *.gif *.webp"),("All files","*")])
        if not path: return
        try:
            raw=normalized_avatar(path)
            self.session.submit("set_avatar",raw)
            self._record("SET_AVATAR","Profile photo update requested")
        except (OSError, ImportError, ValueError) as exc:
            messagebox.showerror("Invalid profile photo",str(exc),parent=self.root)

    def page_settings(self):
        p=self.page_title("Settings","Edit local client network and download settings. Changes take effect at the next sign-in.")
        c=panel(p,"Network configuration","Do not change the trusted TLS identity unless the new server certificate matches.")
        settings={}
        for key,title,default in (("server_address","Server address","127.0.0.1"),("tcp_port","TCP port",5050),
                                  ("udp_port","UDP port",5051),("discovery_address","Discovery broadcast or local address","255.255.255.255"),
                                  ("tls_server_name","Trusted TLS server name","localhost"),("ca_certificate","Public CA certificate path","secrets/ca.crt"),
                                  ("downloads","Downloads folder",str(self.download_folder()))):
            label(c,title,10,MUTED,True).pack(anchor="w",pady=(5,2))
            e=field(c,self.config.get(key,default)); e.pack(fill="x",ipady=3);settings[key]=e
        def choose_downloads():
            path=filedialog.askdirectory(parent=self.root,title="Choose downloads folder")
            if path: settings["downloads"].delete(0,"end");settings["downloads"].insert(0,path)
        btn(c,"Choose downloads folder",choose_downloads).pack(anchor="w",pady=5)
        def save():
            vals={k:e.get().strip() for k,e in settings.items()}
            try:
                for k in ("tcp_port","udp_port"):
                    vals[k]=int(vals[k])
                    if not 1<=vals[k]<=65535: raise ValueError("Port must be 1–65535")
                if not vals["server_address"] or not vals["tls_server_name"] or not vals["discovery_address"]:
                    raise ValueError("Server and discovery fields cannot be blank")
                if not Path(vals["ca_certificate"]).is_file():
                    raise ValueError("Choose an existing public CA certificate")
                if not vals["downloads"]: raise ValueError("Downloads folder cannot be blank")
                config=dict(self.config,**vals)
                dest=ROOT/"config/local.json"
                temp=dest.with_suffix(".json.tmp")
                temp.write_text(json.dumps(config,indent=2,default=str)+"\n",encoding="utf-8")
                os.replace(temp,dest)
                self.config.update(vals)
                messagebox.showinfo("Settings saved","Saved config/local.json. Sign out and reconnect to apply.",parent=self.root)
            except (ValueError,OSError) as exc:
                messagebox.showerror("Settings error",str(exc),parent=self.root)
        actions=frame(c);actions.pack(fill="x",pady=10)
        btn(actions,"Save local settings",save,True).pack(side="left")
        btn(actions,"Sign out / reconnect",self.auth).pack(side="left",padx=7)

    def refresh_inline_attachments(self):
        if not hasattr(self, "inline_files") or not self.inline_files.winfo_exists():
            return
        peer = self.display_name(self.current) if self.current and self.current.startswith("p:") else None
        entries = [st for st in self._list_file_states().values() if st["peer"] == peer and
                   st["state"] in {"saved", "verified"}][-2:]
        signature = tuple((x["id"], x["state"]) for x in entries)
        if signature == self._inline_signature:
            return
        self._inline_signature = signature
        for w in self.inline_files.winfo_children():
            w.destroy()
        self._inline_images = []
        if not entries:
            self.inline_files.pack_forget()
            return
        self.inline_files.pack(side="bottom", fill="x", before=self.canvas, padx=14, pady=(3,4))
        label(self.inline_files, "SHARED IN THIS CONVERSATION · CURRENT SESSION", 8, MUTED, True).pack(anchor="w")
        for st in entries:
            r = frame(self.inline_files, PALE, padx=9, pady=6)
            r.pack(fill="x", pady=3)
            raw_path = st.get("path")
            if raw_path and Path(raw_path).suffix.lower() in {".png",".jpg",".jpeg",".gif",".webp"}:
                try:
                    from PIL import Image, ImageTk
                    with Image.open(raw_path) as src:
                        if src.width * src.height <= 16_000_000:
                            im = src.convert("RGB"); im.thumbnail((76, 46))
                            photo = ImageTk.PhotoImage(im,master=self.root)
                            self._inline_images.append(photo)
                            label(r,image=photo).pack(side="left",padx=(0,9))
                except (OSError,ImportError,ValueError,tk.TclError):
                    pass
            info=frame(r,PALE);info.pack(side="left",fill="x",expand=True)
            label(info,"⇩  "+st["name"],10,NAVY,True,wraplength=350,justify="left").pack(anchor="w")
            label(info,pretty_bytes(st["size"])+" · SHA-256 verified",9,GREEN).pack(anchor="w")
            if raw_path:
                btn(r,"Open",lambda path=raw_path:self._safe_open(path)).pack(side="right",padx=2)
                btn(r,"Folder",lambda path=raw_path:self._safe_open(Path(path).parent)).pack(side="right",padx=2)

    def workspace_poll(self):
        if not self.user or self._closed:
            return
        while self._invite_queue and not self.pending and not self.loading:
            cid, text = self._invite_queue.popleft()
            if not self.send_text_to(cid, text):
                self._invite_queue.appendleft((cid, text))
            break
        now=time.monotonic()
        if now-self._last_tick >= .25:
            self._last_tick=now
            self.refresh_inline_attachments()
            if self._page_refresh and self.active_page!="chats":
                self._page_refresh()
            if self.current and self.current.startswith("p:"):
                name = self.display_name(self.current)
                self._fetch_avatar(name)
                raw = self._avatar_cache.get(name)
                key = (name, raw)
                if key != self._chat_avatar_key:
                    self._chat_avatar_key = key
                    img = self._photo(raw, 40)
                    self._chat_avatar_image = img
                    self.peer_avatar.configure(image=img or "", text="" if img else name[:2].upper())
            if self.active_page == "contacts":
                for name in self._known_people()[:30]:
                    self._fetch_avatar(name)
