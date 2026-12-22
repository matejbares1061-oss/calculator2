import ctypes
import math
import tkinter as tk
from tkinter import filedialog, messagebox

# Makes Windows draw the window sharply instead of stretching a blurry bitmap
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

try:
    from PIL import Image, ImageTk, ImageOps, ImageDraw, ImageEnhance, ImageFilter
except ImportError:
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("Pillow is needed", "Install it with:  python -m pip install pillow")
    raise SystemExit

# ---------- Window and scale ----------
window = tk.Tk()
window.title("Calculator")

DPI = max(1.0, window.winfo_fpixels("1i") / 96)   # Windows scaling (100%, 125%...)
S = DPI                                            # current scale, changes when you resize

def s(v):
    """Convert a design size to real pixels at the current scale."""
    return int(round(v * S))

CW, CH = s(340), s(560)          # current canvas size in pixels
ox, oy = 0, 0                    # offset that keeps the calculator centered
BG = "#0a3d7a"
BORDER = "#9cc7f2"

current = ""
anim_job = None
resize_job = None
user_image = None
photos = []
centers = {}
display_text = None
display_outline = None
card_win = None

window.minsize(int(250 * DPI), int(410 * DPI))
canvas = tk.Canvas(window, width=CW, height=CH, bg=BG, highlightthickness=0)
canvas.pack(fill="both", expand=True)

# ---------- Helpers ----------
def lerp(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def rounded_points(x1, y1, x2, y2, r):
    r = min(r, (y2 - y1) / 2, (x2 - x1) / 2)
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]

# ---------- Background ----------
def default_background(w, h):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(10 + 30 * t), int(61 + 90 * t), int(122 + 90 * t)))
    blobs = [(0.2, 0.25, 0.3, (255, 120, 170)), (0.8, 0.5, 0.3, (120, 255, 200)),
             (0.3, 0.85, 0.25, (255, 200, 90))]
    for fx, fy, fr, col in blobs:
        r = int(min(w, h) * fr)
        cx, cy = int(w * fx), int(h * fy)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
    return img.filter(ImageFilter.GaussianBlur(s(6)))

