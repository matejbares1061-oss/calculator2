"""My AI Agent: a ChatGPT-style desktop chat for a local Ollama model."""
import ast
import ctypes
import math
import operator
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime

try:
    import customtkinter as ctk
except ImportError:  # first run: install it into THIS Python automatically
    print("Installing customtkinter (first run only)...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "customtkinter"])
    import customtkinter as ctk

from PIL import Image, ImageDraw, ImageTk
import ollama

# ---------- Settings ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(BASE_DIR, "memory.txt")
ICON_FILE = os.path.join(BASE_DIR, "icon.ico")
APP_NAME = "My AI Agent"
MODEL = "qwen2.5:3b"        # slower but smarter: "llama3.1"
OPTIONS = {"temperature": 0.2, "num_ctx": 4096}
KEEP_ALIVE = "30m"
MAX_MESSAGES = 25           # old messages get trimmed to stay fast

# ---------- Look (change these to restyle everything) ----------
FONT = "Segoe UI"
BG = "#212121"
SIDEBAR = "#171717"
BUBBLE = "#2f2f2f"
CARD = "#262626"
CHIP = "#2a2a2a"
HOVER = "#2c2c2c"
BORDER = "#3d3d3d"
TEXT = "#ececec"
MUTED = "#9a9a9a"
GREEN = "#3ecf8e"
AMBER = "#e5a83b"
RED = "#f0625f"
PLACEHOLDER = "Message the agent..."

EXAMPLES = [
    ("Weather in London", "What's the weather in London?"),
    ("What time is it?", "What time is it?"),
    ("Do some math", "What is (12+3)*4/5?"),
    ("Open YouTube", "Open youtube.com"),
    ("Save a note", "Write notes.txt saying buy milk"),
    ("Remember something", "Remember that I like pizza"),
]
CARDS = [
    ("Check the weather", "What's the weather in London?"),
    ("Do some math", "What is (12+3)*4/5?"),
    ("Open a website", "Open youtube.com"),
    ("Save a note", "Write notes.txt saying buy milk"),
]


# ---------- Tools ----------
def calculate(expression: str) -> str:
    """Evaluate a math expression like '(12+3)*4/5'. Use ONLY when the user asks for a calculation."""
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
           ast.USub: operator.neg}

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.operand))
        raise ValueError("Unsupported expression")

    return str(ev(ast.parse(expression, mode="eval").body))

def get_time() -> str:
    """Get the current date and time. Use ONLY if the user explicitly asks for the time or date."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def get_weather(city: str) -> str:
    """Get the current weather for a city. Use ONLY when the user asks about the weather."""
    url = "https://wttr.in/" + urllib.parse.quote(city) + "?format=3"
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read().decode("utf-8")

def open_website(url: str) -> str:
    """Open a website in the browser. Use ONLY when the user asks to open a website."""
    if not url.startswith("http"):
        url = "https://" + url
    webbrowser.open(url)
    return f"Opened {url}"

def list_files(folder: str = ".") -> str:
    """List the files in a folder. Use ONLY if the user asks what files exist."""
    return "\n".join(os.listdir(folder))

def read_file(path: str) -> str:
    """Read a text file and return its contents. Use ONLY if the user asks to read or open a file."""
    with open(path, encoding="utf-8") as f:
        return f.read()

def write_file(filename: str, content: str) -> str:
    """Create a text file in the agent's folder. Use ONLY when the user asks to save or write a file."""
    path = os.path.join(BASE_DIR, os.path.basename(filename))
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return f"Saved to {path}"

def remember(fact: str) -> str:
    """Save a fact about the user to long-term memory. Use ONLY when the user shares something personal worth keeping, like their name or preferences."""
    with open(MEMORY_FILE, "a", encoding="utf-8") as f:
        f.write(fact + "\n")
    return "Saved."

tools = [calculate, get_time, get_weather, open_website,
         list_files, read_file, write_file, remember]
available = {t.__name__: t for t in tools}

