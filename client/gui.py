"""Run from the checkout with python -m client.gui config/example.json."""
import argparse
from datetime import datetime
import ipaddress
import queue
import re
import secrets
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk

from client.desktop_session import Session
from client.discovery import discover
from client.workspace import WorkspaceUI, invitation_name, GREEN, AMBER
from shared.tls import load_config

BLUE, NAVY, WHITE = "#1959d2", "#102342", "#ffffff"
PALE, ICE, MUTED = "#e7efff", "#f3f6fb", "#536680"
LINE, RED = "#d4dfed", "#ad3427"
FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica Neue" if sys.platform == "darwin" else "DejaVu Sans"


def label(parent, text, size=10, color=NAVY, weight="normal", **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=(FONT, size, weight), **kw)


def button(parent, text, action, bg=BLUE, fg=WHITE):
    control = tk.Button(parent, text=text, command=action, bg=bg, fg=fg,
                        activebackground="#cfe2ff", activeforeground=NAVY,
                        font=(FONT, 10, "bold"), cursor="hand2", relief="flat",
                        bd=0, highlightthickness=0, padx=10, pady=7)
    control.bind("<Enter>", lambda e: e.widget.config(bg="#3475ed" if bg == BLUE else "#d8e5fc",
                 fg=WHITE if bg == BLUE else NAVY) if e.widget["state"] == "normal" else None)
    control.bind("<Leave>", lambda e: e.widget.config(bg=bg, fg=fg))
    return control


def entry(parent, value="", **kw):
    field = tk.Entry(parent, font=(FONT, 11), fg=NAVY, relief="flat", bg=WHITE,
                     highlightthickness=1, highlightbackground=LINE,
                     highlightcolor=BLUE, **kw)
    field.insert(0, value)
    field.pack(fill="x", ipady=6, pady=4)
    return field


class Bubble(tk.Canvas):
    """Keep native text labels inside a content-sized rounded background."""

    def __init__(self, parent, mine, meta, text, width):
        super().__init__(parent, bg=ICE, highlightthickness=0, width=1, height=1)
        self.fill = BLUE if mine else WHITE
        self.header = label(self, meta, 9, "#e0ebff" if mine else BLUE, "bold")
        self.body = label(self, text, 11, WHITE if mine else NAVY, justify="left")
        for widget in (self.header, self.body):
            widget.config(bg=self.fill, anchor="w", padx=0, pady=0)
            self.create_window(14, 9, anchor="nw", window=widget, tags="body" if widget is self.body else "header")
        self.reflow(width)

    def destroy(self):
        # Tk children reference their parent. Break the reverse references while
        # still on the Tk thread so a later worker GC cannot free the interpreter.
        super().destroy()
        self.header = self.body = None

    def reflow(self, width):
        self.body.config(wraplength=width)
        self.header.config(wraplength=width, justify="left")
        top = self.header.winfo_reqheight() + 13
        w = max(self.header.winfo_reqwidth(), self.body.winfo_reqwidth()) + 28
        h = top + self.body.winfo_reqheight() + 10
        self.config(width=w, height=h)
        self.coords("body", 14, top)
        self.delete("surface")
        self.create_polygon(0, 12, 0, 0, 12, 0, w-12, 0, w, 0, w, 12,
                            w, h-12, w, h, w-12, h, 12, h, 0, h, 0, h-12,
                            smooth=True, fill=self.fill, outline="", tags="surface")
        self.tag_lower("surface")


