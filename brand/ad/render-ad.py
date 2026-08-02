"""Mauqa.ai — 30 second ad, rendered frame by frame at 1080x1920.

No voice track: the narration lines appear as subtitles at the bottom, so the
whole idea reads with the sound off. Timings are in seconds and every scene
boundary lives in SCENES below — change a number there and everything shifts.
"""

import os
import cairosvg
from PIL import Image, ImageDraw, ImageFont

import anim  # reuse the logo animation timeline

W, H = 1080, 1920
FPS = 25
TOTAL = 30.0

TEAL = (13, 148, 136)
TEAL_DEEP = (15, 95, 90)
TEAL_DARK = (10, 63, 59)
AMBER = (245, 158, 11)
AMBER_LT = (251, 191, 36)
CARD = (241, 248, 247)
LINE = (221, 236, 234)
MUTED = (92, 135, 131)
WHITE = (255, 255, 255)

URDU = "/root/.fonts/NotoNaskhArabic%5Bwght%5D.ttf"
POP = "/usr/share/fonts/truetype/google-fonts/Poppins-%s.ttf"


def ur(size):
    return ImageFont.truetype(URDU, size)


def pop(size, weight="Bold"):
    return ImageFont.truetype(POP % weight, size)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def seg(t, a, b):
    return 0.0 if b <= a else max(0.0, min(1.0, (t - a) / (b - a)))


def urdu_text(d, xy, text, font, fill, anchor="ra", alpha=255):
    d.text(xy, text, font=font, fill=fill + (alpha,), anchor=anchor,
           direction="rtl", language="ur")


def centred_urdu(d, cx, y, text, font, fill, alpha=255):
    d.text((cx, y), text, font=font, fill=fill + (alpha,), anchor="ma",
           direction="rtl", language="ur")


# --------------------------------------------------------------- scenes

SCENES = [
    ("problem", 0.0, 3.6),
    ("nothing", 3.6, 7.2),
    ("logo", 7.2, 11.2),
    ("chat", 11.2, 19.2),
    ("job", 19.2, 24.2),
    ("close", 24.2, 30.0),
]

SUBTITLES = [
    (0.2, 3.5, "پاکستان میں لاکھوں لوگ کام کے قابل ہیں —"),
    (3.7, 7.1, "مگر کام تک پہنچنے کا کوئی راستہ نہیں۔"),
    (7.4, 11.1, "موقع اے آئی — آپ کا روزگار ساتھی۔"),
    (11.4, 15.2, "بس اردو میں بولیے۔"),
    (15.4, 19.1, "باقی کام اے آئی خود کر لے گا۔"),
    (19.4, 24.1, "قریب کا کام، صاف اجرت، سیدھی درخواست۔"),
    (24.4, 29.8, "موقع دو، زندگی بدلو۔"),
]

_logo_cache = {}


def logo_frame(t_logo, size, white=False):
    """One frame of the logo animation, transparent background."""
    key = (round(t_logo, 3), size, white)
    if key in _logo_cache:
        return _logo_cache[key]
    svg = anim.frame_svg(t_logo, wordmark=False)
    if white:
        svg = svg.replace('"#0D9488"', '"#FFFFFF"')
    png = f"/tmp/lf_{abs(hash(key))}.png"
    cairosvg.svg2png(bytestring=svg.encode(), write_to=png, output_width=size)
    im = Image.open(png).convert("RGBA")
    _logo_cache[key] = im
    return im