# The model only sees the tools if the message contains one of these hints.
# When you add a new tool, add its trigger words here too!
TOOL_PATTERN = re.compile(
    r"\b(time|date|clock|plus|minus|add|times|multiply|multiplied|divided|calculate|"
    r"file|files|folder|read|open|remember|weather|temperature|forecast|"
    r"website|site|save|write)\b"
    r"|\d\s*[-+*/x×]\s*\d|my name|i like|i love",
    re.IGNORECASE,
)

def needs_tools(text):
    return bool(TOOL_PATTERN.search(text))


# ---------- Memory + system prompt ----------
def make_system_message():
    memory = ""
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, encoding="utf-8") as f:
            memory = f.read()
    return {
        "role": "system",
        "content": (
            "You are a friendly, helpful assistant. Chat normally and answer questions "
            "in plain text. Only use a tool when the user's request cannot be answered "
            "without it.\n"
            "Tool rules:\n"
            "- get_time: ONLY when the user asks for the time or date.\n"
            "- calculate: ONLY when the user asks for a calculation.\n"
            "- get_weather: ONLY when the user asks about the weather in a city. "
            "If no city is given, ask which city.\n"
            "- open_website: ONLY when the user asks to open a website.\n"
            "- write_file: ONLY when the user asks to save or write a file.\n"
            "- list_files / read_file: ONLY when the user asks about files.\n"
            "- remember: ONLY when the user tells you something personal worth keeping.\n\n"
            f"Things you already know about the user:\n{memory or '(nothing yet)'}"
        ),
    }


# ---------- App icon (drawn in code, saved as icon.ico next to this file) ----------
def star_points(cx, cy, outer, inner):
    pts = []
    for i in range(8):
        r = outer if i % 2 == 0 else inner
        a = math.radians(i * 45)
        pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    return pts

