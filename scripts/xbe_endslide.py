"""xBetterEverydayx - the product end slide (Simon 5/12-2026: "et slutbillede ... hvor vores produkter bliver
markedsført", e.g. "Do you struggle with discipline? We built the habit tracker to help you with that.").

One fixed template per product, drawn by code in the brand rules (renderer fonts, colours, wordmark), so the writer
only picks the product that fits the day's topic. The product picture is the mockup from the product's own pin in
assets/pins/ (hash-checked like the pins). Loaded next to prompts/renderer_inline.py, whose fonts and marks it uses.

    render_end_slide(key, pin_path, out_path, promo=True) -> {"ok", "errors", "path"}
"""
from PIL import Image, ImageDraw

# Topic -> product. Headline: *word* = brand red. The pin's mockup is cut out of the pin image (1000x1500).
END_SLIDES = {
    "discipline": {"pin": "pin_rs_1.jpg", "headline": "Struggling with *discipline*?",
                   "line": "The 30-Day Discipline Reset gives you one hard thing a day.",
                   "topics": "discipline, procrastination, excuses, starting, motivation"},
    "habits": {"pin": "pin_ht_1.jpg", "headline": "Habits that never *stick*?",
               "line": "The 2027 Habit Tracker keeps every day honest - all year.",
               "topics": "habits, consistency, routines, streaks, small daily wins"},
    "zero": {"pin": "pin_nzd_1.jpg", "headline": "Too many *zero days*?",
             "line": "No Zero Days: one thing, every day, for 365 days.",
             "topics": "showing up, no zero days, momentum, bad days, keeping promises"},
    "goals": {"pin": "pin_wp_1.jpg", "headline": "Big goals. No *plan*?",
              "line": "The 2027 Weekly Planner: three priorities a week, no fluff.",
              "topics": "goals, time, planning, ambition, priorities, the new year"},
    "bundle": {"pin": "pin_bd_1.jpg", "headline": "Ready for a *real* 2027?",
               "line": "The 2027 Discipline Bundle: five printables, one system.",
               "topics": "new year, fresh start, standards, becoming a new person, the whole system"},
}
MOCKUP_BOX = (20, 470, 1000, 1330)   # where the mockup sits on a 1000x1500 pin
PROMO_CTA = "COMMENT PROOF · 50% OFF UNTIL DEC 31"
PLAIN_CTA = "LINK IN BIO"


def _words(text):
    return [(w.strip("*"), w.startswith("*")) for w in text.replace("*", " *").split()]


def _tokens_red(text):
    """(word, red) pairs; punctuation right after a red word sticks to it in white ("DISCIPLINE?")."""
    out, red = [], False
    for part in text.split("*"):
        for i, w in enumerate(part.split()):
            if i == 0 and out and not part[:1].isspace() and all(not ch.isalnum() for ch in w):
                out[-1] = (out[-1][0], out[-1][1], w)
                continue
            out.append((w, red, ""))
        red = not red
    return out


def _centered_lines(draw, tokens, font, max_w):
    lines, cur = [], []
    for tok in tokens:
        test = cur + [tok]
        if cur and draw.textlength(" ".join(x + p for x, _, p in test), font=font) > max_w:
            lines.append(cur)
            cur = [tok]
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def render_end_slide(key, pin_path, out_path, promo=True, theme_name="dark"):
    out = {"ok": False, "errors": [], "path": out_path}
    spec = END_SLIDES.get(key)
    if not spec:
        out["errors"] = [f"unknown end slide {key!r}"]
        return out
    theme = THEMES[theme_name]  # noqa: F821 (renderer)
    img = _background(theme).convert("RGB")  # noqa: F821
    d = ImageDraw.Draw(img)
    # headline
    tokens = _tokens_red(spec["headline"].upper())
    size = 92
    while size > 56:
        f = _font("sans_black", size)  # noqa: F821
        lines = _centered_lines(d, tokens, f, W - 2 * 110)  # noqa: F821
        if len(lines) <= 2:
            break
        size -= 4
    y = 150
    d.rectangle([W // 2 - 34, y - 46, W // 2 + 34, y - 40], fill=RED)  # noqa: F821
    for ln in lines:
        text = " ".join(w + p for w, _, p in ln)
        x = (W - d.textlength(text, font=f)) / 2  # noqa: F821
        for w, red, p in ln:
            d.text((x, y), w, font=f, fill=RED if red else theme["text"])  # noqa: F821
            x += d.textlength(w, font=f)
            if p:
                d.text((x, y), p, font=f, fill=theme["text"])
                x += d.textlength(p, font=f)
            x += d.textlength(" ", font=f)
        y += int(size * 1.1)
    # product mockup
    pin = Image.open(pin_path).convert("RGB")
    mock = pin.crop(MOCKUP_BOX)
    mw = 760
    mock = mock.resize((mw, round(mock.height * mw / mock.width)), Image.LANCZOS)
    top = y + 30
    room = 1090 - top
    if mock.height > room:
        mock = mock.resize((round(mock.width * room / mock.height), room), Image.LANCZOS)
    # feathered edges: the pin's own background melts into the slide (no visible box)
    fade = 70
    mask = Image.new("L", mock.size, 255)
    md = ImageDraw.Draw(mask)
    for i in range(fade):
        v = int(255 * (i / fade) ** 1.6)
        md.rectangle([i, i, mock.width - 1 - i, mock.height - 1 - i], outline=v)
    img.paste(mock, ((W - mock.width) // 2, top), mask)  # noqa: F821
    # one line under the product
    fs = _font("serif", 40)  # noqa: F821
    line = spec["line"]
    lw = d.textlength(line, font=fs)
    if lw > W - 160:  # noqa: F821
        fs = _font("serif", 34)  # noqa: F821
        lw = d.textlength(line, font=fs)
    d.text(((W - lw) / 2, 1112), line, font=fs, fill=theme["soft"])  # noqa: F821
    # call to action band
    d.rectangle([0, H - 150, W, H - 70], fill=RED)  # noqa: F821
    fc = _font("sans", 34)  # noqa: F821
    cta = PROMO_CTA if promo else PLAIN_CTA
    cw = d.textlength(cta, font=fc)
    d.text(((W - cw) / 2, H - 132), cta, font=fc, fill=(255, 255, 255))  # noqa: F821
    wm = Image.open(f"{BRAND}/wordmark.png").convert("L")  # noqa: F821
    ww = 200
    wm = wm.resize((ww, round(wm.height * ww / wm.width)), Image.LANCZOS)
    mask = wm.point(lambda v: int(v * 0.6))
    img.paste(Image.new("RGB", wm.size, (255, 255, 255)), ((W - ww) // 2, H - 52), mask)  # noqa: F821
    img.save(out_path, "JPEG", quality=92)
    out["ok"] = True
    return out
