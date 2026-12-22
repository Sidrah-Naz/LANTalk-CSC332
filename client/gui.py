"""Run from the checkout with python -m client.gui config/example.json."""
import argparse
from datetime import datetime
import queue
import re
import secrets
import sys
import time
import tkinter as tk
from tkinter import ttk

from client.desktop_session import Session
from shared.tls import load_config

BLUE, NAVY, WHITE = "#1555ce", "#102954", "#ffffff"
PALE, ICE, MUTED = "#edf4ff", "#f7faff", "#486184"
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"


def label(parent, text, size=10, color=NAVY, weight="normal", **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                    font=(FONT, size, weight), **kw)


def button(parent, text, action, bg=BLUE, fg=WHITE):
    return tk.Button(parent, text=text, command=action, bg=bg, fg=fg,
                     activebackground="#cfe2ff", activeforeground=NAVY,
                     font=(FONT, 10, "bold"), cursor="hand2", relief="flat",
                     bd=0, highlightthickness=0, padx=12, pady=8)


def entry(parent, value="", **kw):
    field = tk.Entry(parent, font=(FONT, 11), fg=NAVY, relief="flat", bg=WHITE,
                     highlightthickness=1, highlightbackground="#cedbf0",
                     highlightcolor=BLUE, **kw)
    field.insert(0, value)
    field.pack(fill="x", ipady=7, pady=4)
    return field


