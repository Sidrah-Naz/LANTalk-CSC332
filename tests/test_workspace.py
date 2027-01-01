"""Integration checks for new GUI: no mocked server, no invented evidence."""
import os
from pathlib import Path
import subprocess
import sys
import time
import tkinter as tk

import pytest
from PIL import Image, ImageDraw
from client.gui import Desktop
from client.workspace import invitation_name, normalized_avatar, performance_rows, write_history
from shared.avatar import encode_avatar
from test_server import PASSWORD, clients, config, live


def test_local_exports_and_avatar_normalization(tmp_path):
    img = tmp_path / "avatar.jpg"
    Image.new("RGB", (350, 300), "#1959d2").save(img)
    raw = normalized_avatar(img)
    assert encode_avatar(raw) and len(raw) <= 24 * 1024
    row = {"created_at": "2027-01-01T10:00:00+00:00", "sender": "Mira",
           "message_id": "x", "text": "Hello there", "source": "live"}
    assert write_history(tmp_path / "chat.txt", "p:Mira:Zain", [row], "txt") == 1
    assert "Hello there" in (tmp_path / "chat.txt").read_text()
    assert write_history(tmp_path / "chat.csv", "p:Mira:Zain", [row], "csv") == 1
    assert "Hello there" in (tmp_path / "chat.csv").read_text()
    assert invitation_name("[LANTalk group invitation: project_team]") == "project_team"
    assert invitation_name("[LANTalk group invitation: bad group]") is None



def test_integrated_saved_performance_rows():
    base = Path(__file__).resolve().parents[1] / "experiments" / "final-integrated-20270101"
    rows = list(performance_rows(base / "loopback" / "summary.csv"))
    assert len(rows) == 15
    assert {r[0] for r in rows} == {"2 clients", "10 clients", "20 clients", "Typing feedback", "Read feedback"}
    assert all(r[2] >= 0 and r[3] >= 0 for r in rows)
    contention = list(performance_rows(base / "contention" / "summary.csv"))
    assert len(contention) == 6
    assert {r[0] for r in contention} == {"loopback", "loopback+file"}
    assert all(r[4] == "0" for r in contention)

@pytest.mark.skipif(sys.platform.startswith("linux") and not os.getenv("DISPLAY"),
                    reason="Tk requires a display")