def draw_problem(img, d, t):
    a = int(255 * ease(seg(t, 0.2, 1.2)))
    b = int(255 * ease(seg(t, 1.4, 2.4)))
    centred_urdu(d, W // 2, 720, "کام کی تلاش میں", ur(96), TEAL_DEEP, a)
    centred_urdu(d, W // 2, 880, "دن گزر جاتے ہیں", ur(96), TEAL_DEEP, b)
    # a slow amber underline, like a clock running
    prog = ease(seg(t, 1.8, 3.4))
    if prog > 0:
        d.rounded_rectangle([W // 2 - int(220 * prog), 1050, W // 2 + int(220 * prog), 1060],
                            radius=5, fill=AMBER + (200,))


def draw_nothing(img, d, t):
    items = ["اخبار", "ایجنٹ", "سفارش"]
    for i, word in enumerate(items):
        s = seg(t, 0.2 + i * 0.55, 0.9 + i * 0.55)
        if s <= 0:
            continue
        a = int(255 * ease(s))
        y = 640 + i * 170
        centred_urdu(d, W // 2, y, word, ur(84), MUTED, a)
        # struck through once it lands
        if s >= 1:
            k = ease(seg(t, 1.1 + i * 0.55, 1.7 + i * 0.55))
            if k > 0:
                d.rounded_rectangle([W // 2 - int(170 * k), y + 62, W // 2 + int(170 * k), y + 70],
                                    radius=4, fill=AMBER + (220,))
    a = int(255 * ease(seg(t, 2.4, 3.2)))
    centred_urdu(d, W // 2, 1220, "پھر بھی جواب نہیں", ur(92), TEAL_DEEP, a)


def draw_logo(img, d, t):
    mark = logo_frame(min(t, 3.0), 620)
    img.alpha_composite(mark, (W // 2 - mark.width // 2, 560))
    a = int(255 * ease(seg(t, 2.6, 3.4)))
    if a:
        d.text((W // 2, 1240), "Mauqa", font=pop(96), fill=TEAL + (a,), anchor="ma")
        wm = d.textlength("Mauqa", font=pop(96))
        d.text((W // 2 + wm / 2, 1240), ".ai", font=pop(96, "Regular"), fill=AMBER + (a,), anchor="la")
        centred_urdu(d, W // 2, 1400, "آپ کا روزگار ساتھی", ur(64), MUTED, a)


def phone_box():
    pw, ph = 640, 1120
    px, py = (W - pw) // 2, 300
    return px, py, pw, ph


def draw_phone_shell(img, d, rise=0.0):
    px, py, pw, ph = phone_box()
    py += int(60 * (1 - rise))
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=64, fill=TEAL_DEEP + (255,))
    d.rounded_rectangle([px + 16, py + 16, px + pw - 16, py + ph - 16], radius=52, fill=WHITE + (255,))
    d.rounded_rectangle([px + 16, py + 16, px + pw - 16, py + 150], radius=44, fill=TEAL + (255,))
    d.text((px + 52, py + 66), "Mauqa", font=pop(40), fill=WHITE + (255,), anchor="la")
    wm = d.textlength("Mauqa", font=pop(40))
    d.text((px + 52 + wm, py + 66), ".ai", font=pop(40, "Regular"), fill=AMBER_LT + (255,), anchor="la")
    return px, py, pw, ph


def bubble(d, px, pw, y, text, side, alpha, font_size=40):
    f = ur(font_size)
    tw = d.textlength(text, font=f, direction="rtl", language="ur")
    bw = int(tw) + 64
    bh = 96
    if side == "ai":
        x0 = px + 44
    else:
        x0 = px + pw - 44 - bw
    fill = CARD if side == "ai" else TEAL
    txt = TEAL_DEEP if side == "ai" else WHITE
    d.rounded_rectangle([x0, y, x0 + bw, y + bh], radius=28, fill=fill + (alpha,))
    d.text((x0 + bw - 32, y + 24), text, font=f, fill=txt + (alpha,), anchor="ra",
           direction="rtl", language="ur")
    return y + bh + 28


def draw_chat(img, d, t):
    px, py, pw, ph = draw_phone_shell(img, d, ease(seg(t, 0.0, 0.7)))
    y = py + 210
    steps = [
        (0.8, "ai", "آپ کیا کام کرتے ہیں؟"),
        (2.4, "user", "میں الیکٹریشن ہوں"),
        (4.0, "ai", "لاہور میں 3 کام ملے"),
    ]
    for start, side, text in steps:
        a = int(255 * ease(seg(t, start, start + 0.5)))
        if a <= 0:
            break
        y = bubble(d, px, pw, y, text, side, a)

    # the mic pulses while the user is "speaking"
    if 1.6 < t < 3.4:
        pulse = 1 + 0.12 * abs(((t * 2) % 1) - 0.5) * 2
        r = int(58 * pulse)
        cx, cy = px + pw // 2, py + ph - 150
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=AMBER + (255,))
        centred_urdu(d, cx, cy + 80, "بولیے", ur(36), TEAL_DEEP, 255)

    # first job card slides in
    s = ease(seg(t, 5.6, 6.4))
    if s > 0:
        cy = py + 700 + int(40 * (1 - s))
        a = int(255 * s)
        card_x0, card_x1 = px + 44, px + pw - 44
        d.rounded_rectangle([card_x0, cy, card_x1, cy + 190], radius=24,
                            fill=WHITE + (a,), outline=LINE + (a,), width=3)
        d.text((card_x1 - 28, cy + 26), "الیکٹریشن · ڈی ایچ اے", font=ur(40),
               fill=TEAL_DEEP + (a,), anchor="ra", direction="rtl", language="ur")
        d.text((card_x1 - 28, cy + 96), "1,200 روپے / دن · 2.4 کلومیٹر", font=ur(34),
               fill=AMBER + (a,), anchor="ra", direction="rtl", language="ur")


def draw_job(img, d, t):
    grow = ease(seg(t, 0.0, 0.6))
    cw = int(820 * (0.9 + 0.1 * grow))
    ch = 520
    x0, y0 = (W - cw) // 2, 620
    d.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=40, fill=WHITE + (255,),
                        outline=LINE + (255,), width=4)
    d.text((x0 + cw - 48, y0 + 48), "الیکٹریشن · ڈی ایچ اے فیز ۵", font=ur(54),
           fill=TEAL_DEEP + (255,), anchor="ra", direction="rtl", language="ur")
    d.text((x0 + cw - 48, y0 + 150), "1,200 روپے / دن", font=ur(64),
           fill=AMBER + (255,), anchor="ra", direction="rtl", language="ur")
    d.text((x0 + cw - 48, y0 + 260), "2.4 کلومیٹر · ریٹنگ 4.5", font=ur(40),
           fill=MUTED + (255,), anchor="ra", direction="rtl", language="ur")

    applied = t > 3.2
    btn = [x0 + 48, y0 + 350, x0 + cw - 48, y0 + 460]
    d.rounded_rectangle(btn, radius=28, fill=(MUTED if applied else TEAL) + (255,))
    label = "درخواست بھیج دی ✓" if applied else "اپلائی کریں"
    d.text(((btn[0] + btn[2]) // 2, btn[1] + 26), label, font=ur(46),
           fill=WHITE + (255,), anchor="ma", direction="rtl", language="ur")


def draw_close(img, d, t):
    a = int(255 * ease(seg(t, 0.0, 0.6)))
    mark = logo_frame(3.0, 460, white=True)
    img.alpha_composite(mark, (W // 2 - mark.width // 2, 560))
    d.text((W // 2, 1120), "Mauqa", font=pop(88), fill=WHITE + (a,), anchor="ma")
    wm = d.textlength("Mauqa", font=pop(88))
    d.text((W // 2 + wm / 2, 1120), ".ai", font=pop(88, "Regular"), fill=AMBER_LT + (a,), anchor="la")

    b = int(255 * ease(seg(t, 0.9, 1.7)))
    centred_urdu(d, W // 2, 1290, "موقع دو، زندگی بدلو", ur(76), WHITE, b)
    c = int(255 * ease(seg(t, 1.8, 2.5)))
    d.text((W // 2, 1450), "mauqa-ai.com", font=pop(44, "Medium"),
           fill=(191, 224, 220) + (c,), anchor="ma")


DRAW = {"problem": draw_problem, "nothing": draw_nothing, "logo": draw_logo,
        "chat": draw_chat, "job": draw_job, "close": draw_close}


def subtitle(d, t):
    for start, end, text in SUBTITLES:
        if start <= t <= end:
            a = int(255 * min(1.0, min(t - start, end - t) / 0.25))
            f = ur(46)
            tw = d.textlength(text, font=f, direction="rtl", language="ur")
            bw, bh = int(tw) + 90, 108
            x0, y0 = (W - bw) // 2, 1660
            d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=26,
                                fill=(15, 95, 90, int(a * 0.86)))
            d.text((W // 2, y0 + 26), text, font=f, fill=WHITE + (a,), anchor="ma",
                   direction="rtl", language="ur")
            return


def render_frame(i):
    t = i / FPS
    scene = next(s for s in SCENES if s[1] <= t < s[2] or (t >= SCENES[-1][2] and s is SCENES[-1]))
    name, start, _ = scene
    bg = TEAL_DARK if name == "close" else WHITE
    img = Image.new("RGBA", (W, H), bg + (255,))
    d = ImageDraw.Draw(img)
    DRAW[name](img, d, t - start)
    subtitle(d, t)
    return img.convert("RGB")


def to_srt(path):
    def stamp(x):
        h, rem = divmod(x, 3600)
        m, s = divmod(rem, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    with open(path, "w", encoding="utf-8") as fh:
        for n, (a, b, text) in enumerate(SUBTITLES, 1):
            fh.write(f"{n}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n")


if __name__ == "__main__":
    os.makedirs("ad_frames", exist_ok=True)
    total = int(TOTAL * FPS)
    for i in range(total):
        render_frame(i).save(f"ad_frames/f{i:04d}.png")
        if i % 150 == 0:
            print("frame", i, "of", total)
    to_srt("ad_frames/mauqa-ad.srt")
    print("done", total, "frames")
