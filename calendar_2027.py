import math
import random
import tkinter as tk
import tkinter.font as tkfont

WIDTH, HEIGHT = 1000, 600
GOLD = "#ffb300"

# The four windows on the main screen (left, top, right, bottom)
WINDOWS = {
    "upper_left": (205, 130, 327, 252),
    "upper_right": (666, 137, 789, 260),
    "lower_left": (223, 431, 355, 563),
    "lower_right": (663, 400, 795, 532),
}
# Wobbly wires, each going from its window to 2027
WIRES = {
    "upper_left": [(330, 238), (370, 256), (399, 293), (408, 317),
                   (425, 343), (428, 370)],
    "upper_right": [(666, 258), (630, 282), (597, 293), (570, 315),
                    (548, 335), (540, 362)],
    "lower_left": [(357, 486), (397, 469), (445, 454), (460, 434),
                   (468, 408)],
    "lower_right": [(663, 501), (627, 494), (600, 481), (561, 467),
                    (528, 434), (510, 404)],
}
# Generator slots: (x, y, shape)
SLOTS = [(550, 180, "diamond"), (630, 180, "triangle"),
         (550, 250, "circle"), (630, 250, "bar")]
# Where the fragments start: (x, y, shape)
FRAGMENTS = [(260, 210, "diamond"), (190, 330, "triangle"),
             (350, 390, "circle"), (440, 300, "bar")]
# The wire inside the minigame room, going down to 2027
GAME_WIRE = [(240, 440), (200, 505), (170, 480), (120, 480),
             (110, 530), (100, 570)]


def line_points(corners, steps=12):
    """Points along a wire made of straight pieces."""
    points = [corners[0]]
    for (x1, y1), (x2, y2) in zip(corners, corners[1:]):
        for i in range(1, steps + 1):
            points.append((x1 + (x2 - x1) * i / steps,
                           y1 + (y2 - y1) * i / steps))
    return points
# The wheel minigame
WHEEL_X, WHEEL_Y, WHEEL_R = 300, 280, 130
TOP_SPEED = 0.55    # needle at the far right (lower = easier)
GREEN_FROM = 0.65   # where the green zone starts (0 to 1)
HOLD_TICKS = 75     # stay in green about 3 seconds

# The obby: platforms as (left, top, right, bottom)
PLATFORMS = [(40, 400, 170, 420), (250, 370, 350, 390), (430, 320, 520, 340),
             (610, 360, 690, 380), (790, 420, 960, 440)]
START = (80, 366)          # top-left corner of the player at the start
LEVER_X, LEVER_Y = 900, 420
RUN_SPEED, JUMP_SPEED, GRAVITY = 8, 17, 1.6
OBBY_WIRE = [(900, 440), (900, 540), (560, 565), (300, 545), (155, 570)]

# The breaker box (like DOORS, door 100)
ROUND_TICKS = [50, 38, 30]  # time per number in each round (25 = 1 second)
PANEL_WIRE = [(500, 535), (500, 570), (300, 545), (155, 570)]
AMBER, DIM = "#ffc98a", "#4a3426"