def make_base():
    """Background for the whole window. The picture is resized to fit inside it."""
    if user_image is None:
        return default_background(CW, CH)

    iw, ih = user_image.size
    base = ImageOps.fit(user_image, (CW, CH), Image.LANCZOS)
    base = base.filter(ImageFilter.GaussianBlur(s(20)))
    base = ImageEnhance.Brightness(base).enhance(0.8)

    scale = min(CW / iw, CH / ih)
    w, h = max(1, int(iw * scale)), max(1, int(ih * scale))
    pic = user_image.resize((w, h), Image.LANCZOS)
    base.paste(pic, ((CW - w) // 2, (CH - h) // 2))
    return base

# ---------- Liquid glass tile ----------
def glass_tile(blurred, x, y, w, h, hover=False):
    r = s(18) if min(w, h) >= s(60) else s(14)
    SS = 4                                           # supersampling = smooth edges

    tile = blurred.crop((x, y, x + w, y + h)).convert("RGBA")
    tile = ImageEnhance.Brightness(tile).enhance(1.25 if hover else 1.12)
    tile = ImageEnhance.Color(tile).enhance(1.3)
    tile = Image.alpha_composite(tile, Image.new("RGBA", (w, h), (255, 255, 255, 75 if hover else 38)))

    sheen = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    for yy in range(h // 2):
        sd.line([(0, yy), (w, yy)], fill=(255, 255, 255, int(70 * (1 - yy / (h / 2)))))
    tile = Image.alpha_composite(tile, sheen)

    bw = max(2, s(2))
    border = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        (SS, SS, w * SS - SS - 1, h * SS - SS - 1), radius=r * SS,
        outline=(255, 255, 255, 170), width=bw * SS)
    tile = Image.alpha_composite(tile, border.resize((w, h), Image.LANCZOS))

    mask = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=r * SS, fill=255)
    tile.putalpha(mask.resize((w, h), Image.LANCZOS))
    return tile

# ---------- Display ----------
def show(text, dy=0, color="white"):
    size = 37 if len(text) <= 10 else 27 if len(text) <= 16 else 19
    canvas.itemconfig(display_text, text=text, fill=color, font=("Arial", -s(size)))
    canvas.coords(display_text, ox + s(315), oy + s(105) + dy)

# ---------- Animation for "=" ----------
def animate_equals(result):
    global anim_job
    steps = 18
    cx, cy = centers["="]
    ring = canvas.create_oval(cx, cy, cx, cy, outline="white", width=s(4))

    def frame(i):
        global anim_job
        t = i / steps
        e = 1 - (1 - t) ** 3
        r = s(10) + s(110) * e
        canvas.coords(ring, cx - r, cy - r, cx + r, cy + r)
        canvas.itemconfig(ring, width=max(1, s(4) * (1 - t)))
        show(result, dy=s(30) * (1 - e), color=lerp("#9cc0e8", "#ffffff", e))
        canvas.itemconfig(display_outline, outline=lerp("#ffffff", BORDER, e))
        if i < steps:
            anim_job = window.after(16, lambda: frame(i + 1))
        else:
            canvas.delete(ring)
            anim_job = None

    frame(0)

def stop_animation():
    global anim_job
    if anim_job is not None:
        window.after_cancel(anim_job)
        anim_job = None
        for item in canvas.find_all():
            if canvas.type(item) == "oval":
                canvas.delete(item)
        canvas.itemconfig(display_outline, outline=BORDER)

# ---------- Calculator logic ----------
def press(key):
    global current
    stop_animation()
    if key == "C":
        current = ""
        show("")
    elif key == "=":
        if current == "":
            return
        try:
            result = str(eval(current))
            if result.endswith(".0"):
                result = result[:-2]
            current = result
            animate_equals(result)
        except Exception:
            current = ""
            show("Error")
    else:
        if current == "Error":
            current = ""
        current += key
        show(current)

# ---------- Background picking ----------
def choose_background():
    global user_image
    path = filedialog.askopenfilename(
        title="Choose a background image",
        filetypes=[("Images", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"), ("All files", "*.*")])
    if not path:
        return
    try:
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    except Exception as err:
        messagebox.showerror("Could not open image", str(err))
        return
    user_image = img
    build_ui()

def reset_background():
    global user_image
    user_image = None
    build_ui()

# ---------- Get-well card ----------
CARD_RED = "#c8342f"
CARD_CREAM = "#fff6e6"
CARD_GREEN = "#1f7a3a"
CARD_DARK = "#7a1d22"
CARD_W, CARD_H = 440, 620          # card size in design units

def render_card(scale):
    """Draws the card at 3x size, then shrinks it, so the edges are smooth."""
    K = 3
    U = scale * K
    W, H = int(CARD_W * U), int(CARD_H * U)
    img = Image.new("RGB", (W, H), CARD_DARK)
    d = ImageDraw.Draw(img)

    def scallop(m, r):
        mask = Image.new("L", (W, H), 0)
        md = ImageDraw.Draw(mask)
        x1, y1, x2, y2 = m * U, m * U, (CARD_W - m) * U, (CARD_H - m) * U
        md.rectangle((x1, y1, x2, y2), fill=255)
        rr = r * U

        def along(ax, ay, bx, by):
            n = max(1, round(math.hypot(bx - ax, by - ay) / (rr * 1.7)))
            for i in range(n + 1):
                cx = ax + (bx - ax) * i / n
                cy = ay + (by - ay) * i / n
                md.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=255)

        along(x1, y1, x2, y1)
        along(x2, y1, x2, y2)
        along(x2, y2, x1, y2)
        along(x1, y2, x1, y1)
        return mask

    img.paste(CARD_RED, mask=scallop(26, 16))
    img.paste(CARD_CREAM, mask=scallop(31, 16))

    def bezier(p0, p1, p2, p3, n=50):
        pts = []
        for i in range(n + 1):
            t = i / n
            x = (1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t ** 2 * p2[0] + t ** 3 * p3[0]
            y = (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t ** 2 * p2[1] + t ** 3 * p3[1]
            pts.append((x * U, y * U))
        return pts

    def stroke(pts, w=4, col=CARD_RED):
        d.line(pts, fill=col, width=int(w * U), joint="curve")
        r = w * U / 2
        for (x, y) in (pts[0], pts[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)

    def mirror(p):
        return (CARD_W - p[0], p[1])

    # Bow
    bx, by = 220, 64
    loop = [(bx, by), (140, 12), (125, 105), (bx, by)]
    tail = [(bx, by), (205, 92), (195, 105), (178, 135)]
    stroke(bezier(*loop), 4)
    stroke(bezier(*[mirror(p) for p in loop]), 4)
    stroke(bezier(*tail), 4)
    stroke(bezier(*[mirror(p) for p in tail]), 4)
    d.ellipse(((bx - 9) * U, (by - 9) * U, (bx + 9) * U, (by + 9) * U), fill=CARD_RED)

    # Heart
    heart = []
    for i in range(121):
        t = 2 * math.pi * i / 120
        hx = 16 * math.sin(t) ** 3
        hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        heart.append(((220 + hx * 5.2) * U, (350 + hy * 5.2) * U))
    d.polygon(heart, fill="#fbd9d3")
    stroke(heart, 4)

    # Band-aid across the heart
    bw, bh = 150, 44
    band = Image.new("RGBA", (int(bw * U), int(bh * U)), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rounded_rectangle((0, 0, band.width - 1, band.height - 1), radius=int(bh * U / 2),
                         fill="#f2c98a", outline=CARD_RED, width=int(3 * U))
    bd.rectangle((band.width * 0.37, 4 * U, band.width * 0.63, band.height - 4 * U),
                 fill="#fbe3b9", outline=CARD_RED, width=int(2 * U))
    for fx in (0.14, 0.24, 0.76, 0.86):
        for fy in (0.33, 0.67):
            cx, cy, r = band.width * fx, band.height * fy, 2.2 * U
            bd.ellipse((cx - r, cy - r, cx + r, cy + r), fill=CARD_RED)
    band = band.rotate(35, expand=True, resample=Image.BICUBIC)
    img.paste(band, (int(220 * U - band.width / 2), int(350 * U - band.height / 2)), band)

    # Sparkles
    def star(cx, cy, r):
        pts = []
        for i in range(8):
            rad = r if i % 2 == 0 else r * 0.22
            ang = math.radians(i * 45 - 90)
            pts.append(((cx + rad * math.cos(ang)) * U, (cy + rad * math.sin(ang)) * U))
        return pts + [pts[0]]

    stroke(star(345, 255, 24), 3)
    stroke(star(98, 430, 20), 3)
    stroke(star(110, 270, 11), 3)
    for (dx, dy) in ((372, 300), (85, 345), (330, 440)):
        r = 3.5 * U
        d.ellipse((dx * U - r, dy * U - r, dx * U + r, dy * U + r), outline=CARD_RED, width=int(2 * U))

    return img.resize((int(CARD_W * scale), int(CARD_H * scale)), Image.LANCZOS)

def open_card():
    global card_win
    if card_win is not None and card_win.winfo_exists():
        card_win.lift()
        card_win.focus_force()
        return

    cs = min(DPI, window.winfo_screenheight() * 0.88 / CARD_H)    # fit on small screens
    top = tk.Toplevel(window)
    top.title("Get Well Card")
    top.resizable(False, False)
    top.configure(bg=CARD_DARK)
    top.bind("<Escape>", lambda e: top.destroy())
    card_win = top

    photo = ImageTk.PhotoImage(render_card(cs))
    top.photo = photo                                   # keep the image alive
    cv = tk.Canvas(top, width=photo.width(), height=photo.height(),
                   highlightthickness=0, bg=CARD_DARK)
    cv.pack()
    cv.create_image(0, 0, anchor="nw", image=photo)

    def px(v):
        return int(v * cs)

    cv.create_text(px(220), px(150), text="GET WELL", fill=CARD_GREEN,
                   font=("Ink Free", -px(30), "bold"))
    cv.create_text(px(220), px(207), text="Soon, Mom!", fill=CARD_GREEN,
                   font=("Ink Free", -px(58), "bold"))
    cv.create_text(px(220), px(505), text="Feel better soon", fill=CARD_RED,
                   font=("Ink Free", -px(36)))
    cv.create_text(px(220), px(548), text="Love you, always", fill=CARD_RED,
                   font=("Ink Free", -px(26)))

# ---------- Build the whole interface ----------
def build_ui():
    global display_text, display_outline, centers, photos, ox, oy
    stop_animation()
    canvas.delete("all")
    centers, photos = {}, []

    # center the calculator inside the window
    ox = max(0, (CW - s(340)) // 2)
    oy = max(0, (CH - s(560)) // 2)

    base = make_base()
    bg_photo = ImageTk.PhotoImage(base)
    photos.append(bg_photo)
    canvas.create_image(0, 0, anchor="nw", image=bg_photo)

    blurred = base.filter(ImageFilter.GaussianBlur(s(12)))

    def make_button(text, x, y, w=70, h=70, command=None, size=27):
        x, y, w, h = ox + s(x), oy + s(y), s(w), s(h)
        normal = ImageTk.PhotoImage(glass_tile(blurred, x, y, w, h))
        hover = ImageTk.PhotoImage(glass_tile(blurred, x, y, w, h, hover=True))
        photos.extend([normal, hover])
        tag = "btn%d" % len(centers)
        shape = canvas.create_image(x, y, anchor="nw", image=normal, tags=tag)
        off = max(1, s(1))
        canvas.create_text(x + w / 2 + off, y + h / 2 + off, text=text, fill="#0b2a52",
                           font=("Arial", -s(size)), tags=tag)
        canvas.create_text(x + w / 2, y + h / 2, text=text, fill="white",
                           font=("Arial", -s(size)), tags=tag)
        centers[text] = (x + w / 2, y + h / 2)
        canvas.tag_bind(tag, "<Button-1>", lambda e: command())
        canvas.tag_bind(tag, "<Enter>", lambda e: (canvas.itemconfig(shape, image=hover),
                                                    canvas.config(cursor="hand2")))
        canvas.tag_bind(tag, "<Leave>", lambda e: (canvas.itemconfig(shape, image=normal),
                                                    canvas.config(cursor="")))

    # Display
    dx, dy = ox + s(15), oy + s(65)
    dpic = ImageTk.PhotoImage(glass_tile(blurred, dx, dy, s(310), s(80)))
    photos.append(dpic)
    canvas.create_image(dx, dy, anchor="nw", image=dpic)
    display_outline = canvas.create_polygon(
        rounded_points(dx, dy, ox + s(325), oy + s(145), s(18)), smooth=True,
        fill="", outline=BORDER, width=max(2, s(2)))
    display_text = canvas.create_text(ox + s(315), oy + s(105), anchor="e", text="",
                                      fill="white", font=("Arial", -s(37)))

    # Top buttons
    make_button("Background", 15, 15, 130, 40, choose_background, size=17)
    make_button("Reset", 155, 15, 80, 40, reset_background, size=17)
    make_button("Mom", 245, 15, 80, 40, open_card, size=17)

    # Calculator buttons
    layout = [
        ("7", 0, 0), ("8", 0, 1), ("9", 0, 2), ("/", 0, 3),
        ("4", 1, 0), ("5", 1, 1), ("6", 1, 2), ("*", 1, 3),
        ("1", 2, 0), ("2", 2, 1), ("3", 2, 2), ("-", 2, 3),
        ("0", 3, 0), (".", 3, 1), ("=", 3, 2),
    ]
    for text, r, c in layout:
        make_button(text, 15 + c * 80, 160 + r * 80, command=lambda k=text: press(k))

    make_button("+", 255, 400, 70, 150, lambda: press("+"))
    make_button("C", 15, 480, 230, 70, lambda: press("C"))

    show(current)

# ---------- Resizing ----------
def apply_size():
    """Runs after you stop dragging the window edge."""
    global S, CW, CH, resize_job
    resize_job = None
    w, h = canvas.winfo_width(), canvas.winfo_height()
    if w < 50 or h < 50 or (w, h) == (CW, CH):
        return
    CW, CH = w, h
    S = min(w / 340, h / 560)          # calculator grows or shrinks with the window
    build_ui()

def on_resize(event):
    global resize_job
    if resize_job is not None:
        window.after_cancel(resize_job)
    resize_job = window.after(150, apply_size)    # wait until dragging stops

canvas.bind("<Configure>", on_resize)

build_ui()
window.mainloop()