def make_icon(size=256):
    s = 3
    big = size * s
    c1, c2 = (16, 163, 127), (99, 102, 241)          # teal -> indigo
    g = Image.new("RGB", (64, 64))
    g.putdata([tuple(int(c1[k] + (c2[k] - c1[k]) * (x + y) / 126) for k in range(3))
               for y in range(64) for x in range(64)])
    g = g.resize((big, big), Image.Resampling.BICUBIC)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, big - 1, big - 1), radius=int(big * 0.24), fill=255)
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    img.paste(g, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.polygon(star_points(big * 0.46, big * 0.57, big * 0.30, big * 0.075), fill="white")
    d.polygon(star_points(big * 0.74, big * 0.27, big * 0.13, big * 0.035), fill="white")
    return img.resize((size, size), Image.Resampling.LANCZOS)

ICON = make_icon(256)
try:
    ICON.save(ICON_FILE, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
except Exception:
    pass


# ---------- Helpers ----------
def F(size=14, bold=False):
    return ctk.CTkFont(family=FONT, size=size, weight="bold" if bold else "normal")

def pretty(t):
    """Light markdown cleanup so replies read nicely as plain text."""
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t, flags=re.S)
    t = re.sub(r"^[ \t]*[*-][ \t]+", "\u2022 ", t, flags=re.M)
    t = re.sub(r"^#{1,6}[ \t]*", "", t, flags=re.M)
    return t.replace("`", "")


class App(ctk.CTk):
    def __init__(self):
        super().__init__(fg_color=BG)
        self.title(APP_NAME)
        self.geometry("1120x740")
        self.minsize(860, 560)
        self.set_icon()
        self.after(300, self.set_icon)   # CustomTkinter resets the icon on Windows, so set it again

        self.model = MODEL
        self.messages = [make_system_message()]
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.busy = False
        self.cur = None
        self.cur_text = ""
        self.dots_on = False
        self.dots_job = None
        self.dot_n = 0
        self.wrap_labels = []
        self.wl_user, self.wl_asst = 520, 640
        self.ph_on = False
        self.welcome = None
        self.resize_job = None

        rs = Image.Resampling.LANCZOS
        self.logo_img = ImageTk.PhotoImage(ICON.resize((28, 28), rs))
        self.avatar_img = ImageTk.PhotoImage(ICON.resize((30, 30), rs))
        self.big_img = ImageTk.PhotoImage(ICON.resize((76, 76), rs))

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.build_sidebar()
        self.build_main()
        self.show_welcome()
        self.show_ph()

        threading.Thread(target=self.startup, daemon=True).start()
        self.after(30, self.poll)
        self.after(150, self.apply_width)
        self.after(400, self.entry.focus_set)

    def set_icon(self):
        try:
            if sys.platform.startswith("win"):
                self.iconbitmap(ICON_FILE)
            else:
                self._icon_photo = ImageTk.PhotoImage(ICON.resize((64, 64)))
                self.iconphoto(True, self._icon_photo)
        except Exception:
            pass

    # ---------- Layout ----------
    def build_sidebar(self):
        self.sidebar = sb = ctk.CTkFrame(self, width=260, corner_radius=0, fg_color=SIDEBAR)
        sb.grid(row=0, column=0, sticky="nsew")
        sb.pack_propagate(False)

        head = tk.Frame(sb, bg=SIDEBAR)
        head.pack(fill="x", padx=18, pady=(20, 12))
        tk.Label(head, image=self.logo_img, bg=SIDEBAR).pack(side="left")
        tk.Label(head, text=APP_NAME, bg=SIDEBAR, fg=TEXT,
                 font=(FONT, 13, "bold")).pack(side="left", padx=10)

        ctk.CTkButton(sb, text="+   New chat", anchor="w", height=42, corner_radius=12,
                      fg_color="transparent", hover_color=HOVER, border_width=1,
                      border_color=BORDER, text_color=TEXT, font=F(14, True),
                      command=self.new_chat).pack(fill="x", padx=14, pady=(4, 20))

        tk.Label(sb, text="Try asking", bg=SIDEBAR, fg=MUTED,
                 font=(FONT, 10, "bold")).pack(anchor="w", padx=20, pady=(0, 4))
        for label, prompt in EXAMPLES:
            ctk.CTkButton(sb, text=label, anchor="w", height=36, corner_radius=10,
                          fg_color="transparent", hover_color=HOVER, text_color="#d0d0d0",
                          font=F(14), command=lambda p=prompt: self.send_text(p)
                          ).pack(fill="x", padx=10, pady=1)

        foot = tk.Frame(sb, bg=SIDEBAR)
        foot.pack(side="bottom", fill="x", padx=20, pady=18)
        self.status = tk.Label(foot, text="Starting...", bg=SIDEBAR, fg=MUTED,
                               font=(FONT, 10), anchor="w")
        self.status.pack(fill="x")

    def build_main(self):
        self.main = main = ctk.CTkFrame(self, corner_radius=0, fg_color=BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(main, fg_color="transparent", height=52)
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
        ctk.CTkButton(top, text="\u2630", width=40, height=36, corner_radius=10,
                      fg_color="transparent", hover_color=HOVER, text_color=TEXT,
                      font=F(18), command=self.toggle_sidebar).pack(side="left")
        self.model_menu = ctk.CTkOptionMenu(
            top, values=[self.model], command=self.change_model, width=170, height=36,
            corner_radius=10, anchor="w", fg_color=BG, button_color=BG,
            button_hover_color=HOVER, dropdown_fg_color=BUBBLE, dropdown_hover_color="#3a3a3a",
            dropdown_text_color=TEXT, text_color=TEXT, font=F(15, True), dropdown_font=F(14))
        self.model_menu.pack(side="left", padx=6)

        self.chat = ctk.CTkScrollableFrame(
            main, fg_color=BG, corner_radius=0,
            scrollbar_button_color="#3a3a3a", scrollbar_button_hover_color="#555555")
        self.chat.grid(row=1, column=0, sticky="nsew")
        self.col = tk.Frame(self.chat, bg=BG)          # the centered message column
        self.col.pack(pady=(6, 20))
        self.spacer = tk.Frame(self.col, bg=BG, width=700, height=1)
        self.spacer.pack()

        bar = tk.Frame(main, bg=BG)
        bar.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        wrap = tk.Frame(bar, bg=BG)
        wrap.pack()
        self.in_spacer = tk.Frame(wrap, bg=BG, width=700, height=1)
        self.in_spacer.pack()
        self.box = ctk.CTkFrame(wrap, fg_color=BUBBLE, corner_radius=28,
                                border_width=1, border_color=BORDER)
        self.box.pack(fill="x")
        self.box.grid_columnconfigure(0, weight=1)

        self.entry = tk.Text(self.box, width=1, height=1, wrap="word", bg=BUBBLE, fg=TEXT,
                             insertbackground=TEXT, relief="flat", bd=0, highlightthickness=0,
                             font=(FONT, 12), padx=2, pady=0)
        self.entry.grid(row=0, column=0, sticky="ew", padx=(22, 6), pady=15)
        self.send_btn = ctk.CTkButton(
            self.box, text="\u2191", width=36, height=36, corner_radius=18,
            fg_color="#ffffff", hover_color="#d4d4d4", text_color="#171717",
            font=F(20, True), command=self.on_button)
        self.send_btn.grid(row=0, column=1, sticky="s", padx=(0, 10), pady=10)

        self.entry.bind("<Return>", self.on_return)
        self.entry.bind("<Key>", self.on_key)
        self.entry.bind("<KeyRelease>", self.on_release)
        self.entry.bind("<FocusIn>", lambda e: self.ph_on and self.entry.mark_set("insert", "1.0"))
        self.entry.bind("<<Paste>>", lambda e: self.hide_ph())

        tk.Label(bar, text="Runs locally with Ollama. It can make mistakes, so check anything important.",
                 bg=BG, fg="#7d7d7d", font=(FONT, 9)).pack(pady=(8, 10))

        self.main.bind("<Configure>", self.on_configure)

    def toggle_sidebar(self):
        if self.sidebar.winfo_ismapped():
            self.sidebar.grid_remove()
        else:
            self.sidebar.grid()
        self.after(80, self.apply_width)

    def on_configure(self, event=None):
        if self.resize_job:
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(80, self.apply_width)

    def apply_width(self):
        self.resize_job = None
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0
        avail = self.chat.winfo_width()
        colw = max(320, min(int(780 * scale), avail - 80))
        self.spacer.config(width=colw)
        self.in_spacer.config(width=colw)
        self.wl_user = int(colw * 0.72)
        self.wl_asst = colw - 64
        for lbl, kind in self.wrap_labels:
            lbl.config(wraplength=self.wl_user if kind == "u" else self.wl_asst)

    # ---------- Welcome screen ----------
    def show_welcome(self):
        w = tk.Frame(self.col, bg=BG)
        w.pack(pady=(60, 0))
        tk.Label(w, image=self.big_img, bg=BG).pack()
        tk.Label(w, text="How can I help you today?", bg=BG, fg=TEXT,
                 font=(FONT, 24, "bold")).pack(pady=(18, 4))
        tk.Label(w, text="Running on your own PC, so it's private and free.", bg=BG, fg=MUTED,
                 font=(FONT, 11)).pack(pady=(0, 28))
        grid = tk.Frame(w, bg=BG)
        grid.pack()
        for i, (title, prompt) in enumerate(CARDS):
            self.make_card(grid, title, prompt).grid(row=i // 2, column=i % 2, padx=6, pady=6)
        self.welcome = w

    def make_card(self, parent, title, prompt):
        card = ctk.CTkFrame(parent, width=276, height=78, corner_radius=14, fg_color=CARD,
                            border_width=1, border_color=BORDER)
        card.pack_propagate(False)
        t = tk.Label(card, text=title, bg=CARD, fg=TEXT, font=(FONT, 11, "bold"),
                     anchor="w", cursor="hand2")
        s = tk.Label(card, text=prompt, bg=CARD, fg=MUTED, font=(FONT, 10),
                     anchor="w", cursor="hand2")
        t.pack(fill="x", padx=16, pady=(15, 0))
        s.pack(fill="x", padx=16)

        def paint(color):
            card.configure(fg_color=color)
            t.config(bg=color)
            s.config(bg=color)

        for w in (card, t, s):
            w.bind("<Enter>", lambda e: paint(HOVER))
            w.bind("<Leave>", lambda e: paint(CARD))
            w.bind("<Button-1>", lambda e, p=prompt: self.send_text(p))
        return card

    # ---------- Input box ----------
    def show_ph(self):
        if self.ph_on or self.entry.get("1.0", "end-1c"):
            return
        self.entry.insert("1.0", PLACEHOLDER)
        self.entry.config(fg=MUTED)
        self.entry.mark_set("insert", "1.0")
        self.ph_on = True

    def hide_ph(self):
        if self.ph_on:
            self.entry.delete("1.0", "end")
            self.entry.config(fg=TEXT)
            self.ph_on = False

    def get_input(self):
        return "" if self.ph_on else self.entry.get("1.0", "end-1c").strip()

    def reset_input(self):
        self.hide_ph()
        self.entry.delete("1.0", "end")
        self.entry.config(height=1)
        self.show_ph()

    def on_key(self, e):
        if self.ph_on:
            if e.keysym in ("BackSpace", "Delete"):
                return "break"
            if e.char and e.char.isprintable():
                self.hide_ph()

    def on_release(self, e=None):
        if not self.ph_on and not self.entry.get("1.0", "end-1c"):
            self.show_ph()
        self.grow()

    def grow(self):
        n = 1
        if not self.ph_on:
            try:
                res = self.entry.count("1.0", "end-1c", "displaylines")
                n = res[0] if res else 1
            except tk.TclError:
                n = 1
        self.entry.config(height=max(1, min(6, n)))

    def on_return(self, e):
        if e.state & 0x1:            # Shift+Enter = new line
            return None
        if not self.busy:
            text = self.get_input()
            if text:
                self.send_text(text)
        return "break"

    def on_button(self):
        if self.busy:
            self.stop_event.set()
            self.set_status("Stopping...", AMBER)
        else:
            text = self.get_input()
            if text:
                self.send_text(text)

    # ---------- Chat messages ----------
    def at_bottom(self):
        try:
            return self.chat._parent_canvas.yview()[1] >= 0.97
        except Exception:
            return True

    def scroll_bottom(self):
        def go():
            try:
                self.chat._parent_canvas.yview_moveto(1.0)
            except Exception:
                pass
        self.after(20, go)
        self.after(120, go)

    def add_user(self, text):
        row = tk.Frame(self.col, bg=BG)
        row.pack(fill="x", pady=(20, 6))
        bubble = ctk.CTkFrame(row, fg_color=BUBBLE, corner_radius=20)
        bubble.pack(side="right")
        lbl = tk.Label(bubble, text=text, bg=BUBBLE, fg=TEXT, font=(FONT, 12), justify="left",
                       anchor="w", wraplength=self.wl_user)
        lbl.pack(padx=18, pady=11)
        self.wrap_labels.append((lbl, "u"))

    def add_assistant(self):
        row = tk.Frame(self.col, bg=BG)
        row.pack(fill="x", pady=(6, 10))
        tk.Label(row, image=self.avatar_img, bg=BG).pack(side="left", anchor="n", padx=(0, 14), pady=(2, 0))
        body = tk.Frame(row, bg=BG)
        body.pack(side="left", fill="x", expand=True, anchor="n")
        lbl = tk.Label(body, text="", bg=BG, fg=TEXT, font=(FONT, 12), justify="left",
                       anchor="w", wraplength=self.wl_asst)
        lbl.pack(anchor="w", pady=(4, 0))
        self.wrap_labels.append((lbl, "a"))
        self.cur = {"body": body, "label": lbl, "error": False}
        self.cur_text = ""

    def start_dots(self):
        if self.dots_job:
            self.after_cancel(self.dots_job)
        self.dots_on = True
        self.dot_n = 0
        self.cur["label"].config(text="Thinking", fg=MUTED)
        self.dots_job = self.after(400, self.tick_dots)

    def tick_dots(self):
        self.dots_job = None
        if not self.dots_on or not self.cur:
            return
        self.dot_n = (self.dot_n + 1) % 4
        self.cur["label"].config(text="Thinking" + "." * self.dot_n, fg=MUTED)
        self.dots_job = self.after(400, self.tick_dots)

    def append_tokens(self, t):
        if not self.cur:
            return
        self.dots_on = False
        self.cur_text += t
        self.cur["label"].config(text=pretty(self.cur_text.strip()), fg=TEXT)

    def copy_text(self, text, btn):
        self.clipboard_clear()
        self.clipboard_append(text)
        btn.configure(text="Copied")
        self.after(1500, lambda: btn.configure(text="Copy"))

    def finish(self):
        self.dots_on = False
        if self.cur and not self.cur["error"]:
            text = pretty(self.cur_text).strip()
            if text:
                btn = ctk.CTkButton(self.cur["body"], text="Copy", width=58, height=26,
                                    corner_radius=8, fg_color="transparent", hover_color=HOVER,
                                    text_color=MUTED, font=F(12))
                btn.configure(command=lambda t=text, b=btn: self.copy_text(t, b))
                btn.pack(anchor="w", pady=(4, 0))
            else:
                self.cur["label"].config(
                    text="Stopped." if self.stop_event.is_set() else "No reply. Try asking again.",
                    fg=MUTED)
        self.cur = None
        self.set_busy(False)
        self.scroll_bottom()

    def set_busy(self, busy):
        self.busy = busy
        if busy:
            self.send_btn.configure(text="\u25A0", font=F(15, True))
            self.set_status("Thinking...", AMBER)
        else:
            self.send_btn.configure(text="\u2191", font=F(20, True))
            self.set_status("Ready", GREEN)

    def set_status(self, text, color):
        self.status.config(text="\u25CF  " + text, fg=color)

    # ---------- Actions ----------
    def send_text(self, text):
        if self.busy:
            return
        if self.welcome is not None:
            self.welcome.destroy()
            self.welcome = None
        self.add_user(text)
        self.reset_input()
        self.add_assistant()
        self.start_dots()
        self.set_busy(True)
        self.stop_event.clear()
        threading.Thread(target=self.run_agent, args=(text,), daemon=True).start()
        self.scroll_bottom()

    def new_chat(self):
        if self.busy:                      # stop first, then clear
            self.stop_event.set()
            self.after(200, self.new_chat)
            return
        self.messages = [make_system_message()]   # reloads memory.txt
        for w in self.col.winfo_children():
            if w is not self.spacer:
                w.destroy()
        self.wrap_labels = []
        self.cur = None
        self.cur_text = ""
        self.show_welcome()
        self.reset_input()

    def change_model(self, choice):
        self.model = choice
        threading.Thread(target=self.preload, daemon=True).start()

    # ---------- Background work ----------
    def startup(self):
        try:
            names = [m.model for m in ollama.list().models]
            if names and self.model not in names:
                same = [n for n in names if n.split(":")[0] == self.model.split(":")[0]]
                self.model = same[0] if same else names[0]
            self.events.put(("models", names))
        except Exception:
            pass
        self.preload()

    def preload(self):
        self.events.put(("status", ("Loading model...", AMBER)))
        try:
            ollama.chat(model=self.model, messages=[{"role": "user", "content": "hi"}],
                        keep_alive=KEEP_ALIVE, options={"num_predict": 1})
            self.events.put(("status", ("Ready", GREEN)))
        except Exception:
            self.events.put(("status", ("Can't reach Ollama", RED)))

    def trim_history(self):
        # drop the oldest turns (never the system message), cutting at a user message
        while len(self.messages) > MAX_MESSAGES:
            del self.messages[1]
            while len(self.messages) > 1 and self.messages[1].get("role") != "user":
                del self.messages[1]

    def run_agent(self, user_text):
        put = self.events.put
        try:
            self.trim_history()
            self.messages.append({"role": "user", "content": user_text})
            use_tools = needs_tools(user_text)

            while True:
                content = ""
                tool_calls = []
                decided = False     # have we seen the first real character yet?
                suppress = False    # True if the reply looks like a leaked raw tool call

                stream = ollama.chat(
                    model=self.model,
                    messages=self.messages,
                    tools=tools if use_tools else None,
                    stream=True,
                    keep_alive=KEEP_ALIVE,
                    options=OPTIONS,
                )
                for chunk in stream:
                    if self.stop_event.is_set():
                        break
                    piece = chunk.message.content or ""
                    if piece:
                        content += piece
                        if not decided and content.strip():
                            decided = True
                            suppress = content.lstrip().startswith("{")
                            if not suppress:
                                put(("token", content))
                        elif decided and not suppress:
                            put(("token", piece))
                    if chunk.message.tool_calls:
                        tool_calls.extend(chunk.message.tool_calls)

                if self.stop_event.is_set():
                    if content.strip() and not suppress:
                        self.messages.append({"role": "assistant", "content": content})
                    return

                # Raw JSON instead of a real answer -> replace it
                if suppress and not tool_calls:
                    content = "Sorry, I got confused. Could you say that again?"
                    put(("token", content))

                assistant_msg = {"role": "assistant", "content": content}
                if tool_calls:
                    assistant_msg["tool_calls"] = tool_calls
                self.messages.append(assistant_msg)

                if not tool_calls:
                    break

                for call in tool_calls:
                    fn = available.get(call.function.name)
                    if fn is None:
                        result = "Error: that tool does not exist. Answer without tools."
                    else:
                        try:
                            result = fn(**call.function.arguments)
                        except Exception as e:
                            result = f"Error: {e}"
                        try:
                            args = ", ".join(f"{k}={str(v)[:30]!r}"
                                             for k, v in call.function.arguments.items())
                        except Exception:
                            args = ""
                        put(("tool", f"{call.function.name}({args})"))
                    self.messages.append({
                        "role": "tool",
                        "tool_name": call.function.name,
                        "content": str(result),
                    })
        except Exception as e:
            put(("error", str(e)))
        finally:
            put(("done", None))

    # ---------- Worker -> window ----------
    def poll(self):
        try:
            was_bottom = self.at_bottom()
            tokens = ""
            changed = False
            while True:
                try:
                    kind, data = self.events.get_nowait()
                except queue.Empty:
                    break
                changed = True
                if kind == "token":
                    tokens += data
                    continue
                if tokens:
                    self.append_tokens(tokens)
                    tokens = ""
                self.handle(kind, data)
            if tokens:
                self.append_tokens(tokens)
            if changed and was_bottom:
                self.scroll_bottom()
        except Exception:
            traceback.print_exc()
        self.after(30, self.poll)

    def handle(self, kind, data):
        if kind == "tool" and self.cur:
            if self.cur_text.strip():
                self.cur_text += "\n\n"
            chip = ctk.CTkFrame(self.cur["body"], fg_color=CHIP, corner_radius=12)
            tk.Label(chip, text="\u2699  " + data, bg=CHIP, fg=MUTED,
                     font=(FONT, 10)).pack(padx=12, pady=4)
            chip.pack(anchor="w", pady=(2, 6), before=self.cur["label"])
        elif kind == "error":
            msg = data
            low = msg.lower()
            if "connect" in low or "refused" in low:
                msg = "I can't reach Ollama. Start the Ollama app, then try again."
            elif "not found" in low:
                msg = f"The model '{self.model}' isn't installed. Run: ollama pull {self.model}"
            if self.cur:
                self.dots_on = False
                self.cur["label"].config(text="\u26A0  " + msg, fg=RED)
                self.cur["error"] = True
        elif kind == "done":
            self.finish()
        elif kind == "status":
            if not self.busy:
                self.set_status(*data)
        elif kind == "models":
            self.model_menu.configure(values=data)
            self.model_menu.set(self.model)


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        try:  # lets Windows show our icon on the taskbar instead of Python's
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("myaiagent.chat.1")
        except Exception:
            pass
    ctk.set_appearance_mode("dark")
    App().mainloop()