"""tkinter 화면 (창 하나). 처리는 별도 스레드에서 돌리고 진행 메시지는 큐로 받는다."""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from apppaths import default_rules_path
from cli import split_list
from files import InputError, plan_job, run_job
from masker import MODE_NAMES, Masker, RuleFileError, load_rules

# 지브리풍 색 (하늘·풀·종이)
SKY, SKY2 = "#bfe3f2", "#e9f6f1"
GRASS, GRASS2, FOREST = "#a9d18b", "#8fbf6a", "#3f6e45"
PAPER, PAPER2, LINE = "#fffdf5", "#fbf6e6", "#e4dcc3"
INK, SOFT, RED, GOLD = "#3b3a33", "#6d6a5c", "#c8553d", "#e8b04b"
FONT = "맑은 고딕"

MODE_HELP = {
    "partial": "항목마다 일부만 가려요 · 홍*동, 010-****-5678, ho***@example.com",
    "pseudo": "같은 값은 모든 파일에서 같은 번호 · 이름-01, 사번-01 (대응표는 저장 안 함)",
    "label": "이름표만 남겨요 · [휴대전화], [이름] (그 값을 쓸 일이 전혀 없을 때)",
}


class App:
    def __init__(self, root: tk.Tk, rules_path: Path | None = None):
        self.root = root
        self.rules_path = Path(rules_path) if rules_path else default_rules_path()
        self.files: list[str] = []
        self.folder: str | None = None
        self.out_dir: str | None = None
        self.ruleset = None
        self.rule_vars: dict[str, tk.BooleanVar] = {}
        self.q: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.summary = None

        root.title("개인정보 가림 도구 · PrivacyMask")
        root.configure(bg=SKY2)
        root.geometry(f"840x{min(980, root.winfo_screenheight() - 80)}")
        root.minsize(720, 700)
        self._style()
        self._header()
        body = tk.Frame(root, bg=SKY2)
        body.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self._target_card(body)
        self._rules_card(body)
        self._options_card(body)
        self._run_card(body)
        self.load_rules()
        root.after(100, self._poll)

    # ------------------------------------------------------------ 모양
    def _style(self):
        s = ttk.Style(self.root)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("TCheckbutton", background=PAPER, foreground=INK, font=(FONT, 10))
        s.configure("TRadiobutton", background=PAPER, foreground=INK, font=(FONT, 10, "bold"))
        s.map("TCheckbutton", background=[("active", PAPER2)])
        s.map("TRadiobutton", background=[("active", PAPER2)])
        s.configure("Leaf.Horizontal.TProgressbar", troughcolor=PAPER2, background=GRASS2,
                    bordercolor=LINE, lightcolor=GRASS, darkcolor=GRASS2)

    def _button(self, parent, text, cmd, main=False, state="normal"):
        b = tk.Button(parent, text=text, command=cmd, font=(FONT, 11 if main else 10, "bold" if main else "normal"),
                      bg=FOREST if main else "#f3ecd6", fg="white" if main else INK,
                      activebackground=GRASS2 if main else LINE, activeforeground="white" if main else INK,
                      relief="flat", bd=0, padx=16 if main else 12, pady=8 if main else 5, cursor="hand2", state=state,
                      disabledforeground="#b9b3a0")
        return b

    def _card(self, parent, title):
        outer = tk.Frame(parent, bg="#e9e1c8")
        outer.pack(fill="x", pady=6)
        f = tk.Frame(outer, bg=PAPER, highlightbackground=LINE, highlightthickness=2)
        f.pack(fill="x", pady=(0, 3))
        tk.Label(f, text=title, bg=PAPER, fg=FOREST, font=(FONT, 12, "bold")).pack(anchor="w", padx=14, pady=(8, 2))
        inner = tk.Frame(f, bg=PAPER)
        inner.pack(fill="x", padx=14, pady=(0, 10))
        return inner

    def _header(self):
        c = tk.Canvas(self.root, height=120, bg=SKY, highlightthickness=0)
        c.pack(fill="x")
        self.header = c

        def draw(_e=None):
            c.delete("all")
            w = max(c.winfo_width(), 820)
            for i in range(12):  # 하늘 그라데이션
                t = i / 11
                col = "#%02x%02x%02x" % (int(0xbf + (0xe9 - 0xbf) * t), int(0xe3 + (0xf6 - 0xe3) * t), int(0xf2 + (0xf1 - 0xf2) * t))
                c.create_rectangle(0, i * 10, w, i * 10 + 10, fill=col, outline=col)
            for x, y, s in ((90, 30, 1.0), (w - 170, 22, 1.2), (w * 0.55, 48, 0.7)):  # 구름
                for dx, dy, r in ((0, 8, 16), (18, 0, 22), (42, 6, 18), (60, 12, 13)):
                    r *= s
                    c.create_oval(x + dx * s - r, y + dy * s - r, x + dx * s + r, y + dy * s + r, fill="white", outline="white")
            c.create_polygon(0, 104, w * .2, 90, w * .45, 100, w * .7, 80, w, 92, w, 120, 0, 120, smooth=True, fill=GRASS, outline="")
            c.create_polygon(0, 114, w * .3, 106, w * .6, 116, w * .85, 104, w, 110, w, 120, 0, 120, smooth=True, fill=GRASS2, outline="")
            hx = w - 120  # 빨간 지붕 집
            c.create_rectangle(hx, 70, hx + 34, 96, fill="#f6ecd2", outline="#b89f74")
            c.create_polygon(hx - 6, 72, hx + 17, 54, hx + 40, 72, fill=RED, outline="#9c3d2a")
            c.create_rectangle(hx + 13, 82, hx + 21, 96, fill="#8a5a3b", outline="")
            for tx in (hx - 40, hx + 60):  # 나무
                c.create_rectangle(tx + 7, 80, tx + 11, 96, fill="#7a5a3a", outline="")
                c.create_oval(tx - 4, 58, tx + 22, 86, fill=FOREST, outline="")
            c.create_text(26, 42, anchor="w", text="🌿 개인정보 가림 도구", font=(FONT, 20, "bold"), fill="#2f4a3a")
            c.create_text(28, 72, anchor="w", text="원본은 그대로 두고, 가린 사본과 보고서를 만들어요 · 인터넷·AI를 쓰지 않아요",
                          font=(FONT, 10), fill="#2f4a3a")
        c.bind("<Configure>", draw)
        draw()

    # ------------------------------------------------------------ 카드들
    def _target_card(self, body):
        f = self._card(body, "① 가릴 대상 고르기")
        row = tk.Frame(f, bg=PAPER)
        row.pack(fill="x")
        self._button(row, "📄 파일 고르기", self.pick_files).pack(side="left")
        self._button(row, "📁 폴더 고르기", self.pick_folder).pack(side="left", padx=8)
        self._button(row, "지우기", self.clear_targets).pack(side="left")
        self.target_info = tk.Label(row, text="", bg=PAPER, fg=SOFT, font=(FONT, 9))
        self.target_info.pack(side="left", padx=10)
        self.target_list = tk.Listbox(f, height=4, bg=PAPER2, fg=INK, font=(FONT, 9), relief="flat",
                                      highlightthickness=1, highlightbackground=LINE, activestyle="none")
        self.target_list.pack(fill="x", pady=(8, 4))
        orow = tk.Frame(f, bg=PAPER)
        orow.pack(fill="x")
        tk.Label(orow, text="결과 폴더:", bg=PAPER, fg=INK, font=(FONT, 9, "bold")).pack(side="left")
        self.out_label = tk.Label(orow, text="", bg=PAPER, fg=SOFT, font=(FONT, 9), anchor="w", justify="left", wraplength=520)
        self.out_label.pack(side="left", padx=6, fill="x", expand=True)
        self._button(orow, "자동으로", self.auto_out).pack(side="right")
        self._button(orow, "바꾸기", self.pick_out).pack(side="right", padx=6)
        self._show_targets()

    def _rules_card(self, body):
        f = self._card(body, "② 규칙 (규칙/가림규칙.json · 위에서부터 차례로 적용)")
        top = tk.Frame(f, bg=PAPER)
        top.pack(fill="x")
        self._button(top, "🔄 규칙 다시 읽기", self.load_rules).pack(side="left")
        self._button(top, "모두 켜기", lambda: self._set_all(True)).pack(side="left", padx=6)
        self._button(top, "모두 끄기", lambda: self._set_all(False)).pack(side="left")
        tk.Label(top, text="규칙을 고쳤으면 '다시 읽기'만 누르면 돼요", bg=PAPER, fg=SOFT, font=(FONT, 9)).pack(side="left", padx=10)
        self.rules_info = tk.Label(f, text="", bg=PAPER, fg=SOFT, font=(FONT, 9), anchor="w", justify="left", wraplength=760)
        self.rules_info.pack(fill="x", pady=(6, 0))
        self.rules_box = tk.Frame(f, bg=PAPER)
        self.rules_box.pack(fill="x", pady=(6, 0))

    def _options_card(self, body):
        f = self._card(body, "③ 통째로 가릴 열 · 가리는 방식")
        r1 = tk.Frame(f, bg=PAPER)
        r1.pack(fill="x")
        tk.Label(r1, text="통째로 가릴 열 (쉼표로)", bg=PAPER, fg=INK, font=(FONT, 10, "bold")).pack(side="left")
        self.columns_var = tk.StringVar(value="이름, 담당자, 사번")
        tk.Entry(r1, textvariable=self.columns_var, font=(FONT, 10), bg=PAPER2, relief="flat",
                 highlightthickness=1, highlightbackground=LINE).pack(side="left", fill="x", expand=True, padx=8, ipady=3)
        tk.Label(f, text="엑셀 첫 줄의 열 이름과 같으면 그 열의 모든 칸을 가려요. '홍길동 부장'처럼 직급이 붙어 있으면 이름만 가려요.",
                 bg=PAPER, fg=SOFT, font=(FONT, 9)).pack(anchor="w", pady=(2, 8))
        self.mode_var = tk.StringVar(value="partial")
        for m in ("partial", "pseudo", "label"):
            r = tk.Frame(f, bg=PAPER)
            r.pack(fill="x")
            ttk.Radiobutton(r, text=MODE_NAMES[m] + (" (기본)" if m == "partial" else ""), value=m,
                            variable=self.mode_var, width=14).pack(side="left")
            tk.Label(r, text=MODE_HELP[m], bg=PAPER, fg=SOFT, font=(FONT, 9)).pack(side="left")

    def _run_card(self, body):
        f = self._card(body, "④ 가리기")
        r = tk.Frame(f, bg=PAPER)
        r.pack(fill="x")
        self.run_btn = self._button(r, "🍃 가리기", self.start, main=True)
        self.run_btn.pack(side="left")
        self.report_btn = self._button(r, "📖 보고서 열기", self.open_report, state="disabled")
        self.report_btn.pack(side="left", padx=8)
        self.folder_btn = self._button(r, "📂 결과 폴더 열기", self.open_out, state="disabled")
        self.folder_btn.pack(side="left")
        self.bar = ttk.Progressbar(f, style="Leaf.Horizontal.TProgressbar", mode="determinate")
        self.bar.pack(fill="x", pady=(10, 4))
        self.log = tk.Text(f, height=7, bg=PAPER2, fg=INK, font=(FONT, 9), relief="flat", wrap="word",
                           highlightthickness=1, highlightbackground=LINE, state="disabled")
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("bad", foreground=RED)
        self.log.tag_configure("good", foreground=FOREST)

    # ------------------------------------------------------------ 대상
    def pick_files(self):
        fs = filedialog.askopenfilenames(title="가릴 파일 고르기 (여러 개 가능)",
                                         filetypes=[("엑셀·텍스트·CSV", "*.xlsx *.txt *.csv"), ("모든 파일", "*.*")])
        if fs:
            self.set_files(list(fs))

    def pick_folder(self):
        d = filedialog.askdirectory(title="가릴 폴더 고르기 (폴더 안 파일 전부)")
        if d:
            self.set_folder(d)

    def set_files(self, files):
        self.files, self.folder = [str(Path(x)) for x in files], None
        self._show_targets()

    def set_folder(self, folder):
        self.folder, self.files = str(Path(folder)), []
        self._show_targets()

    def clear_targets(self):
        self.files, self.folder = [], None
        self._show_targets()

    def pick_out(self):
        d = filedialog.askdirectory(title="결과를 저장할 폴더 고르기")
        if d:
            self.out_dir = str(Path(d))
            self._show_targets()

    def auto_out(self):
        self.out_dir = None
        self._show_targets()

    def _show_targets(self):
        self.target_list.delete(0, "end")
        if self.folder:
            files = [p for p in Path(self.folder).rglob("*") if p.is_file()]
            self.target_list.insert("end", f"📁 {self.folder}  (파일 {len(files)}개)")
            for p in files[:200]:
                self.target_list.insert("end", "     " + str(p.relative_to(self.folder)))
            self.target_info.config(text="폴더 1개")
            auto = Path(self.folder).resolve().parent / f"{Path(self.folder).name}_가림결과"
        elif self.files:
            for x in self.files:
                self.target_list.insert("end", f"📄 {x}")
            self.target_info.config(text=f"파일 {len(self.files)}개")
            auto = "각 파일 옆의 가림결과 폴더"
        else:
            self.target_list.insert("end", "아직 고른 대상이 없어요. 위 버튼으로 파일이나 폴더를 골라 주세요.")
            self.target_info.config(text="")
            auto = "(대상을 고르면 정해져요)"
        self.out_label.config(text=f"{self.out_dir}  (직접 고름)" if self.out_dir else f"{auto}  (자동)")

    # ------------------------------------------------------------ 규칙
    def load_rules(self):
        for w in self.rules_box.winfo_children():
            w.destroy()
        old = {k: v.get() for k, v in self.rule_vars.items()}
        self.rule_vars = {}
        try:
            self.ruleset = load_rules(self.rules_path)
        except RuleFileError as e:
            self.ruleset = None
            self.rules_info.config(text=f"⚠ {e}", fg=RED)
            messagebox.showerror("규칙 파일 문제", str(e), parent=self.root)
            return
        for i, r in enumerate(self.ruleset.rules):
            v = tk.BooleanVar(value=old.get(r.name, True))
            self.rule_vars[r.name] = v
            ttk.Checkbutton(self.rules_box, text=f"{i + 1}. {r.name}", variable=v).grid(
                row=i // 3, column=i % 3, sticky="w", padx=(0, 18), pady=1)
        msg = f"규칙 {len(self.ruleset.rules)}개를 읽었어요 · {self.rules_path}"
        if self.ruleset.errors:
            msg += "\n⚠ 쓰지 못한 규칙: " + " / ".join(m for _, m in self.ruleset.errors)
            self.rules_info.config(text=msg, fg=RED)
            messagebox.showwarning("규칙 일부를 쓸 수 없어요",
                                   "\n".join(m for _, m in self.ruleset.errors) + "\n\n이 규칙은 빼고 나머지 규칙으로 진행할 수 있어요.",
                                   parent=self.root)
        else:
            self.rules_info.config(text=msg, fg=SOFT)
        if self.ruleset.mode in MODE_NAMES and not old:
            self.mode_var.set(self.ruleset.mode)

    def _set_all(self, on):
        for v in self.rule_vars.values():
            v.set(on)

    # ------------------------------------------------------------ 실행
    def say(self, msg):
        self.log.config(state="normal")
        tag = "bad" if msg.startswith(("✖", "⚠")) or "✖" in msg else ("good" if msg.startswith("끝") else None)
        self.log.insert("end", msg + "\n", tag)
        self.log.see("end")
        self.log.config(state="disabled")

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        if self.ruleset is None:
            messagebox.showerror("규칙 파일 문제", "규칙 파일을 읽지 못했어요. 규칙을 고친 뒤 '규칙 다시 읽기'를 눌러 주세요.", parent=self.root)
            return
        enabled = [n for n, v in self.rule_vars.items() if v.get()]
        columns = split_list(self.columns_var.get())
        if not enabled and not columns:
            messagebox.showwarning("가릴 것이 없어요", "규칙을 하나 이상 켜거나 통째로 가릴 열을 적어 주세요.", parent=self.root)
            return
        try:
            job = plan_job(files=self.files or None, folder=self.folder, out_dir=self.out_dir)
        except InputError as e:
            messagebox.showerror("시작할 수 없어요", str(e), parent=self.root)
            return
        exists = [d for _, _, d in job.items if d.exists()]
        if exists and not messagebox.askyesno(
                "덮어쓸까요?", f"결과 폴더에 같은 이름의 사본이 {len(exists)}개 있어요. 새로 가린 것으로 덮어쓸까요?\n(원본은 건드리지 않아요)",
                parent=self.root):
            return
        masker = Masker(self.ruleset, mode=self.mode_var.get(), enabled=enabled, columns=columns)
        self.summary = None
        self.report_btn.config(state="disabled")
        self.folder_btn.config(state="disabled")
        self.run_btn.config(state="disabled", text="⏳ 가리는 중…")
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        self.bar.config(maximum=max(1, len(job.items)), value=0)
        self.say(f"방식: {MODE_NAMES[masker.mode]} · 규칙 {len(enabled)}개 · 통째로 가릴 열: {', '.join(columns) or '없음'}")

        def work():
            try:
                s = run_job(job, masker, progress=lambda m: self.q.put(("msg", m)))
                self.q.put(("done", s))
            except Exception as e:  # 꺼지지 않게
                self.q.put(("error", f"{type(e).__name__}: {e}"))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "msg":
                    self.say(val)
                    if ": ✔" in val or ": ✖" in val:
                        self.bar.step(1)
                elif kind == "done":
                    self._finish(val)
                else:
                    self.say(f"✖ 알 수 없는 오류로 멈췄어요: {val}")
                    self.run_btn.config(state="normal", text="🍃 가리기")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _finish(self, s):
        self.summary = s
        self.run_btn.config(state="normal", text="🍃 가리기")
        self.bar.config(value=self.bar["maximum"])
        if s.reports:
            self.report_btn.config(state="normal")
            self.folder_btn.config(state="normal")
            self.say(f"보고서: {s.reports[0]}")
        fails = s.by_status("fail")
        if fails:
            messagebox.showwarning("일부 파일을 처리하지 못했어요",
                                   "\n".join(f"• {r.name}: {r.message}" for r in fails), parent=self.root)

    def open_report(self):
        if self.summary and self.summary.reports:
            os.startfile(self.summary.reports[0])

    def open_out(self):
        if self.summary and self.summary.out_dirs:
            os.startfile(self.summary.out_dirs[0])


def start():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 글자가 흐리지 않게
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()
