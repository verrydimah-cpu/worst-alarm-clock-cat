#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat.

One caption-free 1024x1024 PNG: a tiny four-armed alarm clock does
everything at once -- trumpet, frying pan, megaphone, blanket tug --
while a giant orange cat sleeps blissfully through all of it.
Pure standard library, deterministic, no text in the picture.
"""
import math
import os
import struct
import zlib

W = H = 1024
OUTLINE = (31, 42, 58)


def hexc(s):
    return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def set_row_gradient(self, top, bottom, y0=0, y1=H):
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0 - 1)
            r = int(top[0] + (bottom[0] - top[0]) * t)
            g = int(top[1] + (bottom[1] - top[1]) * t)
            b = int(top[2] + (bottom[2] - top[2]) * t)
            row = bytes((r, g, b)) * W
            self.px[y * W * 3:(y + 1) * W * 3] = row

    def _blend(self, x, y, color, a):
        if a <= 0.0 or x < 0 or y < 0 or x >= W or y >= H:
            return
        i = (y * W + x) * 3
        if a >= 1.0:
            self.px[i], self.px[i + 1], self.px[i + 2] = color
        else:
            ia = 1.0 - a
            self.px[i] = int(self.px[i] * ia + color[0] * a)
            self.px[i + 1] = int(self.px[i + 1] * ia + color[1] * a)
            self.px[i + 2] = int(self.px[i + 2] * ia + color[2] * a)

    def _sdf_fill(self, bbox, sdf, color, alpha=1.0):
        x0, y0, x1, y1 = bbox
        x0 = max(0, int(x0)); y0 = max(0, int(y0))
        x1 = min(W - 1, int(x1) + 1); y1 = min(H - 1, int(y1) + 1)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                d = sdf(x + 0.5, y + 0.5)
                a = alpha * min(1.0, max(0.0, 0.5 - d))
                if a > 0.0:
                    self._blend(x, y, color, a)

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, alpha=1.0, outline=0):
        if outline:
            self.ellipse(cx, cy, rx + outline, ry + outline, OUTLINE,
                         rot=rot, alpha=alpha)
        cs, sn = math.cos(rot), math.sin(rot)
        m = max(rx, ry) + 2

        def sdf(x, y):
            dx, dy = x - cx, y - cy
            u = (dx * cs + dy * sn) / rx
            v = (-dx * sn + dy * cs) / ry
            return (math.sqrt(u * u + v * v) - 1.0) * min(rx, ry)

        self._sdf_fill((cx - m, cy - m, cx + m, cy + m), sdf, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0, outline=0):
        self.ellipse(cx, cy, r, r, color, alpha=alpha, outline=outline)

    def capsule(self, x1, y1, x2, y2, w, color, alpha=1.0, outline=0):
        if outline:
            self.capsule(x1, y1, x2, y2, w + outline * 2, OUTLINE, alpha)
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy or 1.0
        r = w / 2.0

        def sdf(x, y):
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / ln2))
            ex, ey = x1 + t * dx - x, y1 + t * dy - y
            return math.sqrt(ex * ex + ey * ey) - r

        m = r + 2
        self._sdf_fill((min(x1, x2) - m, min(y1, y2) - m,
                        max(x1, x2) + m, max(y1, y2) + m), sdf, color, alpha)

    def polygon(self, pts, color, alpha=1.0, outline=0):
        if outline:
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            big = []
            for x, y in pts:
                dx, dy = x - cx, y - cy
                d = math.hypot(dx, dy) or 1.0
                big.append((x + dx / d * outline, y + dy / d * outline))
            self.polygon(big, OUTLINE, alpha)

        def sdf(x, y):
            inside = False
            dmin = 1e9
            n = len(pts)
            for i in range(n):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % n]
                if (ay > y) != (by > y):
                    if x < (bx - ax) * (y - ay) / (by - ay) + ax:
                        inside = not inside
                ex, ey = bx - ax, by - ay
                ln2 = ex * ex + ey * ey or 1.0
                t = max(0.0, min(1.0, ((x - ax) * ex + (y - ay) * ey) / ln2))
                dmin = min(dmin, math.hypot(x - ax - t * ex, y - ay - t * ey))
            return -dmin if inside else dmin

        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        self._sdf_fill((min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2),
                       sdf, color, alpha)

    def arc(self, cx, cy, r, w, a0, a1, color, alpha=1.0):
        """Ring band between angles a0..a1 (radians, screen coords)."""
        def sdf(x, y):
            dx, dy = x - cx, y - cy
            d = abs(math.hypot(dx, dy) - r) - w / 2.0
            ang = math.atan2(dy, dx)
            # angular distance outside [a0, a1]
            def wrap(a):
                while a > math.pi:
                    a -= 2 * math.pi
                while a < -math.pi:
                    a += 2 * math.pi
                return a
            rel = wrap(ang - a0)
            span = wrap(a1 - a0)
            if span < 0:
                rel, span = wrap(a0 - ang), -span
            if 0.0 <= rel <= span:
                return d
            over = min(abs(rel), abs(rel - span))
            return math.hypot(max(d, 0.0), over * r) if d > 0 else over * r - w / 2.0

        m = r + w / 2 + 2
        self._sdf_fill((cx - m, cy - m, cx + m, cy + m), sdf, color, alpha)

    def rrect(self, cx, cy, hw, hh, rad, color, rot=0.0, alpha=1.0, outline=0):
        if outline:
            self.rrect(cx, cy, hw + outline, hh + outline, rad + outline,
                       OUTLINE, rot, alpha)
        cs, sn = math.cos(rot), math.sin(rot)

        def sdf(x, y):
            dx, dy = x - cx, y - cy
            u = abs(dx * cs + dy * sn) - (hw - rad)
            v = abs(-dx * sn + dy * cs) - (hh - rad)
            ax, ay = max(u, 0.0), max(v, 0.0)
            return math.hypot(ax, ay) + min(max(u, v), 0.0) - rad

        m = math.hypot(hw, hh) + 2
        self._sdf_fill((cx - m, cy - m, cx + m, cy + m), sdf, color, alpha)

    def save_png(self, path):
        raw = bytearray()
        stride = W * 3
        for y in range(H):
            raw.append(0)
            raw += self.px[y * stride:(y + 1) * stride]

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
               + chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)


def draw():
    c = Canvas()
    # ---- night room -------------------------------------------------
    c.set_row_gradient(hexc("#1b2a52"), hexc("#2a6b74"))
    # moon + stars
    c.circle(452, 96, 40, hexc("#f7e8b0"))
    c.circle(472, 82, 34, hexc("#1d2c55"))
    for sx, sy, sr in [(300, 80, 5), (430, 140, 4), (560, 70, 5), (700, 110, 4),
                       (850, 70, 5), (950, 150, 4), (640, 190, 3), (210, 220, 4),
                       (920, 260, 3), (90, 320, 3), (480, 230, 3), (780, 200, 3)]:
        c.circle(sx, sy, sr, hexc("#ffeeb8"), alpha=0.9)
    # floor + rug
    c.rrect(512, 950, 560, 130, 40, hexc("#17394a"))
    c.ellipse(560, 905, 470, 105, hexc("#7c4d9e"))
    c.ellipse(560, 905, 420, 86, hexc("#8f5fb4"))
    c.ellipse(560, 905, 330, 62, hexc("#7c4d9e"))

    orange = hexc("#f49a38")
    orange_dark = hexc("#d97706")
    cream = hexc("#fff1d6")
    pink = hexc("#e56b7f")

    # ---- giant cat bed / pillow ------------------------------------
    c.ellipse(600, 800, 400, 130, hexc("#12303f"), alpha=0.45)  # shadow
    c.rrect(610, 770, 390, 115, 90, hexc("#ffd9a0"), outline=7)
    c.rrect(610, 745, 390, 95, 80, hexc("#ffe7bd"))

    # ---- cat tail (behind body, curling up on the right) ------------
    tail_pts = [(880, 760), (955, 720), (972, 630), (945, 555)]
    for i in range(len(tail_pts) - 1):
        c.capsule(*tail_pts[i], *tail_pts[i + 1], 60, orange, outline=7)
    c.circle(942, 542, 33, orange, outline=7)
    for tx, ty in [(958, 685), (966, 605), (950, 562)]:
        c.capsule(tx - 20, ty + 12, tx + 18, ty - 14, 15, orange_dark)

    # ---- cat body: sprawled on its back, belly up -------------------
    c.ellipse(590, 660, 330, 195, orange, rot=-0.06, outline=8)
    # back stripes
    for sx, sy, rot in [(360, 580, 0.5), (430, 545, 0.35), (520, 525, 0.2),
                        (790, 560, -0.4), (850, 620, -0.6)]:
        c.ellipse(sx, sy, 16, 44, orange_dark, rot=rot)
    # belly
    c.ellipse(575, 685, 215, 128, cream, rot=-0.06)
    # hind paws sticking up / out
    c.capsule(360, 760, 300, 845, 74, orange, outline=7)
    c.ellipse(292, 862, 52, 40, orange, rot=0.5, outline=7)
    for tx in (-24, 0, 24):
        c.ellipse(292 + tx, 880, 10, 13, pink)
    c.ellipse(292, 858, 17, 14, pink)
    c.capsule(800, 770, 880, 845, 74, orange, outline=7)
    c.ellipse(892, 860, 52, 40, orange, rot=-0.5, outline=7)
    for tx in (-24, 0, 24):
        c.ellipse(892 + tx, 878, 10, 13, pink)
    c.ellipse(892, 856, 17, 14, pink)
    # front paws draped over belly
    c.capsule(470, 640, 520, 720, 58, orange, outline=7)
    c.circle(528, 732, 36, orange, outline=7)
    c.capsule(665, 630, 640, 715, 58, orange, outline=7)
    c.circle(638, 728, 36, orange, outline=7)
    for px, py in [(528, 732), (638, 728)]:
        c.capsule(px - 14, py + 16, px - 14, py + 30, 6, orange_dark)
        c.capsule(px + 12, py + 16, px + 12, py + 30, 6, orange_dark)

    # ---- blanket draped over the cat, corner stretched toward clock -
    c.polygon([(318, 762), (430, 742), (545, 758), (655, 748), (720, 792),
               (712, 868), (640, 842), (545, 878), (450, 845), (368, 878),
               (330, 820)], hexc("#5b8dd9"), outline=7)
    for bx, by in [(445, 800), (560, 812), (650, 798), (500, 845)]:
        c.circle(bx, by, 12, hexc("#bcd6f7"))
    # fold lines + tension creases running to the pulled corner
    c.capsule(340, 772, 520, 800, 9, hexc("#3f6fb5"))
    c.capsule(345, 792, 500, 838, 9, hexc("#3f6fb5"))
    c.capsule(430, 748, 560, 766, 12, hexc("#3f6fb5"))

    # ---- cat head ----------------------------------------------------
    hx, hy, hr = 745, 430, 185
    # ears
    c.polygon([(hx - 150, hy - 105), (hx - 175, hy - 265), (hx - 45, hy - 165)],
              orange, outline=8)
    c.polygon([(hx + 150, hy - 105), (hx + 180, hy - 260), (hx + 48, hy - 165)],
              orange, outline=8)
    c.polygon([(hx - 138, hy - 130), (hx - 152, hy - 225), (hx - 72, hy - 158)],
              pink)
    c.polygon([(hx + 138, hy - 130), (hx + 155, hy - 222), (hx + 74, hy - 158)],
              pink)
    c.circle(hx, hy, hr, orange, outline=8)
    # forehead stripes
    for off in (-58, 0, 58):
        c.capsule(hx + off, hy - 168, hx + off, hy - 118, 17, orange_dark)
    # cheek stripes
    c.capsule(hx - 172, hy + 18, hx - 122, hy + 30, 15, orange_dark)
    c.capsule(hx + 172, hy + 18, hx + 122, hy + 30, 15, orange_dark)
    # muzzle
    c.ellipse(hx, hy + 78, 98, 66, cream)
    # closed blissful eyes (happy arcs)
    c.arc(hx - 78, hy - 18, 40, 13, math.radians(15), math.radians(165),
          OUTLINE)
    c.arc(hx + 78, hy - 18, 40, 13, math.radians(15), math.radians(165),
          OUTLINE)
    # nose + sleepy smile + tongue tip
    c.polygon([(hx - 21, hy + 44), (hx + 21, hy + 44), (hx, hy + 68)], pink,
              outline=5)
    c.arc(hx - 30, hy + 62, 32, 9, math.radians(20), math.radians(150), OUTLINE)
    c.arc(hx + 30, hy + 62, 32, 9, math.radians(30), math.radians(160), OUTLINE)
    c.ellipse(hx + 44, hy + 108, 20, 26, pink, rot=0.3, outline=5)
    # whiskers
    for sgn in (-1, 1):
        for dy, tilt in [(52, -14), (76, 2), (100, 18)]:
            c.capsule(hx + sgn * 92, hy + dy, hx + sgn * 205, hy + dy + tilt,
                      6, hexc("#fff6e3"), alpha=0.95)
    # earplugs (teal, sticking out of both ears)
    for ex, ey, sgn in [(hx - 148, hy - 150, -1), (hx + 150, hy - 148, 1)]:
        c.capsule(ex, ey, ex + sgn * 34, ey - 26, 30, hexc("#2ec4b6"),
                  outline=6)
        c.circle(ex + sgn * 40, ey - 30, 21, hexc("#2ec4b6"), outline=6)
    # sleep mask pushed up on forehead, strap + crescent emblem
    c.capsule(hx - 112, hy - 128, hx - 168, hy - 108, 17, hexc("#5e3a7d"),
              outline=5)
    c.capsule(hx + 112, hy - 128, hx + 168, hy - 108, 17, hexc("#5e3a7d"),
              outline=5)
    c.rrect(hx, hy - 128, 118, 40, 38, hexc("#7c4d9e"), outline=7)
    c.ellipse(hx - 58, hy - 128, 46, 30, hexc("#9a6fc0"))
    c.ellipse(hx + 58, hy - 128, 46, 30, hexc("#9a6fc0"))
    c.circle(hx, hy - 128, 15, hexc("#ffd166"))
    c.circle(hx + 8, hy - 134, 13, hexc("#7c4d9e"))
    # sleep bubbles rising
    for bx, by, br in [(905, 300, 17), (945, 238, 25), (968, 158, 35)]:
        c.circle(bx, by, br, hexc("#cfe8ff"), alpha=0.55)
        c.circle(bx - br // 3, by - br // 3, max(4, br // 4),
                 hexc("#ffffff"), alpha=0.8)

    # ---- the hopeless alarm clock -----------------------------------
    kx, ky, kr = 218, 520, 128
    c.ellipse(kx, ky + 185, 150, 34, hexc("#12303f"), alpha=0.45)
    # legs: one braced, one slipping
    c.capsule(kx - 62, ky + 105, kx - 105, ky + 178, 30, hexc("#8c2b1f"),
              outline=6)
    c.ellipse(kx - 118, ky + 188, 40, 19, hexc("#5e1d14"), outline=6)
    c.capsule(kx + 62, ky + 105, kx + 128, ky + 160, 30, hexc("#8c2b1f"),
              outline=6)
    c.ellipse(kx + 146, ky + 168, 40, 19, hexc("#5e1d14"), rot=-0.3, outline=6)

    coral = hexc("#e84f3d")
    gold = hexc("#f2b33d")

    # arm 4: hauling the blanket corner, leaning back with effort
    c.capsule(kx + 112, ky + 52, 312, 752, 30, coral, outline=6)
    c.circle(314, 758, 25, coral, outline=6)
    c.capsule(296, 744, 330, 772, 10, OUTLINE)

    # body
    c.circle(kx, ky, kr, coral, outline=8)
    c.circle(kx, ky, kr - 24, hexc("#fff6e3"), outline=5)
    # tick dots (no numerals)
    for i in range(12):
        a = i * math.pi / 6
        rr = kr - 44
        c.circle(kx + rr * math.cos(a), ky + rr * math.sin(a),
                 7 if i % 3 else 10, hexc("#8c2b1f"))
    # hands spinning wildly
    c.capsule(kx, ky, kx + 30, ky - 62, 13, OUTLINE)
    c.capsule(kx, ky, kx - 66, ky + 34, 10, OUTLINE)
    c.circle(kx, ky, 13, coral, outline=4)

    # twin bells + hammer, ringing arcs
    for sgn in (-1, 1):
        bx, by = kx + sgn * 92, ky - 128
        c.capsule(kx + sgn * 52, ky - 100, bx, by + 18, 18, hexc("#8c2b1f"),
                  outline=5)
        c.ellipse(bx, by, 58, 42, gold, rot=sgn * 0.55, outline=7)
        c.ellipse(bx - sgn * 14, by - 12, 22, 13, hexc("#ffd166"),
                  rot=sgn * 0.55)
    c.capsule(kx, ky - 118, kx + 26, ky - 168, 14, hexc("#8c2b1f"), outline=5)
    c.circle(kx + 30, ky - 172, 19, coral, outline=6)
    for rr in (158, 188):
        c.arc(kx, ky - 70, rr, 10, math.radians(215), math.radians(325),
              hexc("#ffd166"), alpha=0.9)

    # squeezed-shut eyes + screaming mouth on the face
    c.capsule(kx - 62, ky - 42, kx - 30, ky - 26, 12, OUTLINE)
    c.capsule(kx - 62, ky - 10, kx - 30, ky - 26, 12, OUTLINE)
    c.capsule(kx + 62, ky - 42, kx + 30, ky - 26, 12, OUTLINE)
    c.capsule(kx + 62, ky - 10, kx + 30, ky - 26, 12, OUTLINE)
    c.ellipse(kx, ky + 52, 34, 42, hexc("#6e1420"), outline=6)
    c.ellipse(kx, ky + 76, 21, 16, pink)
    # flushed cheeks
    c.ellipse(kx - 72, ky + 34, 22, 14, hexc("#f28b82"), alpha=0.85)
    c.ellipse(kx + 72, ky + 34, 22, 14, hexc("#f28b82"), alpha=0.85)

    # arm 1: trumpet aimed at the cat's earplug, bell stopping short
    c.capsule(kx + 105, ky - 55, 398, 398, 30, coral, outline=6)
    c.circle(402, 395, 23, coral, outline=6)
    c.capsule(402, 395, 492, 330, 24, gold, outline=6)
    c.polygon([(484, 300), (472, 358), (552, 384), (560, 244)], gold,
              outline=7)
    c.ellipse(556, 314, 19, 70, hexc("#8a5a14"), rot=-0.04, outline=6)
    c.ellipse(556, 314, 11, 52, hexc("#5e3d0c"), rot=-0.04)
    c.circle(430, 364, 14, gold, outline=5)
    c.circle(460, 344, 14, gold, outline=5)
    # sound arcs bouncing off the earplug
    for rr in (30, 54):
        c.arc(618, 278, rr, 11, math.radians(155), math.radians(230),
              hexc("#ffd166"))

    # arm 2: frying pan held high + spoon striking its rim
    c.capsule(kx - 105, ky - 70, 82, 358, 30, coral, outline=6)
    c.circle(78, 352, 23, coral, outline=6)
    c.capsule(78, 352, 128, 272, 24, hexc("#26313c"), outline=5)
    c.ellipse(162, 205, 84, 62, hexc("#26313c"), rot=0.55, outline=7)
    c.ellipse(162, 205, 66, 45, hexc("#8fa3b5"), rot=0.55)
    # fried egg in the pan: breakfast bribery, also failing
    c.ellipse(158, 208, 40, 28, hexc("#fffaf0"), rot=0.55, outline=4)
    c.ellipse(182, 196, 26, 18, hexc("#fffaf0"), rot=0.55)
    c.circle(160, 206, 16, hexc("#f5a623"), outline=4)
    c.circle(154, 200, 5, hexc("#ffd166"))
    c.capsule(kx - 118, ky + 6, 36, 442, 30, coral, outline=6)
    c.circle(34, 446, 22, coral, outline=6)
    c.capsule(34, 442, 58, 322, 15, hexc("#b07a45"), outline=5)
    c.ellipse(62, 302, 17, 26, hexc("#e8e8e8"), rot=0.25, outline=5)
    # impact starburst where the spoon hits the pan
    for a in (185, 230, 275, 320):
        ar = math.radians(a)
        c.capsule(84 + 24 * math.cos(ar), 258 + 24 * math.sin(ar),
                  84 + 50 * math.cos(ar), 258 + 50 * math.sin(ar),
                  11, hexc("#ffd166"))

    # arm 3: megaphone at its own mouth
    c.capsule(kx + 112, ky + 30, 392, 585, 30, coral, outline=6)
    c.circle(396, 588, 23, coral, outline=6)
    c.polygon([(368, 560), (368, 618), (478, 660), (478, 518)],
              hexc("#2ec4b6"), outline=7)
    c.ellipse(478, 589, 18, 71, hexc("#1d9488"), outline=6)
    c.rrect(368, 589, 14, 34, 12, hexc("#ffd166"), outline=5)
    for rr in (40, 74):
        c.arc(540, 589, rr, 11, math.radians(-42), math.radians(42),
              hexc("#ffd166"))

    # sweat drops flying off the clock
    for sx, sy, rot in [(64, 545, 0.9), (352, 292, -0.6), (372, 468, -0.9)]:
        c.ellipse(sx, sy, 14, 23, hexc("#7fd4f7"), rot=rot, outline=4)

    # tipped-over coffee cup: another failed attempt on the floor
    c.ellipse(128, 902, 58, 15, hexc("#12303f"), alpha=0.4)
    c.polygon([(96, 862), (150, 852), (158, 898), (104, 906)],
              hexc("#fff6e3"), outline=6)
    c.ellipse(152, 875, 13, 24, hexc("#6f4a2f"), rot=0.15, outline=5)
    c.arc(88, 884, 20, 10, math.radians(90), math.radians(270),
          hexc("#fff6e3"))
    c.ellipse(196, 908, 42, 11, hexc("#6f4a2f"), alpha=0.85)

    return c


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    draw().save_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