class Calendar:
    def __init__(self, root):
        self.root = root
        self.canvas = tk.Canvas(root, width=WIDTH, height=HEIGHT,
                                bg="white", highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        root.bind("<Escape>", lambda event: self.show_main())
        root.bind("<KeyPress>", self.on_key)
        root.bind("<KeyRelease>", self.on_key_up)
        self.keys = set()     # keys being held down

        self.powered = set()  # windows whose minigame you have won
        self.arrived = set()  # windows whose power has reached its digit
        self.job = None             # the running wire animation
        self.tick = 0
        self.show_main()
        self.animate()

    # ---------- main screen ----------
    def show_main(self):
        self.screen = "main"
        self.dragging = None
        self.stop_wire()
        c = self.canvas
        c.delete("all")

        for name, box in WINDOWS.items():
            points = line_points(WIRES[name])
            c.create_line(points, width=9, capstyle="round",
                          fill=GOLD if name in self.arrived else "black")
            if name in self.powered:
                left, top, right, bottom = box
                # soft rings around the window, widest and palest first
                for gap, color in ((14, "#fff3c4"), (9, "#ffe082"),
                                   (4, "#ffca28")):
                    c.create_rectangle(left - gap, top - gap, right + gap,
                                       bottom + gap, outline=color, width=6,
                                       tags="wglow")
                c.create_rectangle(*box, width=6, fill="#fff8e1",
                                   outline=GOLD)
            else:
                c.create_rectangle(*box, width=5, fill="white")

        font = ("Arial", -80, "bold")
        two = tkfont.Font(family="Arial", size=-80, weight="bold").measure("2")
        # which digit each window powers, and where that digit starts
        self.digits = {"upper_left": ("2", 525 - 3 * two),
                       "lower_left": ("0", 525 - 2 * two),
                       "upper_right": ("7", 525),
                       "lower_right": ("2", 525 - two)}
        for name, (digit, x) in self.digits.items():
            c.create_text(x, 382, text=digit, font=font, anchor="w",
                          tags=f"digit_{name}")
        for name in self.arrived:
            self.light_digit(name)

        # send the power along one newly won wire at a time
        for name in self.powered - self.arrived:
            self.run_wire(line_points(WIRES[name]), 2500,
                          lambda: self.power_reached(name))
            break

    def power_reached(self, name):
        self.arrived.add(name)
        self.show_main()

    def light_digit(self, name):
        c = self.canvas
        digit, x = self.digits[name]
        font = ("Arial", -80, "bold")
        # copies of the digit around it make the glow
        for i in range(16):
            c.create_text(x, 382, text=digit, font=font, anchor="w",
                          fill="#ffd54f", tags=f"{name}{i}")
        c.tag_raise(f"digit_{name}")
        c.itemconfig(f"digit_{name}", fill=GOLD)

    # ---------- wire animation ----------
    def run_wire(self, points, duration, done, step=1):
        """Light up a wire bit by bit, then call done()."""
        c = self.canvas
        c.delete("power")
        shown = points[:step + 1]
        c.create_line(shown, width=9, fill=GOLD, capstyle="round",
                      tags="power")
        x, y = shown[-1]
        c.create_oval(x - 11, y - 11, x + 11, y + 11, fill="#ffe082",
                      outline=GOLD, width=3, tags="power")
        if step < len(points) - 1:
            delay = duration // (len(points) - 1)
            self.job = self.root.after(delay, self.run_wire, points,
                                       duration, done, step + 1)
        else:
            c.delete(c.find_withtag("power")[-1])  # remove the spark
            self.job = None
            done()

    def stop_wire(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None

    # ---------- minigame ----------
    def show_game(self):
        self.screen = "game"
        c = self.canvas
        c.delete("all")

        c.create_text(500, 50, font=("Arial", -24, "bold"),
                      text="Drag the 4 fragments into the generator")
        c.create_rectangle(140, 100, 740, 440, width=5)
        c.create_rectangle(505, 135, 680, 295, width=5, tags="generator")
        c.create_line(GAME_WIRE, width=9, capstyle="round")
        c.create_text(100, 570, text="2027", font=("Arial", -48, "bold"))
        c.create_text(900, 570, text="Back (Esc)", font=("Arial", -20),
                      tags="back")

        for x, y, shape in SLOTS:
            self.draw_shape(x, y, shape, outline="#bbbbbb", fill="white")

        self.slot_used = [False] * len(SLOTS)
        self.pieces = []
        for x, y, shape in FRAGMENTS:
            item = self.draw_shape(x, y, shape, outline="black", fill="#dddddd")
            self.pieces.append({"item": item, "x": x, "y": y,
                                "home": (x, y), "shape": shape,
                                "placed": False})

    # ---------- wheel minigame ----------
    def show_wheel(self):
        self.screen = "wheel"
        self.stop_wire()
        c = self.canvas
        c.delete("all")
        self.angle = 0.0     # how far the wheel is turned
        self.turned = 0.0    # turning since the last tick
        self.speed = 0.0
        self.charge = 0
        self.mouse_angle = None

        c.create_text(500, 50, font=("Arial", -24, "bold"),
                      text="Spin the wheel fast. Keep the needle in the green!")
        c.create_oval(WHEEL_X - WHEEL_R, WHEEL_Y - WHEEL_R,
                      WHEEL_X + WHEEL_R, WHEEL_Y + WHEEL_R, width=10)
        self.draw_wheel()

        # gauge: red, yellow, green from left to right
        start = 180
        for share, color in ((0.4, "#e53935"), (GREEN_FROM - 0.4, "#fdd835"),
                             (1 - GREEN_FROM, "#43a047")):
            c.create_arc(580, 180, 860, 460, start=start, extent=-180 * share,
                         style="arc", outline=color, width=30)
            start -= 180 * share
        c.create_line(720, 320, 610, 320, width=6, capstyle="round",
                      tags="needle")
        c.create_oval(708, 308, 732, 332, fill="black")
        c.create_rectangle(600, 370, 840, 400, width=3)
        c.create_rectangle(602, 372, 602, 398, width=0, fill=GOLD,
                           tags="charge")
        c.create_text(720, 425, text="Generator charge", font=("Arial", -18))

        c.create_line(GAME_WIRE, width=9, capstyle="round")
        c.create_text(100, 570, text="2027", font=("Arial", -48, "bold"))
        c.create_text(900, 570, text="Back (Esc)", font=("Arial", -20))

    def draw_wheel(self):
        c = self.canvas
        c.delete("spokes")
        for i in range(6):
            a = self.angle + i * math.pi / 3
            c.create_line(WHEEL_X, WHEEL_Y,
                          WHEEL_X + WHEEL_R * math.cos(a),
                          WHEEL_Y + WHEEL_R * math.sin(a),
                          width=6, tags="spokes")
        x = WHEEL_X + WHEEL_R * math.cos(self.angle)
        y = WHEEL_Y + WHEEL_R * math.sin(self.angle)
        c.create_oval(x - 18, y - 18, x + 18, y + 18, fill=GOLD, width=4,
                      tags="spokes")

    def turn_wheel(self, x, y):
        now = math.atan2(y - WHEEL_Y, x - WHEEL_X)
        # shortest difference between the old and new mouse angle
        change = (now - self.mouse_angle + math.pi) % (2 * math.pi) - math.pi
        self.mouse_angle = now
        self.angle += change
        self.turned += change
        self.draw_wheel()

    def update_gauge(self):
        c = self.canvas
        # smooth the speed so the needle does not jump around
        self.speed = 0.9 * self.speed + 0.1 * self.turned
        self.turned = 0.0
        level = min(abs(self.speed) / TOP_SPEED, 1)
        a = math.pi * (1 - level)
        c.coords("needle", 720, 320,
                 720 + 110 * math.cos(a), 320 - 110 * math.sin(a))
        if level >= GREEN_FROM:
            self.charge += 1
        else:
            self.charge = max(self.charge - 1, 0)
        c.coords("charge", 602, 372,
                 602 + 236 * self.charge / HOLD_TICKS, 398)
        if self.charge >= HOLD_TICKS:
            self.win("lower_right")

    # ---------- obby ----------
    def show_obby(self):
        self.screen = "obby"
        self.stop_wire()
        self.keys.clear()
        c = self.canvas
        c.delete("all")

        c.create_text(500, 50, font=("Arial", -22, "bold"),
                      text="Move: A / D or arrows.  Jump: Space.  "
                           "Pull the lever: E")
        c.create_rectangle(0, 490, WIDTH, 515, fill="#e53935", width=0)
        for platform in PLATFORMS:
            c.create_rectangle(*platform, width=5, fill="#dddddd")
        c.create_line(OBBY_WIRE, width=9, capstyle="round")
        c.create_text(100, 570, text="2027", font=("Arial", -48, "bold"))
        c.create_text(900, 580, text="Back (Esc)", font=("Arial", -20))
        self.draw_lever(-30)
        c.create_rectangle(0, 0, 24, 34, fill="black", tags="player")
        self.respawn()

    def draw_lever(self, lean):
        c = self.canvas
        c.delete("lever")
        c.create_line(LEVER_X, LEVER_Y, LEVER_X + lean, LEVER_Y - 50,
                      width=8, tags="lever")
        c.create_oval(LEVER_X + lean - 11, LEVER_Y - 61,
                      LEVER_X + lean + 11, LEVER_Y - 39,
                      fill="#e53935" if lean < 0 else GOLD, tags="lever")
        c.create_rectangle(LEVER_X - 22, LEVER_Y - 10, LEVER_X + 22, LEVER_Y,
                           fill="black", tags="lever")

    def respawn(self):
        self.px, self.py = START
        self.vy = 0
        self.on_ground = True
        self.canvas.coords("player", self.px, self.py,
                           self.px + 24, self.py + 34)

    def update_obby(self):
        direction = 0
        if self.keys & {"a", "left"}:
            direction -= 1
        if self.keys & {"d", "right"}:
            direction += 1
        self.px = min(max(self.px + direction * RUN_SPEED, 0), WIDTH - 24)

        if self.on_ground and self.keys & {"space", "w", "up"}:
            self.vy = -JUMP_SPEED
        old_bottom = self.py + 34
        self.vy = min(self.vy + GRAVITY, 18)
        self.py += self.vy
        self.on_ground = False
        for left, top, right, bottom in PLATFORMS:
            # land only when falling onto a platform from above
            if (self.vy >= 0 and self.px + 24 > left and self.px < right
                    and old_bottom <= top <= self.py + 34):
                self.py, self.vy = top - 34, 0
                self.on_ground = True

        if self.py + 34 >= 490:   # touched the lava
            self.respawn()
        else:
            self.canvas.coords("player", self.px, self.py,
                               self.px + 24, self.py + 34)

    def on_key(self, event):
        key = event.keysym.lower()
        self.keys.add(key)
        if (key == "e" and self.screen == "obby" and self.on_ground
                and abs(self.px + 12 - LEVER_X) < 50
                and abs(self.py + 34 - LEVER_Y) < 5):
            self.draw_lever(30)
            self.win("upper_left")

    def on_key_up(self, event):
        self.keys.discard(event.keysym.lower())

    # ---------- breaker box ----------
    def show_breakers(self):
        self.screen = "breakers"
        self.stop_wire()
        c = self.canvas
        c.delete("all")
        c.create_rectangle(300, 20, 700, 535, fill="#3b3834", outline="black",
                           width=5)
        c.create_rectangle(320, 35, 680, 125, fill="#140b06", width=4)
        for i in range(10):
            x, y = self.switch_place(i)
            c.create_text(x + 18, y + 10, text=f"{i + 1:02}", fill="white",
                          font=("Consolas", -18, "bold"))
            c.create_rectangle(x + 46, y, x + 146, y + 44, fill="#1c1a18",
                               outline="#77706a", width=3)
        c.create_line(PANEL_WIRE, width=9, capstyle="round")
        c.create_text(100, 570, text="2027", font=("Arial", -48, "bold"))
        c.create_text(900, 580, text="Back (Esc)", font=("Arial", -20))
        c.create_text(150, 200, width=240, font=("Arial", -20),
                      justify="center",
                      text="Watch the number on top.\n\nFull square: switch "
                           "it ON.\nEmpty square: leave it OFF.\n\n"
                           "Get all 10 right, 3 rounds in a row.")
        self.round = 0
        self.new_round("Get ready")

    def switch_place(self, i):
        return 330 + (i % 2) * 190, 150 + (i // 2) * 75

    def new_round(self, message):
        self.switches = [False] * 10
        for i in range(10):
            self.draw_switch(i)
        self.wanted = [random.choice([True, False]) for _ in range(10)]
        self.order = random.sample(range(10), 10)
        self.step = -1        # -1 means we are still waiting to start
        self.ticks = 50
        self.draw_display(message)

    def draw_switch(self, i):
        c = self.canvas
        tag = f"switch{i}"
        c.delete(tag)
        x, y = self.switch_place(i)
        on = self.switches[i]
        knob = x + 112 if on else x + 52
        c.create_rectangle(knob, y + 6, knob + 28, y + 38, fill="#b8b0a6",
                           width=2, tags=tag)
        c.create_rectangle(x + 8, y + 24, x + 28, y + 44,
                           fill=AMBER if on else DIM, tags=tag)

    def draw_display(self, message=None):
        c = self.canvas
        c.delete("display")
        c.create_text(640, 65, text=f"{self.round}/3", fill=AMBER,
                      font=("Consolas", -28, "bold"), tags="display")
        for i in range(3):
            left = 608 + i * 23
            c.create_rectangle(left, 86, left + 17, 103, outline=AMBER,
                               width=3, fill=AMBER if i < self.round else "",
                               tags="display")
        if message:
            c.create_text(450, 80, text=message, fill=AMBER,
                          font=("Consolas", -28, "bold"), tags="display")
        else:
            number = self.order[self.step]
            c.create_text(390, 80, text=f"{number + 1:02}", fill=AMBER,
                          font=("Consolas", -46, "bold"), tags="display")
            c.create_rectangle(480, 58, 524, 102, outline=AMBER, width=6,
                               fill=AMBER if self.wanted[number] else "",
                               tags="display")

    def update_breakers(self):
        self.ticks -= 1
        if self.step >= 0:
            # the bar shows how much time is left for this number
            c = self.canvas
            c.delete("timer")
            share = max(self.ticks, 0) / ROUND_TICKS[self.round]
            c.create_rectangle(330, 112, 330 + 340 * share, 119, width=0,
                               fill="#c4572b", tags=("timer", "display"))
        if self.ticks > 0:
            return
        self.step += 1
        if self.step < 10:
            self.ticks = ROUND_TICKS[self.round]
            self.draw_display()
        elif self.switches == self.wanted:
            self.round += 1
            if self.round == 3:
                self.draw_display("POWER ON")
                self.win("lower_left")
            else:
                self.new_round("Good!")
        else:
            self.new_round("Try again")

    def click_breaker(self, x, y):
        if self.step < 0:
            return
        for i in range(10):
            left, top = self.switch_place(i)
            if left <= x <= left + 146 and top <= y <= top + 44:
                self.switches[i] = not self.switches[i]
                self.draw_switch(i)

    def draw_shape(self, x, y, shape, outline, fill):
        if shape == "diamond":
            points = (x, y - 24, x + 17, y, x, y + 24, x - 17, y)
        elif shape == "triangle":
            points = (x, y - 24, x + 24, y + 18, x - 24, y + 18)
        elif shape == "circle":
            return self.canvas.create_oval(x - 20, y - 20, x + 20, y + 20,
                                           outline=outline, fill=fill,
                                           width=5)
        else:
            points = (x - 8, y - 26, x + 8, y - 26,
                      x + 8, y + 26, x - 8, y + 26)
        return self.canvas.create_polygon(points, outline=outline,
                                          fill=fill, width=5)

    def move_piece(self, piece, x, y):
        self.canvas.move(piece["item"], x - piece["x"], y - piece["y"])
        piece["x"], piece["y"] = x, y

    # ---------- mouse ----------
    def on_press(self, event):
        x, y = event.x, event.y
        if self.screen == "main":
            for name, (left, top, right, bottom) in WINDOWS.items():
                if left <= x <= right and top <= y <= bottom:
                    self.open_window(name)
                    return
        elif self.screen == "breakers":
            if x > 830 and y > 560:
                self.show_main()
            else:
                self.click_breaker(x, y)
        elif self.screen == "obby":
            if x > 830 and y > 560:
                self.show_main()
        elif self.screen == "wheel":
            if x > 830 and y > 545:
                self.show_main()
            elif math.hypot(x - WHEEL_X, y - WHEEL_Y) < WHEEL_R + 40:
                self.mouse_angle = math.atan2(y - WHEEL_Y, x - WHEEL_X)
        elif self.screen == "game":
            if x > 830 and y > 545:
                self.show_main()
                return
            for piece in self.pieces:
                if (not piece["placed"] and abs(x - piece["x"]) < 30
                        and abs(y - piece["y"]) < 35):
                    self.dragging = piece
                    self.canvas.tag_raise(piece["item"])
                    return

    def on_drag(self, event):
        if self.screen == "wheel" and self.mouse_angle is not None:
            self.turn_wheel(event.x, event.y)
        elif self.dragging:
            self.move_piece(self.dragging, event.x, event.y)

    def on_release(self, event):
        self.mouse_angle = None
        piece, self.dragging = self.dragging, None
        if not piece:
            return
        for i, (x, y, shape) in enumerate(SLOTS):
            close = math.hypot(event.x - x, event.y - y) < 40
            if close and shape == piece["shape"] and not self.slot_used[i]:
                self.move_piece(piece, x, y)
                self.canvas.itemconfig(piece["item"], fill=GOLD)
                self.slot_used[i] = True
                piece["placed"] = True
                if all(self.slot_used):
                    self.win("upper_right")
                return
        self.move_piece(piece, *piece["home"])   # wrong spot: go back

    def open_window(self, name):
        if name == "upper_left":
            self.show_obby()
        elif name == "upper_right":
            self.show_game()
        elif name == "lower_left":
            self.show_breakers()
        else:
            self.show_wheel()

    def win(self, name):
        self.screen = "won"
        self.powered.add(name)
        self.arrived.discard(name)
        if name == "upper_right":
            self.canvas.itemconfig("generator", outline=GOLD)
        # light the room wire slowly, wait a moment, then show the calendar
        wire = {"upper_left": OBBY_WIRE,
                "lower_left": PANEL_WIRE}.get(name, GAME_WIRE)
        self.run_wire(line_points(wire), 2500, self.wait_then_main)

    def wait_then_main(self):
        self.job = self.root.after(600, self.show_main)

    # ---------- glow animation ----------
    def animate(self):
        self.tick += 1
        wave = math.sin(self.tick / 8)
        if self.screen == "breakers":
            self.update_breakers()
        elif self.screen == "obby":
            self.update_obby()
        elif self.screen == "wheel":
            self.update_gauge()
        elif self.screen == "main":
            radius = 6 + 3 * wave
            self.canvas.itemconfig("wglow", width=radius)
            for name in self.arrived:
                x = self.digits[name][1]
                for i in range(16):
                    angle = i * math.pi / 8
                    self.canvas.coords(f"{name}{i}",
                                       x + radius * math.cos(angle),
                                       382 + radius * math.sin(angle))
        self.root.after(40, self.animate)


if __name__ == "__main__":
    root = tk.Tk()
    root.title("2027")
    root.resizable(False, False)
    Calendar(root)
    root.mainloop()