class Desktop:
    def __init__(self, root, config):
        self.root, self.config = root, config.copy()
        root.title("LANTalk")
        root.geometry("900x710")
        root.minsize(740, 620)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.session = self.user = None
        self.auth()
        self.timer = root.after(30, self.poll)

    def reset(self):
        for child in self.root.winfo_children():
            child.destroy()
        self.root.configure(bg=ICE)
        bar = tk.Frame(self.root, bg=BLUE, padx=20, pady=11)
        bar.pack(fill="x")
        logo = tk.Canvas(bar, width=34, height=32, bg=BLUE, highlightthickness=0)
        logo.pack(side="left", padx=(0, 8))
        logo.create_polygon(2, 4, 31, 4, 31, 24, 13, 24, 5, 30, 5, 24, 2, 24, fill=WHITE)
        for x in (9, 16, 23):
            logo.create_oval(x-2, 12, x+2, 16, fill=BLUE, outline="")
        label(bar, "LANTalk", 17, WHITE, "bold").pack(side="left")
        return bar

    def auth(self, register=False, notice=""):
        if self.session:
            self.session.stop()
        self.user = self.session = None
        self.rows, self.pending, self.drafts = {}, {}, {}
        self.current = None
        self.register = register
        bar = self.reset()
        label(bar, "Disconnected", 10, WHITE).pack(side="right")
        box = tk.Frame(self.root, bg=WHITE, padx=32, pady=18)
        box.place(relx=.5, rely=.54, anchor="center")
        title = "Create account" if register else "Sign in"
        label(box, title, 19, NAVY, "bold").pack(anchor="w")
        label(box, "Server address", color=MUTED).pack(anchor="w", pady=(10, 0))
        self.host = entry(box, self.config["server_address"])
        label(box, "TCP port", color=MUTED).pack(anchor="w")
        self.port = entry(box, self.config["tcp_port"])
        label(box, "Username", color=MUTED).pack(anchor="w")
        self.name = entry(box)
        label(box, "Password", color=MUTED).pack(anchor="w")
        self.password = entry(box, show="•")
        self.password.bind("<Return>", lambda _: self.authenticate())
        self.notice = label(box, notice, 9, MUTED, wraplength=370, width=46)
        self.notice.pack(pady=5)
        self.submit = button(box, title, self.authenticate)
        self.submit.pack(fill="x")
        button(box, "Back to sign in" if register else "Create an account",
               lambda: self.auth(not register), WHITE, BLUE).pack()
        self.name.focus_set()

    def authenticate(self):
        if self.session:
            return
        user, password = self.name.get().strip(), self.password.get()
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535 or not self.host.get().strip():
                raise ValueError
        except ValueError:
            self.notice.config(text="Enter a server address and port from 1 to 65535.")
            return
        if not re.fullmatch("[a-zA-Z0-9_]{3,32}", user) or not 12 <= len(password) <= 128:
            self.notice.config(text="Use 3–32 letters, digits or underscores and a 12–128 character password.")
            return
        self.config.update(server_address=self.host.get().strip(), tcp_port=port)
        self.password.delete(0, "end")
        self.notice.config(text="Connecting and verifying TLS…")
        self.submit.config(state="disabled")
        self.login_name = user
        self.session = Session(self.config, user, password, self.register)

    def chats(self, tls):
        self.user = self.login_name
        self.current = None
        self.rows, self.pending, self.more, self.drafts = {}, {}, {}, {}
        self.unread, self.opened = set(), set()
        self.loading = self.deferred = None
        self.last_type = 0
        self.dirty = False
        self.next_ping = time.monotonic() + 60
        bar = self.reset()
        button(bar, "Log out", self.auth, "#1044a9").pack(side="right")
        label(bar, f"●  Connected   ·   {tls}   /   {self.user}", 10, WHITE).pack(side="right", padx=16)
        side = tk.Frame(self.root, bg=PALE, width=215)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tools = tk.Frame(side, bg=PALE)
        tools.pack(fill="x", padx=14, pady=18)
        label(tools, "New conversation", 11, NAVY, "bold").pack(anchor="w")
        label(tools, "Username or group name", 9, MUTED).pack(anchor="w", pady=(9, 0))
        self.target = entry(tools, width=12)
        self.target.bind("<Return>", lambda _: self.start(False))
        button(tools, "Private chat", lambda: self.start(False)).pack(fill="x", pady=4)
        button(tools, "Join or create group", lambda: self.start(True), WHITE, BLUE).pack(fill="x")
        label(side, "CONVERSATIONS", 9, MUTED, "bold").pack(anchor="w", padx=14, pady=6)
        self.listbox = tk.Listbox(side, bg=PALE, fg=NAVY, font=(FONT, 11), bd=0,
                                  selectbackground="#cadaff", selectforeground=BLUE,
                                  highlightthickness=0, activestyle="none", exportselection=False)
        self.listbox.pack(fill="both", expand=True, padx=10)
        self.listbox.bind("<<ListboxSelect>>", self.choose)
        self.extensions = tk.Frame(side, bg=PALE)
        self.extensions.pack(fill="x", side="bottom")
        body = tk.Frame(self.root, bg=WHITE)
        body.pack(fill="both", expand=True)
        header = tk.Frame(body, bg=WHITE, padx=17, pady=14)
        header.pack(fill="x")
        self.older = button(header, "Load earlier", self.history, PALE, BLUE)
        self.older.pack(side="right")
        self.older.config(state="disabled")
        self.title = label(header, "Choose a conversation", 14, NAVY, "bold")
        self.title.pack(anchor="w")
        self.subtitle = label(header, "Open a private chat or join a group", 9, MUTED)
        self.subtitle.pack(anchor="w")
        composer = tk.Frame(body, bg=WHITE, padx=16, pady=12)
        composer.pack(side="bottom", fill="x")
        self.notice = label(composer, "", 9, BLUE, wraplength=450)
        self.notice.pack(anchor="w")
        self.send_btn = button(composer, "Send", self.send)
        self.send_btn.pack(side="right", padx=(10, 0))
        self.compose = entry(composer, width=16)
        self.compose.bind("<Return>", self.send)
        self.compose.bind("<KeyRelease>", self.typing)
        self.compose.config(state="disabled")
        self.send_btn.config(state="disabled")
        self.canvas = tk.Canvas(body, bg=ICE, highlightthickness=0)
        scroll = ttk.Scrollbar(body, command=self.canvas.yview)
        scroll.pack(side="right", fill="y")
        self.canvas.config(yscrollcommand=scroll.set)
        self.canvas.pack(fill="both", expand=True)
        self.visible_ids = []
        self.receipts = {}
        self.feed = tk.Frame(self.canvas, bg=ICE)
        window = self.canvas.create_window(0, 0, anchor="nw", window=self.feed)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(window, width=e.width))
        self.feed.bind("<Configure>", lambda _: self.canvas.config(scrollregion=self.canvas.bbox("all")))
        for seq, step in (("<Button-4>", -1), ("<Button-5>", 1), ("<MouseWheel>", 0)):
            self.root.bind(seq, lambda e, s=step: self.canvas.yview_scroll(
                s or (-1 if e.delta > 0 else 1), "units") if self.user else None)

    def start(self, group):
        name = self.target.get().strip()
        if not re.fullmatch("[A-Za-z0-9_]{1,32}", name) or (not group and (len(name)<3 or name == self.user)):
            self.notice.config(text="Enter a valid group or another user's name.")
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
        self.listbox.delete(0, "end")
        for i, cid in enumerate(self.rows):
            self.listbox.insert("end", ("  ●  " if cid in self.unread else "     ") + self.display_name(cid))
            if cid == self.current:
                self.listbox.selection_set(i)

    def choose(self, _):
        selected = self.listbox.curselection()
        if selected:
            self.select(list(self.rows)[selected[0]])

    def select(self, cid):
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
        self.subtitle.config(text="Group conversation" if cid.startswith("g:") else "Private conversation")
        self.compose.config(state="normal")
        self.compose.delete(0, "end")
        self.compose.insert(0, self.drafts.get(cid, ""))
        self.compose.focus_set()
        self.send_btn.config(state="normal")
        self.notice.config(text="", fg=BLUE)
        self.render()
        self.history(first=True)

    def history(self, first=False):
        cid = self.current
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
        mid = secrets.token_hex(16)
        self.pending[mid] = (self.current, text)
        self.session.submit("message", self.current, text, mid)
        self.compose.delete(0, "end")
        self.notice.config(text="", fg=BLUE)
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
                self.receipts[mid] = widget, prefix, status
        if not messages:
            label(self.feed, "No messages yet", 11, MUTED).pack(pady=40)
        if ids and ids == self.visible_ids:
            return  # Receipt-only updates preserve the current scroll position.
        for event in messages[len(self.visible_ids):]:
            mine = event["sender"] == self.user
            card = tk.Frame(self.feed, bg=BLUE if mine else WHITE, padx=13, pady=8)
            card.pack(anchor="e" if mine else "w", padx=18, pady=6)
            stamp = datetime.fromisoformat(event["created_at"]).astimezone().strftime("%d %b  %H:%M")
            meta = "You" if mine else event["sender"]
            meta += "  ·  " + stamp
            if mine:
                prefix = meta + "  ·  "
                status = event.get("status", "History")
                meta = prefix + status
            elif event["source"] == "offline":
                meta += "  ·  Offline replay"
            header = label(card, meta, 9, "#d6eaff" if mine else BLUE, "bold")
            header.pack(anchor="w")
            if mine:
                self.receipts[event["message_id"]] = header, prefix, status
            label(card, event["text"], 11, WHITE if mine else NAVY,
                  wraplength=350, justify="left").pack(anchor="w", pady=(3, 0))
            if (not mine and cid.startswith("p:") and event["message_id"] not in self.opened
                    and event["source"] != "history"):
                self.opened.add(event["message_id"])
                self.session.submit("read", event)
        self.visible_ids = ids
        self.root.after_idle(self.scroll, self.canvas, earlier)

    def scroll(self, canvas, earlier):
        if canvas.winfo_exists():
            canvas.config(scrollregion=canvas.bbox("all"))
            canvas.yview_moveto(0 if earlier else 1)

    def handle(self, event):
        kind = event["type"]
        if kind == "DISCONNECTED":
            self.auth(notice=event["detail"])
        elif kind == "REGISTER_OK":
            self.auth(notice="Account created. Sign in to continue.")
            self.name.insert(0, self.login_name)
        elif kind == "LOGIN_OK":
            self.chats(event["tls"])
        elif kind == "ERROR":
            if not self.user:
                self.auth(self.register, event["detail"])
                self.name.insert(0, self.login_name)
            else:
                self.notice.config(text=event["detail"], fg="#ad3427")
                if self.pending:
                    cid, text = self.pending.popitem()[1]
                    if cid == self.current and not self.compose.get():
                        self.compose.insert(0, text)
                self.loading = None
                if self.deferred:
                    self.history(first=True)
        elif kind == "GROUP_JOINED":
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
        try:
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
                if time.monotonic() >= self.next_ping:
                    self.session.submit("ping")
                    self.next_ping = time.monotonic() + 60
                if self.current:
                    active = self.session.client.is_typing(self.current)
                    normal = "Group conversation" if self.current.startswith("g:") else "Private conversation"
                    self.subtitle.config(text="Typing…" if active else normal)
        finally:
            self.timer = self.root.after(30, self.poll)

    def close(self):
        self.root.after_cancel(self.timer)
        if self.session:
            self.session.stop()
        self.root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", nargs="?", default="config/example.json")
    window = tk.Tk()
    Desktop(window, load_config(parser.parse_args().config))
    window.mainloop()
