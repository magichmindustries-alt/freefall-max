"""Buttons that are a picture and nothing else. A small model that looks at the
whole screen takes the one beside it; shown the few there are, enlarged and
with numbers on them, it takes the right one."""

import re
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

ON_A_SHEET = 8
SYSTEM = "You look at buttons for the user. Answer only with a number."
_AROUND, _TILE, _PER_ROW = 18, 128, 4  # pixels to each side of its middle; of the sheet


# What such a picture shows, where the word alone does not say it.
_SHOWS = (
    (r"copy|duplicate", "two sheets or squares, one partly over the other, no clipboard"), (r"paste|clipboard", "a clipboard"), (r"cut", "scissors"),
    (r"undo", "an arrow that curves back to the left"), (r"redo", "an arrow that curves to the right"),
    (r"refresh|reload|try again|regenerate|retry", "a round arrow, a circle"), (r"save", "a floppy disk"), (r"bookmark", "a ribbon"),
    (r"delete|remove|trash.*|bin|dustbin|rubbish.*|garbage.*", "a trash can"), (r"edit|rename|pencil|pen", "a pencil"),
    (r"search|find|magnif.*", "a magnifying glass"), (r"settings|options|preferences|gear|cog.*", "a gear"), (r"share", "an arrow leaving a box, or dots joined by lines"),
    (r"more|more options|menu|three dots", "three dots, or three lines"), (r"attach.*|paper ?clip", "a paper clip"), (r"link", "links of a chain"),
    (r"download", "an arrow down to a line"), (r"upload", "an arrow up"), (r"mic.*|voice|dictat.*", "a microphone"), (r"like|thumbs? up|good.*", "a thumb up"),
    (r"dislike|thumbs? down|bad.*", "a thumb down"), (r"heart|love|favou?rite", "a heart"), (r"print", "a printer"), (r"close|dismiss|x", "a cross"),
    (r"add|new|plus|create", "a plus sign"), (r"send", "a paper plane or an arrow"), (r"mute|sound|volume|speaker", "a loudspeaker"), (r"home", "a house"),
    (r"full ?screen|expand|maximi[sz]e", "arrows or corners that point outwards"), (r"profile|account|user", "a person"), (r"notifications?|bell", "a bell"),
    (r"camera|photo", "a camera"), (r"star", "a star"), (r"lock", "a padlock"), (r"calendar|date", "a calendar page"), (r"brush|paint.*", "a paint brush"),
)


def shows(what: str) -> str:
    return next((s for names, s in _SHOWS if re.fullmatch(names, what.strip().lower())), "")


def question(what: str, n: int) -> str:
    looks = f" (it shows {it})" if (it := shows(what)) else ""
    return f"These are {n} buttons, each with a red number. Which one is the {what} button{looks}? Answer with its number, or 0 when none is."


def groups(them: list) -> list[list]:
    """Sheets of about the same size: alone on one, any button looks right."""
    k = -(-len(them) // ON_A_SHEET)
    return [them[i::k] for i in range(k)]


def sheet(picture: Image.Image, them: list) -> dict:
    """The sheet with these buttons (their middles), as the fields of a frame."""
    around = max(12, round(_AROUND * picture.width / 1280))
    rows = -(-len(them) // _PER_ROW)
    out = Image.new("RGB", (_TILE * min(len(them), _PER_ROW), _TILE * rows), "white")
    draw, font = ImageDraw.Draw(out), ImageFont.load_default(26)
    for i, (x, y) in enumerate(them):
        left, top = i % _PER_ROW * _TILE, i // _PER_ROW * _TILE
        one = picture.crop((x - around, y - around, x + around, y + around)).resize((92, 92), Image.LANCZOS)
        out.paste(one, (left + 34, top + 32))
        draw.rectangle((left, top, left + _TILE - 1, top + _TILE - 1), outline="#bbbbbb")
        draw.rectangle((left, top, left + 34, top + 30), fill="#dd0000")
        draw.text((left + 17, top + 15), str(i + 1), font=font, fill="white", anchor="mm")
    data = BytesIO()
    out.save(data, "JPEG", quality=92)
    return {"jpeg": data.getvalue(), "width": out.width, "height": out.height}


def which_line(where: str) -> str:
    return f"These are lines of a list, each with a red number before it. Which line is the one for: {where}? Answer with its number, or 0 when none is."


def lines(picture: Image.Image, them: list) -> dict:
    """The strips of the screen the buttons stand in, under each other."""
    ys = sorted({r[3] for r in them})
    gap = min((b - a for a, b in zip(ys, ys[1:]) if b - a > 12), default=60)
    half, wide = round(min(max(gap / 2, 12), 70)), 1000
    scale = min(1.0, wide / picture.width)
    high = max(34, round(2 * half * scale) + 4)
    out = Image.new("RGB", (wide + 50, high * len(them)), "white")
    draw, font = ImageDraw.Draw(out), ImageFont.load_default(24)
    for i, r in enumerate(them):
        strip = picture.crop((0, r[3] - half, picture.width, r[3] + half))
        out.paste(strip.resize((round(picture.width * scale), round(2 * half * scale)), Image.LANCZOS), (50, i * high + 2))
        draw.rectangle((0, i * high + 1, 46, i * high + 32), fill="#dd0000")
        draw.text((23, i * high + 17), str(i + 1), font=font, fill="white", anchor="mm")
        draw.line((0, i * high, wide + 50, i * high), fill="#bbbbbb")
    data = BytesIO()
    out.save(data, "JPEG", quality=90)
    return {"jpeg": data.getvalue(), "width": out.width, "height": out.height}