class Desktop(WorkspaceUI):
    def __init__(self, root, config):
        self.root, self.config = root, config.copy()
        root.title("LANTalk")
        root.geometry(f"{min(1440, max(900, root.winfo_screenwidth()-70))}x{min(870, max(670, root.winfo_screenheight()-90))}")
        root.minsize(740, 620)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.session = self.user = None
        self.found = queue.Queue()
        self._closed = False
        self._scroll_idle = None
        self._resize_binding = None
        self.auth()
        self.timer = root.after(30, self.poll)

    def _cancel_scroll(self):
        if self._scroll_idle is not None:
            self.root.after_cancel(self._scroll_idle)
            self._scroll_idle = None

    def _release_widget_images(self, parent):
        for child in parent.winfo_children():
            self._release_widget_images(child)
            if hasattr(child, "image"):
                try:
                    child.configure(image="")
                except tk.TclError:
                    pass
                child.image = None

    def reset(self):
        self._cancel_scroll()
        if self._resize_binding:
            self.root.unbind("<Configure>", self._resize_binding)
            self._resize_binding = None
        self.release_workspace()
        self._release_widget_images(self.root)
        for child in self.root.winfo_children():
            child.destroy()
        self.root.configure(bg=ICE)
        bar = tk.Frame(self.root, bg=NAVY, padx=17, pady=10)
        bar.pack(fill="x")
        logo = tk.Canvas(bar, width=32, height=31, bg=NAVY, highlightthickness=0)
        logo.pack(side="left", padx=(0, 9))
        logo.create_polygon(2, 2, 31, 2, 31, 24, 13, 24, 5, 30, 5, 24, 2, 24, fill="#4385ff")
        for x in (10, 17, 24):
            logo.create_oval(x-2, 11, x+2, 15, fill=WHITE, outline="")
        brand = tk.Frame(bar, bg=NAVY)
        brand.pack(side="left")
        label(brand, "LANTalk", 17, WHITE, "bold").pack(anchor="w")
        label(brand, "PRIVATE LAN WORKSPACE", 7, "#bbd0ea", "bold").pack(anchor="w")
        return bar

    def auth(self, register=False, notice=""):
        if self.session:
            self.session.stop()
        self.user = self.session = None
        self.rows, self.pending, self.drafts = {}, {}, {}
        self.current = None
        self.register = register
        bar = self.reset()
        label(bar, "Signed out", 10, "#c6d7f4").pack(side="right")
        panel = tk.Frame(self.root, bg=WHITE, highlightthickness=1, highlightbackground=LINE)
        panel.place(relx=.5, rely=.54, anchor="center", relwidth=.91, height=494)
        intro = tk.Frame(panel, bg="#153664")
        intro.place(relheight=1, relwidth=.40)
        label(intro, "SECURE LOCAL NETWORK", 9, "#a6cbff", "bold").pack(anchor="w", padx=24, pady=(36, 10))
        label(intro, "Your network.\nYour conversations.", 20, WHITE, "bold",
              justify="left").pack(anchor="w", padx=24)
        art = tk.Canvas(intro, height=155, bg=intro["bg"], highlightthickness=0)
        art.pack(fill="x", padx=24, pady=15)
        points = [(26, 45), (110, 83), (191, 25), (178, 134), (40, 137)]
        for x, y in points:
            art.create_line(x, y, 110, 83, fill="#6097ee", width=2)
        for x, y in points:
            r = 21 if x == 110 else 10
            art.create_oval(x-r, y-r, x+r, y+r, fill="#367cf3", outline="#9ecaff", width=2)
            art.create_oval(x-3, y-3, x+3, y+3, fill=WHITE, outline="")
        label(intro, "TCP/TLS  ·  UDP discovery  ·  SHA-256", 9, WHITE, "bold", wraplength=210, justify="left").pack(anchor="w", padx=24)
        label(intro, "The client verifies the server certificate before signing in.",
              10, "#c8dcfa", wraplength=200, justify="left").pack(anchor="w", padx=24, pady=7)
        box = tk.Frame(panel, bg=WHITE, padx=26)
        box.place(relx=.40, relwidth=.60, rely=.5, anchor="w")
        title = "Create account" if register else "Sign in"
        label(box, title, 19, NAVY, "bold").pack(anchor="w", pady=(0, 12))
        endpoint = tk.Frame(box, bg=WHITE)
        endpoint.pack(fill="x")
        port = tk.Frame(endpoint, bg=WHITE)
        port.pack(side="right", padx=(10, 0))
        label(port, "TCP port", 9, MUTED, "bold").pack(anchor="w")
        self.port = entry(port, self.config["tcp_port"], width=7)
        label(endpoint, "Server address", 9, MUTED, "bold").pack(anchor="w")
        self.host = entry(endpoint, self.config["server_address"], width=12)
        label(box, "Username", 9, MUTED, "bold").pack(anchor="w", pady=(8, 0))
        self.name = entry(box)
        label(box, "Password", 9, MUTED, "bold").pack(anchor="w", pady=(8, 0))
        self.password = entry(box, show="•")
        self.password.bind("<Return>", lambda _: self.authenticate())
        hint = "Use 12–128 characters for your password." if register else ""
        self.notice = label(box, notice or hint, 9, RED if notice and "created" not in notice else MUTED,
                            wraplength=305, justify="left", height=2)
        self.notice.pack(anchor="w", pady=4)
        self.submit = button(box, title, self.authenticate)
        self.submit.pack(fill="x")
        button(box, "Back to sign in" if register else "Create an account",
               lambda: self.auth(not register), WHITE, BLUE).pack(pady=(4, 0))
        self.find_btn = button(box, "Find server (UDP)", self.find_server, WHITE, BLUE)
        self.find_btn.pack()
        self.name.focus_set()

    def find_server(self):
        self.find_btn.config(state="disabled")
        self.notice.config(fg=BLUE, text="Looking for a server…")
        config = self.config.copy()
        # Pass only ordinary Python objects to the worker. A closure over self
        # can keep the Desktop and its Tk interpreter alive after window close.
        results = self.found
        threading.Thread(target=lambda: results.put(discover(config)), daemon=True).start()

    def show_found(self, reply):
        if self.session:
            return
        self.find_btn.config(state="normal")
        if reply is None:
            self.notice.config(fg=RED, text="No server answered. Type its address.")
            return
        self.config.update(server_address=reply["server_address"], tcp_port=reply["tcp_port"],
                           udp_port=reply["udp_port"])
        for field, value in ((self.host, reply["server_address"]), (self.port, reply["tcp_port"])):
            field.delete(0, "end")
            field.insert(0, value)
        self.notice.config(fg=BLUE, text="Server found. Sign in to continue.")

    def authenticate(self):
        if self.session:
            return
        user, password = self.name.get().strip(), self.password.get()
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535 or not self.host.get().strip():
                raise ValueError
        except ValueError:
            self.notice.config(fg=RED, text="Enter a server address and port from 1 to 65535.")
            return
        if not re.fullmatch("[a-zA-Z0-9_]{3,32}", user) or not 12 <= len(password) <= 128:
            self.notice.config(fg=RED, text="Use 3–32 letters, digits or underscores and a 12–128 character password.")
            return
        self.config.update(server_address=self.host.get().strip(), tcp_port=port)
        self.password.delete(0, "end")
        self.notice.config(fg=BLUE, text="Connecting and verifying TLS…")
        self.submit.config(state="disabled")
        self.login_name = user
        self.session = Session(self.config, user, password, self.register)

    def chats(self, tls, peer):
        self.user = self.login_name
        self.current = None
        self.rows, self.pending, self.more, self.drafts = {}, {}, {}, {}
        self.unread, self.opened = set(), set()
        self.loading = self.deferred = None
        self.last_type = 0
        self.dirty = False
        self.next_ping = 0
        bar = self.reset()
        button(bar, "Log out", self.auth, "#243f68").pack(side="right")
        self.details = button(bar, "Connection  ▾", self.toggle_details, NAVY)
        self.details.pack(side="right", padx=8)
        label(bar, "●  " + self.user, 10, "#a5e6ca", "bold").pack(side="right", padx=8)
        self.build_workspace(bar, tls, peer)
        self.diagnostics = tk.Frame(self.chat_area, bg=PALE, padx=18, pady=9)
        address, port = peer
        route = "Local loopback" if ipaddress.ip_address(address).is_loopback else "Network peer · route unverified"
        self.endpoint = label(self.diagnostics, f"{route}   ·   {address}:{port}   ·   TCP / {tls}",
                              10, NAVY, "bold")
        self.endpoint.pack(anchor="w")
        self.rtt = label(self.diagnostics, "RTT pending", 9, BLUE, "bold")
        self.rtt.pack(side="right")
        label(self.diagnostics, f"Signed in   ·   Certificate verified for {self.config['tls_server_name']}",
              9, MUTED).pack(side="left")
        side = self.side = tk.Frame(self.chat_area, bg=WHITE, width=190)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tools = tk.Frame(side, bg=WHITE)
        tools.pack(fill="x", padx=14, pady=(18, 10))
        label(tools, "Conversations", 13, NAVY, "bold").pack(anchor="w")
        label(tools, "Username or group name", 9, MUTED).pack(anchor="w", pady=(12, 0))
        self.target = entry(tools, width=12)
        self.target.bind("<Return>", lambda _: self.start(False))
        button(tools, "Private chat", lambda: self.start(False)).pack(fill="x", pady=3)
        button(tools, "Join group", lambda: self.start(True), PALE, BLUE).pack(fill="x")
        button(tools, "Create & invite", lambda: self.invite_dialog(self.target.get().strip()), PALE, BLUE).pack(fill="x", pady=3)
        self.extensions = tk.Frame(side, bg=WHITE)
        self.extensions.pack(side="bottom", fill="x")
        label(self.extensions, "ONLINE CONTACTS", 9, MUTED, "bold").pack(anchor="w", padx=12)
        self.contacts = tk.Listbox(self.extensions, bg=WHITE, fg=NAVY, font=(FONT, 11), bd=0, height=5,
                                   highlightthickness=0, activestyle="none", exportselection=False)
        self.contacts.pack(fill="x", padx=12, pady=(4, 12))
        self.contacts.bind("<<ListboxSelect>>", self.open_contact)
        self.online = []
        self.contacts.insert("end", "  Checking…")
        self.lists = {}
        self.list_ids = {}
        self.side_state = None
        for key, title in (("p:", "PRIVATE"), ("g:", "GROUPS")):
            section = tk.Frame(side, bg=WHITE)
            section.pack(fill="x", padx=12, pady=8)
            label(section, title, 9, MUTED, "bold").pack(anchor="w", pady=(0, 4))
            box = tk.Listbox(section, bg=WHITE, fg=NAVY, font=(FONT, 11), bd=0, height=2,
                             selectbackground=PALE, selectforeground=BLUE, highlightthickness=0,
                             activestyle="none", exportselection=False)
            box.configure(height=4)
            box.pack(fill="x")
            box.bind("<<ListboxSelect>>", self.choose)
            self.lists[key] = box
        self.sidebar()
        tk.Frame(self.chat_area, width=1, bg=LINE).pack(side="left", fill="y")
        self.context_panel = tk.Frame(self.chat_area, bg=WHITE, width=235, padx=13, pady=15,
                                      highlightthickness=1, highlightbackground=LINE)
        self.context_panel.pack_propagate(False)
        label(self.context_panel, "Conversation details", 13, NAVY, "bold", wraplength=206, justify="left").pack(anchor="w")
        self.context_name = label(self.context_panel, "No conversation selected", 11, BLUE, "bold", wraplength=206, justify="left")
        self.context_name.pack(anchor="w", pady=(10, 2))
        self.context_status = label(self.context_panel, "Waiting for a chat", 9, MUTED, wraplength=206, justify="left")
        self.context_status.pack(anchor="w", pady=(0, 10))
        tk.Frame(self.context_panel, bg=LINE, height=1).pack(fill="x", pady=6)
        label(self.context_panel, "SECURE CONNECTION", 9, MUTED, "bold").pack(anchor="w")
        label(self.context_panel, "●  " + tls, 11, GREEN, "bold").pack(anchor="w", pady=5)
        label(self.context_panel, str(peer[0]) + ":" + str(peer[1]), 9, MUTED,
              wraplength=205, justify="left").pack(anchor="w")
        self.context_rtt = label(self.context_panel, "PING RTT —", 10, BLUE, "bold")
        self.context_rtt.pack(anchor="w", pady=8)
        button(self.context_panel, "Connection details", lambda: self.show_page("security"), PALE, BLUE).pack(fill="x")
        tk.Frame(self.context_panel, bg=LINE, height=1).pack(fill="x", pady=12)
        label(self.context_panel, "MESSAGE ACTIONS", 9, MUTED, "bold").pack(anchor="w")
        for text,action in (("↩  Reply", lambda: self.reply_message(m) if (m:=self._chosen_message()) else None),
                            ("→  Forward", lambda: self.forward_dialog(m) if (m:=self._chosen_message()) else None),
                            ("Inspect message", lambda: self.inspect_message(m) if (m:=self._chosen_message()) else None)):
            button(self.context_panel, text, action, PALE, BLUE).pack(fill="x", pady=3)
        label(self.context_panel, "Stored  →  Delivered  →  Read", 9, MUTED, wraplength=205,
              justify="left").pack(anchor="w", pady=12)
        self.chat_body = body = tk.Frame(self.chat_area, bg=WHITE)
        body.pack(side="left", fill="both", expand=True)
        self._resize_binding = self.root.bind("<Configure>", self._responsive_chat)
        self._responsive_chat()

        header = tk.Frame(body, bg=WHITE, padx=17, pady=14)
        header.pack(fill="x")
        self.peer_avatar = label(header, "LT", 12, BLUE, "bold")
        self.peer_avatar.pack(side="left", padx=(0, 10))
        button(header, "•••", self.message_actions, PALE, BLUE).pack(side="right", padx=(6, 0))
        self.older = button(header, "Load earlier", self.history, PALE, BLUE)
        self.older.pack(side="right")
        self.older.config(state="disabled")
        self.title = label(header, "Choose a conversation", 14, NAVY, "bold")
        self.title.pack(anchor="w")
        self.subtitle = label(header, "Open a private chat or join a group", 9, MUTED)
        self.subtitle.pack(anchor="w")
        composer = tk.Frame(body, bg=WHITE, padx=16, pady=12)
        composer.pack(side="bottom", fill="x")
        self.file_controls = tk.Frame(composer, bg=WHITE)
        self.file_controls.pack(side="bottom", fill="x")
        self.file_btn = button(self.file_controls, "＋  Attach file", self.choose_file, PALE, BLUE)
        self.file_btn.pack(side="bottom", anchor="w", pady=(6, 0))
        self.file_rows = {}
        self.reply_box = tk.Frame(composer, bg=PALE, padx=8, pady=3)
        self.reply_banner = label(self.reply_box, "", 9, BLUE, "bold", wraplength=300, justify="left")
        self.reply_banner.pack(side="left", fill="x", expand=True)
        button(self.reply_box, "×", self.clear_reply, PALE, BLUE).pack(side="right")
        self.notice = label(composer, "Choose a chat to start writing.", 9, MUTED, wraplength=400)
        self.notice.pack(anchor="w")
        self.send_btn = button(composer, "Send  →", self.send)
        self.send_btn.pack(side="right", padx=(10, 0))
        self.compose = entry(composer, width=16)
        self.compose.bind("<Return>", self.send)
        self.compose.bind("<KeyRelease>", self.typing)
        self.compose.config(state="disabled")
        self.send_btn.config(state="disabled")
        self.inline_files = tk.Frame(body, bg=WHITE)
        self.canvas = tk.Canvas(body, bg=ICE, highlightthickness=0, yscrollincrement=1)
        scroll = ttk.Scrollbar(body, command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.config(yscrollcommand=scroll.set)
        self.canvas.pack(fill="both", expand=True)
        self.visible_ids = []
        self.receipts = {}
        self.feed = tk.Frame(self.canvas, bg=ICE)
        window = self.canvas.create_window(0, 0, anchor="nw", window=self.feed)
        self.wrap = 300
        self.canvas.bind("<Configure>", lambda e: self.resize_feed(window, e.width))
        self.feed.bind("<Configure>", lambda _: self.canvas.config(scrollregion=self.canvas.bbox("all")))
        label(self.feed, "Your conversations", 16, NAVY, "bold").pack(pady=(94, 6))
        label(self.feed, "Enter a username for a private chat\nor join a group by name.",
              11, MUTED).pack()
        for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.root.bind(seq, self.wheel)

    def _responsive_chat(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        if not self.user or not hasattr(self, "context_panel") or not self.context_panel.winfo_exists():
            return
        wide = self.root.winfo_width() >= 1240
        if wide and not self.context_panel.winfo_manager():
            self.context_panel.pack(side="right", fill="y", before=self.chat_body, padx=(4, 0))
        elif not wide and self.context_panel.winfo_manager():
            self.context_panel.pack_forget()

    def show_contacts(self, names):
        self._presence_known = names is not None
        self.online = [n for n in names or [] if n != self.user]
        self.contacts.delete(0, "end")
        for name in self.online:
            self.contacts.insert("end", "  ● " + name)
        if not self.online:
            self.contacts.insert("end", "  Unavailable" if names is None else "  Nobody else yet")

    def open_contact(self, _):
        picked = self.contacts.curselection()
        self.contacts.selection_clear(0, "end")
        if picked and picked[0] < len(self.online) and self.session.client.username:
            self.select(self.session.client.private_id(self.online[picked[0]]))
            self._fetch_avatar(self.online[picked[0]])

    def choose_file(self):
        session, cid = self.session, self.current
        if not session or not cid or not cid.startswith("p:") or session.transfers.busy:
            return
        path = filedialog.askopenfilename(parent=self.root)
        if path and session is self.session:
            session.transfers.offer(path, self.display_name(cid))

    def refresh_files(self):
        """Poll transfer progress. Queuing an event per chunk would delay chat events."""
        transfers = self.session.transfers
        private = bool(self.current and self.current.startswith("p:"))
        self.file_btn.config(state="normal" if private and not transfers.busy else "disabled")
        for tid, item in list(transfers.items.items()):
            if tid not in self.file_rows:
                for old in [t for t in self.file_rows if transfers.items[t].ended]:
                    self.close_row(old)
                self.file_rows[tid] = self.file_row()
            row, text, bar, buttons, shown = self.file_rows[tid]
            state, detail = item.state, item.detail
            self.record_transfer(item)
            percent = 100 if not item.size and state in ("saved", "verified") else 100 * item.done // max(item.size, 1)
            bar.config(value=percent)
            arrow = "From" if item.incoming else "To"
            nice_detail = ("SHA-256 matches. Saved to downloads." if state == "saved"
                           else "Receiver confirmed SHA-256." if state == "verified" else detail)
            text.config(wraplength=max(130, row.winfo_width() - buttons.winfo_reqwidth() - 28),
                        text=f"{arrow} {item.peer}: {item.name}  ·  {item.size:,} bytes  ·  {percent}%\n"
                             f"{state.capitalize()}{'. ' + nice_detail if nice_detail else ''}")
            inline = (private and item.peer == self.display_name(self.current)
                      and state in ("saved", "verified"))
            if inline and row.winfo_manager():
                row.pack_forget()
            elif not inline and not row.winfo_manager():
                row.pack(fill="x", pady=3)
            if state == shown:
                continue
            self.file_rows[tid][4] = state
            for child in buttons.winfo_children():
                child.destroy()
            if item.ended:
                if state == "saved" and item.path:
                    button(buttons, "Open", lambda p=item.path: self._safe_open(p), PALE, BLUE).pack(side="left")
                    button(buttons, "Folder", lambda p=item.path: self._safe_open(p.parent), PALE, BLUE).pack(side="left")
                    if item.path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
                        try:
                            from PIL import Image, ImageTk
                            with Image.open(item.path) as im:
                                if im.width * im.height <= 16_000_000:
                                    im = im.convert("RGB")
                                    im.thumbnail((100, 65))
                                    preview = ImageTk.PhotoImage(im, master=self.root)
                                    img = tk.Label(row, image=preview, bg=WHITE)
                                    img.image = preview
                                    img.pack(side="left", padx=4)
                        except (ImportError, OSError, ValueError, tk.TclError):
                            pass
                button(buttons, "Close", lambda t=tid: self.close_row(t), PALE, BLUE).pack(side="left")
            elif state == "offered":
                button(buttons, "Accept", lambda t=tid: transfers.tell(t, "ACCEPT")).pack(side="left")
                button(buttons, "Decline", lambda t=tid: transfers.tell(t, "DECLINE"), PALE, BLUE).pack(side="left", padx=4)
            else:
                button(buttons, "Cancel", lambda t=tid: transfers.tell(t, "CANCEL"), PALE, BLUE).pack()

    def file_row(self):
        row = tk.Frame(self.file_controls, bg=WHITE)
        row.pack(fill="x", pady=3)
        buttons = tk.Frame(row, bg=WHITE)
        buttons.pack(side="right", padx=(8, 0))
        text = label(row, "", 9, NAVY, wraplength=280, justify="left", anchor="w")
        text.pack(anchor="w", fill="x", expand=True)
        bar = ttk.Progressbar(row, maximum=100)
        bar.pack(fill="x", padx=(0, 8))
        return [row, text, bar, buttons, None]

    def close_row(self, tid):
        item = self.session.transfers.items.get(tid)
        if item is not None:
            self.record_transfer(item)
        row = self.file_rows.pop(tid, None)
        if row:
            for child in row[0].winfo_children():
                if hasattr(child, "image"):
                    child.configure(image="")
                    child.image = None
            row[0].destroy()
        self.session.transfers.items.pop(tid, None)

    def toggle_details(self):
        if self.active_page != "chats":
            self.show_page("chats")
        if self.diagnostics.winfo_manager():
            self.diagnostics.pack_forget()
            self.details.config(text="Connection  ▾")
        else:
            self.diagnostics.pack(before=self.side, fill="x")
            self.details.config(text="Connection  ▴")

    def resize_feed(self, window, width):
        follow = self.canvas.yview()[1] >= .995
        self.canvas.itemconfig(window, width=width)
        wrap = max(180, int(width * .68))
        if wrap != self.wrap:
            self.wrap = wrap
            for card in self.feed.winfo_children():
                if isinstance(card, Bubble):
                    card.reflow(wrap)
        if follow:
            self._cancel_scroll()
            self._scroll_idle = self.root.after_idle(self.scroll, self.canvas, False)

    def wheel(self, event):
        if not self.user or not str(event.widget).startswith(str(self.canvas)):
            return
        if self.canvas.yview() != (0.0, 1.0):
            up = event.num == 4 or event.delta > 0
            self.canvas.yview_scroll(-48 if up else 48, "units")

    def start(self, group):
        name = self.target.get().strip()
        if not re.fullmatch("[A-Za-z0-9_]{1,32}", name) or (not group and (len(name)<3 or name == self.user)):
            self.notice.config(text="Enter a valid group or another user's name.", fg=RED)
            return
        if group:
            self.session.submit("join", name)
        else:
            if not self.session.client.username:
                return
            self.select(self.session.client.private_id(name))
        self.target.delete(0, "end")

    def display_name(self, cid):
        if cid.startswith("g:"):
            return "# " + cid[2:]
        return next(n for n in cid.split(":")[1:] if n != self.user)

    def sidebar(self):
        state = (tuple(self.rows), self.current, frozenset(self.unread))
        if state == self.side_state:
            return
        self.side_state = state
        for key, box in self.lists.items():
            ids = [cid for cid in self.rows if cid.startswith(key)]
            self.list_ids[box] = ids
            box.config(state="normal")
            box.delete(0, "end")
            if not ids:
                box.insert("end", "  No chats yet" if key == "p:" else "  No groups yet")
                box.config(state="disabled", disabledforeground=MUTED)
            for i, cid in enumerate(ids):
                marker = "● " if cid in self.unread else ""
                box.insert("end", "  " + marker + self.display_name(cid))
                if cid == self.current:
                    box.selection_set(i)
                    box.see(i)

    def choose(self, event):
        selected = event.widget.curselection()
        ids = self.list_ids.get(event.widget, [])
        if selected and selected[0] < len(ids):
            self.select(ids[selected[0]])

    def select(self, cid):
        if cid != self.current:
            self.clear_reply()
        if self.current:
            self.drafts[self.current] = self.compose.get()
            if self.current.startswith("p:"):
                self.session.submit("typing", self.current, False)
        self.last_type = 0
        self.current = cid
        self.rows.setdefault(cid, {})
        self.unread.discard(cid)
        self.sidebar()
        self.title.config(text=self.display_name(cid))
        self.context_name.configure(text=self.display_name(cid))
        self.context_status.configure(text="Group conversation" if cid.startswith("g:") else "Private conversation")
        self._chat_avatar_key = None
        self._chat_avatar_image = None
        self.peer_avatar.configure(image="", text=self.display_name(cid).replace("# ", "")[:2].upper())
        if cid.startswith("p:"):
            self._fetch_avatar(self.display_name(cid))
        self.subtitle.config(text="Group conversation" if cid.startswith("g:") else "Private conversation")
        self.compose.config(state="normal")
        self.compose.delete(0, "end")
        self.compose.insert(0, self.drafts.get(cid, ""))
        self.compose.focus_set()
        self.send_btn.config(state="normal")
        self.notice.config(text="Write a message  ·  Enter to send", fg=MUTED)
        self.render()
        self.history(first=True)

    def history(self, first=False):
        cid = self.current
        if not cid:
            return
        if self.loading:
            self.deferred = cid
            return
        self.loading, self.deferred = cid, None
        self.page_start = None
        self.fetching_older = not first
        self.older.config(state="disabled")
        cursor = None if first else self.more.get(cid)
        self.session.submit("history", cid, cursor)

    def send(self, _=None):
        text = self.compose.get()
        if not self.current or not text.strip():
            return
        if self.pending or self.loading:
            self.notice.config(text="Please wait for the current request to finish.")
            return
        if self._reply and self._reply[0] == self.current:
            quoted = self._reply[2].replace("\n", " ")[:300]
            text = f"> {self._reply[1]}: {quoted}\n{text}"
        if not self.send_text_to(self.current, text):
            return
        self.clear_reply()
        self.compose.delete(0, "end")
        self.notice.config(text="Write a message  ·  Enter to send", fg=MUTED)
        self.typing()

    def typing(self, _=None):
        if self.current and self.current.startswith("p:"):
            active = bool(self.compose.get())
            now = time.monotonic()
            if not active or now - self.last_type > 0.7:
                self.session.submit("typing", self.current, active)
                self.last_type = now if active else 0

    def render(self, earlier=False):
        cid = self.current
        follow = not self.visible_ids or self.visible_cid != cid or self.canvas.yview()[1] >= .995
        self.dirty = False
        self.older.config(state="normal" if self.more.get(cid) and not self.loading else "disabled")
        messages = sorted(self.rows[cid].values(), key=lambda m: (m["created_at"], m["message_id"]))
        ids = [event["message_id"] for event in messages]
        # Rebuild on conversation change, prepend or out-of-order insertion.
        if (not self.visible_ids or self.visible_cid != cid
                or ids[:len(self.visible_ids)] != self.visible_ids):
            for widget in self.feed.winfo_children():
                widget.destroy()
            self.receipts.clear()
            self.visible_ids = []
        self.visible_cid = cid
        for mid, (widget, prefix, previous) in self.receipts.items():
            status = self.rows[cid][mid].get("status", "History")
            if previous != status:
                widget.config(text=prefix + status)
                widget.master.reflow(self.wrap)
                self.receipts[mid] = widget, prefix, status
        if not messages:
            label(self.feed, "No messages yet", 12, MUTED, "bold").pack(pady=60)
        if ids and ids == self.visible_ids:
            return  # Receipt-only updates preserve the current scroll position.
        for event in messages[len(self.visible_ids):]:
            mine = event["sender"] == self.user
            stamp = datetime.fromisoformat(event["created_at"]).astimezone().strftime("%d %b  %H:%M")
            meta = "You" if mine else event["sender"]
            meta += "  ·  " + stamp
            if mine:
                prefix = meta + "  ·  "
                status = event.get("status", "History")
                meta = prefix + status
            elif event["source"] == "offline":
                meta += "  ·  Offline replay"
            card = Bubble(self.feed, mine, meta, event["text"], self.wrap)
            card.pack(anchor="e" if mine else "w", padx=18, pady=6)
            mid = event["message_id"]
            for target in (card, card.header, card.body):
                target.bind("<Button-3>", lambda e, mid=mid: self.message_actions(mid, e))
                target.bind("<Button-1>", lambda e, mid=mid: setattr(self, "_selected_message", mid))
            group = invitation_name(event["text"])
            if not mine and cid.startswith("p:") and group:
                prompt = tk.Frame(self.feed, bg=PALE, padx=10, pady=4)
                prompt.pack(anchor="w", padx=18, pady=(0, 6))
                label(prompt, "Open group invitation: " + group, 10, BLUE, "bold").pack(side="left")
                button(prompt, "Join group", lambda group=group: self._open_group(group)).pack(side="left", padx=8)
            if mine:
                self.receipts[event["message_id"]] = card.header, prefix, status
            if (not mine and cid.startswith("p:") and event["message_id"] not in self.opened
                    and event["source"] != "history"):
                self.opened.add(event["message_id"])
                self.session.submit("read", event)
        self.visible_ids = ids
        if earlier or follow or messages[-1]["sender"] == self.user:
            self._cancel_scroll()
            self._scroll_idle = self.root.after_idle(self.scroll, self.canvas, earlier)

    def scroll(self, canvas, earlier):
        self._scroll_idle = None
        if not self._closed and canvas.winfo_exists():
            canvas.config(scrollregion=canvas.bbox("all"))
            canvas.yview_moveto(0 if earlier else 1)

    def handle(self, event):
        kind = event["type"]
        if self.user:
            self.note_event(event)
        if kind == "PONG" and self.user:
            self._manual_ping = False
            val = self.session.client.last_rtt_ms
            if val is not None:
                self._pings.append((datetime.now().strftime("%H:%M:%S"), val))
        if kind == "DISCONNECTED":
            retry = not self.user
            self.auth(self.register if retry else False, event["detail"])
            if retry:
                self.name.insert(0, self.login_name)
        elif kind == "REGISTER_OK":
            self.auth(notice="Account created. Sign in to continue.")
            self.name.insert(0, self.login_name)
        elif kind == "LOGIN_OK":
            self.chats(event["tls"], event["peer"])
        elif kind == "ERROR":
            if not self.user:
                self.auth(self.register, event["detail"])
                self.name.insert(0, self.login_name)
            else:
                self.notice.config(text=event["detail"], fg=RED)
                if self.pending:
                    cid, text = self.pending.popitem()[1]
                    if cid == self.current and not self.compose.get():
                        self.compose.insert(0, text)
                self.loading = None
                if self.deferred:
                    self.history(first=True)
        elif kind in ("ONLINE_LIST", "PRESENCE_LOST"):
            self.show_contacts(event.get("users"))
        elif kind == "GROUP_JOINED":
            self.group_joined_ui(event)
            self.select(event["conversation_id"])
        elif kind == "HISTORY_END":
            cid = event["conversation_id"]
            self.loading = None
            earlier = self.fetching_older
            self.more[cid] = self.page_start if event["more"] else None
            if cid == self.current:
                self.render(earlier)
            if self.deferred:
                self.history(first=True)
        elif kind in ("STORED", "MSG", "DELIVERED", "READ"):
            self.update_row(event)

    def update_row(self, event):
        kind, cid, mid = event["type"], event["conversation_id"], event["message_id"]
        rows = self.rows.setdefault(cid, {})
        if kind == "STORED":
            if mid not in self.pending:
                return
            _, text = self.pending.pop(mid)
            rows[mid] = dict(event, sender=self.user, text=text, status="Stored")
        elif kind == "MSG":
            rows.setdefault(mid, event)
            if event["source"] == "history":
                if self.page_start is None:
                    self.page_start = mid
                return
            if self.current != cid:
                self.unread.add(cid)
        elif mid in rows:
            rows[mid]["status"] = "Read" if kind == "READ" else "Delivered"
        self.sidebar()
        if self.current == cid:
            self.dirty = True

    def poll(self):
        if self._closed:
            return
        self.timer = None
        try:
            if not self.found.empty():
                self.show_found(self.found.get())
            for _ in range(40):
                if not self.session:
                    break
                try:
                    event = self.session.events.get_nowait()
                except queue.Empty:
                    break
                self.handle(event)
            if self.user:
                if self.dirty:
                    self.render()
                self.refresh_files()
                if time.monotonic() >= self.next_ping:
                    self.request_ping()
                    self.next_ping = time.monotonic() + 60
                self.workspace_poll()
                elapsed = self.session.client.last_rtt_ms
                if elapsed is not None:
                    self.rtt.config(text=f"Last PING RTT   {elapsed:.1f} ms")
                    self.context_rtt.configure(text=f"PING RTT  {elapsed:.1f} ms")
                if self.current:
                    active = self.session.client.is_typing(self.current)
                    normal = "Group conversation" if self.current.startswith("g:") else "Private conversation"
                    self.subtitle.config(text="Typing…" if active else normal, fg=BLUE if active else MUTED)
        finally:
            if not self._closed:
                self.timer = self.root.after(30, self.poll)

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self._cancel_scroll()
        if self._resize_binding:
            self.root.unbind("<Configure>", self._resize_binding)
            self._resize_binding = None
        if self.session:
            self.session.stop()
        self.session = self.user = None
        self.release_workspace()
        self._release_widget_images(self.root)
        self.root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", nargs="?", default="config/example.json")
    window = tk.Tk()
    Desktop(window, load_config(parser.parse_args().config))
    window.mainloop()