def test_integrated_workspace(live, tmp_path, monkeypatch):
    with clients(live, "Ava_Test", "Bo_Test"):
        pass
    root = tk.Tk()
    root.withdraw()
    errors = []
    root.report_callback_exception = lambda *args: errors.append(args)
    a = Desktop(tk.Toplevel(root), dict(live, downloads=str(tmp_path / "A")))
    b = Desktop(tk.Toplevel(root), dict(live, downloads=str(tmp_path / "B")))
    a.root.geometry("1440x870+0+0")
    b.root.geometry("1260x820+1450+0")
    def wait(check, timeout=15):
        stop = time.monotonic() + timeout
        while True:
            root.update()
            assert not errors, errors
            if check(): return
            assert time.monotonic() < stop, (a.user, b.user, a.notice["text"], b.notice["text"])
            time.sleep(.015)

    def capture(app, name):
        output = os.getenv("LANTALK_UI_PREVIEW")
        if output:
            root.update()
            win = app.root if isinstance(app, Desktop) else app
            win.lift()
            root.update()
            dest = str(Path(output) / (name + ".png"))
            if sys.platform.startswith("linux"):
                subprocess.run(["import", "-window", hex(win.winfo_id()), dest], check=True)

    def descendants(w):
        for child in w.winfo_children():
            yield child
            yield from descendants(child)

    try:
        capture(a, "01-sign-in")
        for app, name in [(a, "Ava_Test"), (b, "Bo_Test")]:
            app.name.insert(0, name)
            app.password.insert(0, PASSWORD)
            app.submit.invoke()
        wait(lambda: a.user and b.user and "Bo_Test" in a.online and "Ava_Test" in b.online)
        a._open_chat("Bo_Test")
        b._open_chat("Ava_Test")
        wait(lambda: not a.loading and not b.loading)
        a.compose.insert(0, "Hello from the integrated LANTalk workspace")
        a.send_btn.invoke()
        wait(lambda: bool(a.rows[a.current]) and bool(b.rows[b.current]) and not a.pending)
        mid = next(iter(a.rows[a.current]))
        wait(lambda: a.rows[a.current][mid].get("status") == "Read")
        b.reply_message(b.rows[b.current][mid])
        b.compose.insert(0, "I received it.")
        b.send_btn.invoke()
        wait(lambda: len(a.rows[a.current]) >= 2 and not b.pending)
        assert any("I received it." in r.get("text", "") and r.get("text","").startswith("> Ava_Test")
                   for r in a.rows[a.current].values())
        capture(a, "02-chats-live")
        # A real image transfer, negotiated by the existing private FILE_* protocol.
        source = tmp_path / "test-image.png"
        thumbnail = Image.new("RGB", (640, 360), "#f3f6fb")
        draw = ImageDraw.Draw(thumbnail)
        draw.rounded_rectangle((30, 30, 610, 330), radius=20, fill="#102342")
        draw.text((60, 57), "LANTalk · TEST ATTACHMENT", fill="white", font_size=25)
        for x, name in ((70, "Client A"), (265, "Server"), (460, "Client B")):
            draw.rounded_rectangle((x, 155, x+120, 225), radius=12, fill="#1959d2")
            draw.text((x+13, 178), name, fill="white", font_size=15)
        draw.line((190,190,265,190), fill="#b5d7ff", width=4)
        draw.line((385,190,460,190), fill="#b5d7ff", width=4)
        draw.text((60, 267), "Sample file used to verify a real transfer.", fill="white", font_size=15)
        thumbnail.save(source)
        transfer = a.session.transfers.offer(source, "Bo_Test")
        wait(lambda: transfer.id in b.file_rows)
        capture(b, "03-file-offer")
        next(w for w in b.file_rows[transfer.id][3].winfo_children() if w["text"]=="Accept").invoke()
        wait(lambda: a.file_rows[transfer.id][4] == "verified" and b.file_rows[transfer.id][4]=="saved")
        assert (tmp_path/"B"/source.name).read_bytes() == source.read_bytes()
        wait(lambda: b.inline_files.winfo_ismapped() and bool(b.inline_files.winfo_children()))
        capture(b, "04-received-attachment")
        # Shared avatar really crosses the server; the same UI API fetches it.
        icon_path = tmp_path / "avatar_bo.png"
        avatar = Image.new("RGB", (96, 96), "#1959d2")
        d = ImageDraw.Draw(avatar)
        d.ellipse((8,8,88,88),fill="#102342")
        d.text((30,31), "B", fill="white", font_size=34)
        avatar.save(icon_path)
        raw = normalized_avatar(icon_path)
        monkeypatch.setattr("client.workspace.filedialog.askopenfilename", lambda **kw: str(icon_path))
        b.change_avatar()
        wait(lambda: b._avatar_cache.get("Bo_Test") == raw)
        a._fetch_avatar("Bo_Test", force=True)
        wait(lambda: a._avatar_cache.get("Bo_Test") == raw)
        a.show_page("contacts")
        wait(lambda: bool(a.page_area.winfo_ismapped()))
        capture(a, "05-contacts")
        b.show_page("profile")
        wait(lambda: bool(b.page_area.winfo_ismapped()))
        capture(b, "06-profile")
        # Create an open group, then send a private invitation via normal MSG.
        a.show_page("groups")
        a.invite_dialog("Project_demo")
        dialog = next(w for w in a.root.winfo_children() if isinstance(w, tk.Toplevel))
        wait(lambda: dialog.winfo_ismapped())
        chooser = next(w for w in descendants(dialog) if isinstance(w, tk.Listbox))
        chooser.selection_set(0)
        capture(dialog, "07a-create-and-invite")
        next(w for w in descendants(dialog) if isinstance(w,tk.Button) and w["text"]=="Create group and send invitations").invoke()
        private = "p:Ava_Test:Bo_Test"
        wait(lambda: any(invitation_name(r["text"]) == "Project_demo" for r in b.rows.get(private,{}).values()))
        b._open_chat("Ava_Test")
        wait(lambda: not b.loading and b.current == private)
        capture(b, "07-invitation")
        b._open_group("Project_demo")
        wait(lambda: b.current == "g:Project_demo" and not a.loading and not b.loading and not a.pending)
        assert a.current == "g:Project_demo"
        assert a.send_text_to(a.current, "Group invitation accepted — real group message")
        wait(lambda: any(r.get("text") == "Group invitation accepted — real group message" for r in b.rows[b.current].values()))
        capture(a, "08-group")
        # All main views are navigable against a real signed-in session.
        for key in ["groups","history","files","activity","security","network","performance","profile","settings","media"]:
            a.show_page(key)
            wait(lambda: a.active_page == key and a.page_area.winfo_ismapped())
            if key in {"activity","security","network","performance","settings","media"}:
                capture(a,"09-"+key) if key!="media" else None
        b.show_page("media")
        root.update()
        capture(b,"10-media")
        a.show_page("chats")
        a.select(private)
        wait(lambda: not a.loading)
        selected = a.rows[private][mid]
        a.forward_dialog(selected)
        dialog = next(w for w in a.root.winfo_children() if isinstance(w,tk.Toplevel))
        wait(lambda: dialog.winfo_ismapped())
        next(w for w in descendants(dialog) if isinstance(w,tk.Listbox)).selection_set(0)
        capture(dialog, "11-forward-dialog")
        next(w for w in descendants(dialog) if isinstance(w,tk.Button) and w["text"]=="Send forwarded copy").invoke()
        wait(lambda: not a.pending and any(r.get("text","").startswith("[Forwarded]") for r in b.rows.get(private,{}).values()))
        out=tmp_path/"history.csv"
        monkeypatch.setattr("client.workspace.filedialog.asksaveasfilename",lambda **kw:str(out))
        monkeypatch.setattr("client.workspace.messagebox.showinfo",lambda *a,**kw:None)
        a.show_page("history")
        capture(a,"12-message-history")
        a.export_dialog()
        assert "[Forwarded]" in out.read_text()
        a.show_page("security")
        wait(lambda: a.session and a.session.client.last_rtt_ms is not None)
    finally:
        b.close()
        a.close()
        root.destroy()
