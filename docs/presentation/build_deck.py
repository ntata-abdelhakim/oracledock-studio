from pathlib import Path

import pymupdf
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt
from lxml import etree

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
ASSETS = Path(__file__).resolve().parent / "assets"
OUT = DOCS / "OracleDock-Studio-Presentation.pptx"

BG = RGBColor(0x0B, 0x14, 0x24)
BG2 = RGBColor(0x0F, 0x1A, 0x2B)
CARD = RGBColor(0x11, 0x1A, 0x24)
CARD2 = RGBColor(0x15, 0x21, 0x30)
BORDER = RGBColor(0x22, 0x32, 0x43)
TEXT = RGBColor(0xE9, 0xF0, 0xF7)
SOFT = RGBColor(0xC7, 0xD4, 0xE2)
MUTED = RGBColor(0x82, 0x96, 0xAB)
ACCENT = RGBColor(0xFF, 0x6B, 0x45)
ACCENT2 = RGBColor(0xE2, 0x4A, 0x24)
TEAL = RGBColor(0x3D, 0xDC, 0x97)
AMBER = RGBColor(0xF5, 0xC2, 0x6B)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Segoe UI"
FONT_B = "Segoe UI Semibold"
W = 13.333
H = 7.5


def rgb_hex(color):
    return str(color)


def set_alpha(shape, alpha):
    solid = shape.fill._xPr.find(qn("a:solidFill"))
    if solid is None:
        return
    srgb = solid.find(qn("a:srgbClr"))
    if srgb is None:
        return
    alpha_el = etree.SubElement(srgb, qn("a:alpha"))
    alpha_el.set("val", str(int(alpha * 100000)))


def box(slide, x, y, w, h, fill=CARD, line=BORDER, radius=0.06, line_w=1.0):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.adjustments[0] = radius
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(line_w)
    shape.shadow.inherit = False
    shape.text_frame.text = ""
    return shape


def rect(slide, x, y, w, h, fill=ACCENT):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def circle(slide, x, y, d, fill=ACCENT, line=None):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line:
        shape.line.color.rgb = line
        shape.line.width = Pt(1)
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def put_text(
    slide,
    x,
    y,
    w,
    h,
    text,
    size=16,
    color=TEXT,
    bold=False,
    font=FONT,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    line=1.0,
    space_after=0,
    letter=None,
    margin=0,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    p = tf.paragraphs[0]
    p.alignment = align
    p.line_spacing = line
    p.space_after = Pt(space_after)
    run = p.add_run()
    run.text = text
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    if letter is not None:
        run.font._rPr.set("spc", str(int(letter)))
    return tb


def rich_paragraphs(
    slide,
    x,
    y,
    w,
    h,
    lines,
    anchor=MSO_ANCHOR.TOP,
    margin=0,
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(margin)
    tf.margin_right = Inches(margin)
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for index, spec in enumerate(lines):
        p = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        p.alignment = spec.get("align", PP_ALIGN.LEFT)
        p.line_spacing = spec.get("line", 1.0)
        p.space_before = Pt(spec.get("space_before", 0))
        p.space_after = Pt(spec.get("space_after", 0))
        for part in spec["parts"]:
            run = p.add_run()
            run.text = part[0]
            style = part[1] if len(part) > 1 else {}
            run.font.name = style.get("font", FONT)
            run.font.size = Pt(style.get("size", 16))
            run.font.bold = style.get("bold", False)
            run.font.color.rgb = style.get("color", TEXT)
            if "letter" in style:
                run.font._rPr.set("spc", str(int(style["letter"])))
    return tb


def bullets(slide, x, y, w, h, items, size=15, color=SOFT, gap=5, bullet_color=ACCENT, line=1.05):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    for index, item in enumerate(items):
        p = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        p.line_spacing = line
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(int(Inches(0.23))))
        pPr.set("indent", str(int(-Inches(0.18))))
        bu_font = etree.SubElement(pPr, qn("a:buFont"))
        bu_font.set("typeface", "Arial")
        bu_char = etree.SubElement(pPr, qn("a:buChar"))
        bu_char.set("char", "•")
        bu_clr = etree.SubElement(pPr, qn("a:buClr"))
        srgb = etree.SubElement(bu_clr, qn("a:srgbClr"))
        srgb.set("val", rgb_hex(bullet_color))
        run = p.add_run()
        run.text = item
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.color.rgb = color
    return tb


def add_picture_fit(slide, path, x, y, w, h, border=True):
    doc = pymupdf.open(str(path))
    page = doc[0]
    px_w, px_h = page.rect.width, page.rect.height
    ratio = min(w / px_w, h / px_h)
    draw_w, draw_h = px_w * ratio, px_h * ratio
    left = x + (w - draw_w) / 2
    top = y + (h - draw_h) / 2
    pic = slide.shapes.add_picture(
        str(path), Inches(left), Inches(top), Inches(draw_w), Inches(draw_h)
    )
    if border:
        pic.line.color.rgb = BORDER
        pic.line.width = Pt(0.8)
    return pic


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def background(slide, variant=0):
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = BG
    circle(slide, 10.2, -2.4, 6.6, fill=BG2)
    circle(slide, -2.8, 5.4, 5.2, fill=BG2)
    if variant == 1:
        circle(slide, 8.4, 0.8, 5.2, fill=RGBColor(0x10, 0x1D, 0x2E))
    rect(slide, 0, 0, 0.055, H, fill=ACCENT2)


def base(prs, kicker, title_lines, page):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background(slide)
    rect(slide, 0.7, 0.38, 0.34, 0.055, fill=ACCENT)
    put_text(
        slide,
        1.16,
        0.3,
        9.8,
        0.28,
        kicker.upper(),
        size=9.5,
        color=ACCENT,
        bold=True,
        letter=180,
    )
    lines = []
    for index, line in enumerate(title_lines):
        lines.append(
            {
                "parts": [(line, {"size": 31, "bold": True, "font": FONT_B, "color": TEXT})],
                "line": 0.96,
                "space_before": 0 if index == 0 else 2,
            }
        )
    rich_paragraphs(slide, 0.7, 0.67, 12.0, 1.12, lines)
    put_text(
        slide,
        0.7,
        7.07,
        8.5,
        0.2,
        "ORACLEDOCK STUDIO  ·  TECHNICAL DEFENSE",
        size=8,
        color=MUTED,
        letter=120,
    )
    put_text(
        slide,
        11.8,
        7.05,
        0.8,
        0.2,
        f"{page:02d}",
        size=9,
        color=MUTED,
        align=PP_ALIGN.RIGHT,
    )
    return slide


def stat_card(slide, x, y, w, h, value, label, accent=ACCENT):
    box(slide, x, y, w, h, fill=CARD, line=BORDER, radius=0.09)
    put_text(slide, x + 0.22, y + 0.16, w - 0.4, 0.48, value, size=24, bold=True, font=FONT_B)
    put_text(
        slide,
        x + 0.22,
        y + 0.68,
        w - 0.4,
        0.36,
        label.upper(),
        size=8,
        color=MUTED,
        letter=90,
    )
    rect(slide, x, y, 0.06, h, fill=accent)


def pill(slide, x, y, w, label, color=MUTED, fill=CARD2):
    box(slide, x, y, w, 0.32, fill=fill, line=BORDER, radius=0.5, line_w=0.8)
    put_text(
        slide,
        x,
        y + 0.055,
        w,
        0.2,
        label,
        size=8.5,
        color=color,
        align=PP_ALIGN.CENTER,
        bold=True,
        letter=50,
    )


def build():
    ASSETS.mkdir(parents=True, exist_ok=True)
    for key, name in {
        "platform": "platform-architecture.svg",
        "console": "console-architecture.svg",
        "erd": "schema-erd.svg",
    }.items():
        doc = pymupdf.open(str(DOCS / "diagrams" / name))
        doc[0].get_pixmap(dpi=220, alpha=False).save(ASSETS / f"{key}.png")

    prs = Presentation()
    prs.slide_width = Inches(W)
    prs.slide_height = Inches(H)
    prs.core_properties.title = "OracleDock Studio — Technical Presentation"
    prs.core_properties.subject = "Containerized Oracle 26ai Free platform with a local operations console"
    prs.core_properties.author = "OracleDock Studio Project"

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background(slide, variant=1)
    circle(slide, 9.2, -2.3, 6.9, fill=RGBColor(0x15, 0x23, 0x35))
    put_text(
        slide,
        0.8,
        0.62,
        6.0,
        0.3,
        "PROJECT 20  ·  TECHNICAL PRESENTATION",
        size=9.5,
        color=ACCENT,
        bold=True,
        letter=200,
    )
    rich_paragraphs(
        slide,
        0.78,
        1.12,
        6.3,
        1.9,
        [
            {
                "parts": [
                    ("OracleDock", {"size": 54, "bold": True, "font": FONT_B, "color": WHITE}),
                    ("\nStudio", {"size": 54, "bold": True, "font": FONT_B, "color": ACCENT}),
                ],
                "line": 0.88,
            }
        ],
    )
    put_text(
        slide,
        0.82,
        3.18,
        5.7,
        1.0,
        "A reproducible Oracle 26ai Free platform — with an operator console that preserves every guarantee.",
        size=15.5,
        color=SOFT,
        line=1.25,
    )
    put_text(
        slide,
        0.82,
        5.52,
        6.1,
        0.3,
        "WINDOWS 11  ·  DOCKER DESKTOP  ·  127.0.0.1:1521/FREEPDB1",
        size=8.5,
        color=MUTED,
        letter=80,
    )
    put_text(slide, 0.82, 5.88, 2.5, 0.3, "4 DECEMBER 2026", size=8.5, color=MUTED, letter=100)
    values = [("19/19", "RUNTIME TESTS"), ("992 s", "FULL GATE"), ("120", "BACKEND TESTS"), ("17/17", "BROWSER CHECKS")]
    for index, (value, label) in enumerate(values):
        x = 0.82 + index * 1.52
        put_text(slide, x, 6.35, 1.35, 0.4, value, size=19, bold=True, font=FONT_B)
        put_text(slide, x, 6.73, 1.4, 0.2, label, size=7, color=MUTED, letter=80)

    frame_x, frame_y, frame_w, frame_h = 7.12, 1.42, 5.55, 4.22
    box(slide, frame_x - 0.08, frame_y - 0.08, frame_w + 0.16, frame_h + 0.16, fill=CARD2, line=BORDER, radius=0.03)
    add_picture_fit(slide, DOCS / "screenshots" / "overview.png", frame_x, frame_y, frame_w, frame_h, border=True)
    put_text(
        slide,
        frame_x + 0.02,
        5.8,
        5.2,
        0.25,
        "LIVE CONSOLE  ·  OVERVIEW",
        size=7.5,
        color=MUTED,
        letter=140,
    )
    put_text(
        slide,
        frame_x + 0.02,
        6.08,
        5.3,
        0.5,
        "Healthy container · 5 tables · 40 rows · 6/6 acceptance checks",
        size=9,
        color=SOFT,
    )
    notes(
        slide,
        "Opening. OracleDock Studio is Project 20: a containerized Oracle 26ai Free platform on a constrained Windows host, plus a local console that makes the verified workflow usable. The headline numbers are the runtime gate, the forced-recreate persistence proof, the backup/restore parity, and a new 17-check browser suite.",
    )

    slide = base(prs, "01 · Context", ["Starting Oracle is easy.", "Trusting it is not."], 2)
    cards = [
        ("01", "Which image?", "Floating tags and silent updates make the runtime unknowable.", ACCENT),
        ("02", "Where is the data?", "A bind mount or anonymous volume can disappear with the container.", AMBER),
        ("03", "Can it be restored?", "A dump that was never imported is only a hope.", TEAL),
        ("04", "Can it be operated safely?", "Global cleanup commands can touch unrelated legacy containers.", ACCENT),
    ]
    for index, (num, title, body, color) in enumerate(cards):
        col = index % 2
        row = index // 2
        x = 0.7 + col * 6.08
        y = 2.05 + row * 1.72
        box(slide, x, y, 5.82, 1.42, fill=CARD, line=BORDER, radius=0.08)
        rect(slide, x, y, 0.06, 1.42, fill=color)
        put_text(slide, x + 0.28, y + 0.18, 0.55, 0.4, num, size=15, bold=True, color=color, font=FONT_B)
        put_text(slide, x + 0.82, y + 0.18, 4.7, 0.34, title, size=15.5, bold=True, font=FONT_B)
        put_text(slide, x + 0.82, y + 0.62, 4.7, 0.6, body, size=11.5, color=MUTED, line=1.2)
    box(slide, 0.7, 5.72, 11.92, 0.78, fill=RGBColor(0x1A, 0x14, 0x11), line=RGBColor(0x4A, 0x2B, 0x22), radius=0.1)
    rich_paragraphs(
        slide,
        1.0,
        5.9,
        11.3,
        0.45,
        [{
            "parts": [
                ("The thesis: ", {"size": 13, "bold": True, "color": ACCENT}),
                ("reproducibility, persistence, recovery and safety are properties to be proven — not claimed.", {"size": 13, "color": SOFT}),
            ]
        }],
        anchor=MSO_ANCHOR.MIDDLE,
    )
    notes(
        slide,
        "The problem is not whether Oracle can start in a container. It is whether the operator can trust what is running. Four questions drive the design: image identity, data location, restore evidence, and safe operation on a shared host with legacy containers.",
    )

    slide = base(prs, "02 · Delivered", ["One platform. Three guarantees.", "One operator console."], 3)
    columns = [
        ("PLATFORM", "Reproducible", ["Digest-pinned Oracle 26ai Free", "Named volume only state", "Loopback-only listener", "Idempotent SQL bootstrap"], ACCENT),
        ("RECOVERY", "Provable", ["Data Pump export + SHA-256", "Isolated restore schema", "5/5 tables · 12/12 rows", "Marker survives recreate"], TEAL),
        ("CONSOLE", "Operable", ["React SPA + FastAPI", "Nine live-verified pages", "SELECT-only SQL workbench", "Named schedules + guarded retention"], AMBER),
    ]
    for index, (kicker, title, items, color) in enumerate(columns):
        x = 0.7 + index * 4.02
        box(slide, x, 1.95, 3.78, 4.04, fill=CARD, line=BORDER, radius=0.06)
        rect(slide, x, 1.95, 3.78, 0.055, fill=color)
        put_text(slide, x + 0.28, 2.2, 3.2, 0.22, kicker, size=8.5, color=color, bold=True, letter=150)
        put_text(slide, x + 0.28, 2.5, 3.2, 0.4, title, size=20, bold=True, font=FONT_B)
        bullets(slide, x + 0.28, 3.12, 3.15, 2.45, items, size=12, gap=7, bullet_color=color)
    box(slide, 0.7, 6.22, 11.92, 0.55, fill=CARD2, line=BORDER, radius=0.12)
    values = [("19/19", "runtime tests"), ("991.918 s", "full gate"), ("120", "backend tests"), ("17/17", "browser checks")]
    for index, (value, label) in enumerate(values):
        x = 0.98 + index * 2.95
        put_text(slide, x, 6.33, 0.95, 0.26, value, size=13, bold=True, color=TEXT, font=FONT_B)
        put_text(slide, x + 0.95, 6.37, 1.8, 0.2, label, size=8.5, color=MUTED)
    notes(
        slide,
        "The deliverable has three parts. The platform proves reproducibility and persistence, the recovery path proves restorability, and the console proves the workflow can be operated without weakening the first two. The bottom strip is the evidence line, now including browser assertions.",
    )

    slide = base(prs, "03 · Architecture", ["One Compose service.", "One source of truth."], 4)
    arch_cards = [
        (0.7, 3.66, "HOST · WINDOWS 11", [
            "Docker Desktop 4.52",
            "WSL2 · 8 vCPU · 3.75 GiB",
            "Engine 29.0.1",
            "Console on 127.0.0.1:8090",
        ], ACCENT),
        (4.82, 3.82, "COMPOSE PROJECT", [
            "oracledock-studio",
            "Single service · digest pinned",
            "Bridge network · loopback publish",
            "Read-only init and health mounts",
        ], AMBER),
        (9.10, 3.53, "CONTAINER", [
            "oracledock-oracle",
            "Oracle 26ai Free · 23.26.3",
            "CDB FREE → FREEPDB1",
            "SQL health probe · ORACLEDOCK_DEMO",
        ], TEAL),
    ]
    for index, (x, w, title, items, color) in enumerate(arch_cards):
        box(slide, x, 1.92, w, 3.42, fill=CARD, line=BORDER, radius=0.06)
        rect(slide, x, 1.92, w, 0.055, fill=color)
        put_text(slide, x + 0.26, 2.18, w - 0.5, 0.22, title, size=9, color=color, bold=True, letter=110)
        bullets(slide, x + 0.26, 2.62, w - 0.5, 2.5, items, size=11, gap=8, bullet_color=color, line=1.12)
        if index < len(arch_cards) - 1:
            put_text(slide, x + w + 0.02, 3.26, 0.38, 0.4, "›", size=26, color=ACCENT, align=PP_ALIGN.CENTER)

    box(slide, 0.7, 5.62, 5.76, 1.12, fill=CARD2, line=BORDER, radius=0.08)
    put_text(slide, 0.98, 5.82, 2.3, 0.22, "NAMED VOLUME", size=8.5, color=TEAL, bold=True, letter=120)
    put_text(slide, 0.98, 6.10, 5.1, 0.3, "oracledock_oracle_data", size=13, color=TEXT, font="Consolas")
    put_text(slide, 0.98, 6.44, 5.0, 0.2, "/opt/oracle/oradata · the only persistent state", size=9, color=MUTED)

    box(slide, 6.84, 5.62, 5.79, 1.12, fill=RGBColor(0x1A, 0x14, 0x11), line=RGBColor(0x4A, 0x2B, 0x22), radius=0.08)
    put_text(slide, 7.12, 5.82, 2.6, 0.22, "LOOPBACK ENDPOINT", size=8.5, color=ACCENT, bold=True, letter=120)
    put_text(slide, 7.12, 6.10, 5.1, 0.3, "127.0.0.1:1521/FREEPDB1", size=13, color=TEXT, font="Consolas")
    put_text(slide, 7.12, 6.44, 5.0, 0.2, "No Docker socket · no browser-held password", size=9, color=MUTED)
    notes(
        slide,
        "Everything is declared in one Compose file. The digest-pinned image is fixed, the named volume is the only persistent state, and all other mounts are read-only bind mounts. The console is a separate host process on 8090; it never gets a Docker socket or a database password.",
    )

    slide = base(prs, "04 · Persistence", ["A new container.", "The same data."], 5)
    steps = [
        ("1", "Insert evidence", "Write a UUID marker to PERSISTENCE_LOG and commit."),
        ("2", "Replace container", "docker compose up -d --force-recreate."),
        ("3", "Wait for health", "SQL health probe passes; container ID is new."),
        ("4", "Reconnect and assert", "Marker present exactly once; named volume still attached."),
    ]
    for index, (num, title, body) in enumerate(steps):
        y = 1.95 + index * 1.16
        circle(slide, 0.75, y + 0.12, 0.46, fill=ACCENT if index == 3 else CARD2, line=ACCENT)
        put_text(slide, 0.75, y + 0.2, 0.46, 0.22, num, size=12, bold=True, color=WHITE if index == 3 else ACCENT, align=PP_ALIGN.CENTER, font=FONT_B)
        if index < 3:
            rect(slide, 0.97, y + 0.6, 0.02, 0.6, fill=BORDER)
        put_text(slide, 1.42, y + 0.10, 5.55, 0.3, title, size=15, bold=True, font=FONT_B)
        put_text(slide, 1.42, y + 0.45, 5.55, 0.42, body, size=11, color=MUTED, line=1.2)
    box(slide, 7.35, 1.95, 5.2, 3.65, fill=CARD, line=BORDER, radius=0.05)
    put_text(slide, 7.62, 2.2, 4.6, 0.22, "EVIDENCE · PERSISTENCE GATE", size=8.5, color=TEAL, bold=True, letter=140)
    rich_paragraphs(
        slide,
        7.62,
        2.58,
        4.65,
        2.25,
        [
            {"parts": [("19/19", {"size": 42, "bold": True, "font": FONT_B, "color": WHITE})], "line": 0.9},
            {"parts": [("tests passed in 991.918 s", {"size": 12, "color": MUTED})], "space_before": 2},
            {"parts": [("marker  ", {"size": 9, "color": MUTED}), ("persistence-09b1e7a4…", {"size": 10, "color": TEAL, "font": "Consolas"})], "space_before": 18},
            {"parts": [("container  ", {"size": 9, "color": MUTED}), ("changed", {"size": 10, "color": SOFT, "font": "Consolas"})], "space_before": 5},
            {"parts": [("volume  ", {"size": 9, "color": MUTED}), ("oracledock_oracle_data", {"size": 10, "color": SOFT, "font": "Consolas"})], "space_before": 5},
        ],
    )
    box(slide, 0.7, 6.45, 11.92, 0.42, fill=RGBColor(0x1A, 0x14, 0x11), line=RGBColor(0x4A, 0x2B, 0x22), radius=0.12)
    put_text(slide, 0.96, 6.54, 11.2, 0.22, "The persistence test never uses down -v and never removes the named volume.", size=10, color=ACCENT, bold=True)
    notes(
        slide,
        "Persistence is the architectural centrepiece. The test inserts a marker, forces a container replacement, waits for real database health, and proves the marker survived exactly once. The container identity changes; the volume does not. That is stronger than a restart test.",
    )

    slide = base(prs, "05 · Recovery", ["A backup is only real", "after a restore."], 6)
    flow = [
        ("01", "Export", "Data Pump schema export with flashback consistency."),
        ("02", "Protect", "Dump + log + SHA-256 sidecar. Observed size ≈0.7 MB."),
        ("03", "Restore", "Import into ORACLEDOCK_DEMO_RESTORE, not live data."),
        ("04", "Verify", "Source and target: 5/5 tables, 12/12 compared rows."),
    ]
    for index, (num, title, body) in enumerate(flow):
        x = 0.7 + index * 3.03
        box(slide, x, 1.98, 2.78, 2.78, fill=CARD, line=BORDER, radius=0.06)
        put_text(slide, x + 0.24, 2.18, 0.6, 0.3, num, size=11, color=ACCENT, bold=True, letter=80)
        put_text(slide, x + 0.24, 2.58, 2.3, 0.35, title, size=17, bold=True, font=FONT_B)
        put_text(slide, x + 0.24, 3.02, 2.3, 1.45, body, size=10.5, color=MUTED, line=1.2)
        if index < 3:
            put_text(slide, x + 2.78, 3.15, 0.28, 0.3, "›", size=22, color=ACCENT, align=PP_ALIGN.CENTER)
    stat_card(slide, 0.7, 5.1, 2.8, 1.08, "12 = 12", "row parity")
    stat_card(slide, 3.72, 5.1, 2.8, 1.08, "5 = 5", "table parity", accent=TEAL)
    stat_card(slide, 6.74, 5.1, 2.8, 1.08, "≈0.7 MB", "dump size", accent=AMBER)
    box(slide, 9.78, 5.1, 2.84, 1.08, fill=RGBColor(0x1A, 0x14, 0x11), line=RGBColor(0x4A, 0x2B, 0x22), radius=0.1)
    put_text(slide, 10.0, 5.24, 2.4, 0.25, "DEFAULT IS SAFE", size=8, color=ACCENT, bold=True, letter=120)
    put_text(slide, 10.0, 5.52, 2.45, 0.5, "The destructive --replace mode is not automated.", size=9.5, color=SOFT, line=1.15)
    put_text(
        slide,
        0.7,
        6.55,
        11.9,
        0.35,
        "Restore is non-destructive by default: the live schema is never the first target.",
        size=11,
        color=MUTED,
    )
    notes(
        slide,
        "The recovery claim is behavioural. Export produces a dump and a checksum; restore imports into a separate schema with a random in-memory password; verification compares table and row counts. The live schema is untouched. The destructive replace mode exists but is not part of the automated suite. Named backup schedules (interval, daily or weekly rules, with catch-up policy and a cross-process lock) now run the same verified export, and checksum-gated retention — dumps, restore history and job rows via a per-schedule bound, quarantined in `.trash/` before purge — shrinks the archive — still inside the console process; an opt-in copy dir and webhook extend reach without off-host infrastructure.",
    )

    slide = base(prs, "06 · Data model", ["Small model.", "Real constraints."], 7)
    add_picture_fit(slide, ASSETS / "erd.png", 0.55, 1.78, 8.0, 4.95, border=False)
    box(slide, 8.85, 1.88, 3.72, 1.0, fill=CARD, line=BORDER, radius=0.08)
    put_text(slide, 9.1, 2.03, 1.5, 0.45, "40", size=26, bold=True, font=FONT_B)
    put_text(slide, 9.1, 2.5, 2.9, 0.22, "SEED ROWS · 5 TABLES", size=7.5, color=MUTED, letter=100)
    box(slide, 8.85, 3.02, 3.72, 0.96, fill=CARD, line=BORDER, radius=0.08)
    put_text(slide, 9.1, 3.16, 3.2, 0.26, "5 PK · 4 FK · 5 CHECK · 3 UNIQUE", size=10.5, color=SOFT, bold=True)
    put_text(slide, 9.1, 3.5, 3.25, 0.3, "Constraints are part of the demo, not an afterthought.", size=8.5, color=MUTED, line=1.1)
    bullets(
        slide,
        8.95,
        4.22,
        3.5,
        2.2,
        [
            "Self-referencing manager hierarchy",
            "Composite key on assignments",
            "Dedicated 64 MiB tablespace",
            "PERSISTENCE_LOG as evidence anchor",
        ],
        size=10.5,
        gap=6,
        bullet_color=TEAL,
    )
    put_text(
        slide,
        0.62,
        6.82,
        11.9,
        0.2,
        "The workbench sample groups twelve employees into five departments — a result that is easy to verify visually.",
        size=8.5,
        color=MUTED,
    )
    notes(
        slide,
        "The schema is deliberately small but relational: master data, a many-to-many assignment table, and a self-referencing manager hierarchy. PERSISTENCE_LOG is an operational evidence table. The seed data makes joins and grouped queries meaningful without hiding problems in volume.",
    )

    slide = base(prs, "07 · Evidence", ["992 seconds of truth."], 8)
    rich_paragraphs(
        slide,
        0.7,
        1.86,
        3.1,
        1.6,
        [
            {"parts": [("19/19", {"size": 48, "bold": True, "font": FONT_B, "color": WHITE})], "line": 0.86},
            {"parts": [("tests passed", {"size": 13, "color": MUTED})], "space_before": 4},
            {"parts": [("0", {"size": 30, "bold": True, "font": FONT_B, "color": TEAL})], "space_before": 10},
            {"parts": [("failures", {"size": 11, "color": MUTED})], "space_before": 2},
        ],
    )
    matrix = [
        ("Safe suites", "16 passed · 2 opt-in skipped"),
        ("Persistence", "18 passed · container changed"),
        ("Full gate", "19 passed · 991.918 s"),
        ("Restore", "5/5 tables · 12/12 rows"),
    ]
    for index, (label, value) in enumerate(matrix):
        y = 3.78 + index * 0.62
        rect(slide, 0.7, y, 0.04, 0.46, fill=TEAL if index in (2, 3) else ACCENT)
        put_text(slide, 0.9, y + 0.02, 1.6, 0.24, label, size=9, color=MUTED, bold=True)
        put_text(slide, 2.25, y, 2.2, 0.3, value, size=10.5, color=SOFT)
    add_picture_fit(slide, DOCS / "screenshots" / "tests.png", 4.95, 1.8, 7.7, 4.82, border=True)
    pill(slide, 4.98, 6.75, 2.2, "120 BACKEND TESTS", color=TEAL)
    pill(slide, 7.32, 6.75, 2.1, "17 E2E CHECKS", color=AMBER)
    pill(slide, 9.56, 6.75, 2.0, "12 SCREENSHOTS", color=MUTED)
    notes(
        slide,
        "The runtime gate is the primary evidence: 19 tests in 991.918 seconds, including a forced recreate and a Data Pump round trip. The console adds 120 backend tests — SQL guard, signed audit chain, schedule and retention — seventeen browser assertions, nine live-exercised pages, and twelve screenshots. The test center exposes the same runs to the operator.",
    )

    slide = base(prs, "08 · Console", ["A narrow surface.", "A complete operator loop."], 9)
    add_picture_fit(slide, DOCS / "screenshots" / "overview.png", 0.62, 1.82, 8.0, 5.0, border=True)
    put_text(slide, 8.9, 1.9, 3.4, 0.22, "NINE PAGES", size=8.5, color=ACCENT, bold=True, letter=150)
    pages = ["Overview", "Schema", "Data", "Workbench", "Operations", "Backups", "Tests", "Logs", "Settings"]
    for index, page in enumerate(pages):
        col = index % 2
        row = index // 2
        pill(slide, 8.92 + col * 1.68, 2.22 + row * 0.44, 1.55, page.upper(), color=SOFT)
    bullets(
        slide,
        8.92,
        4.8,
        3.5,
        1.85,
        [
            "Read-only by default",
            "Typed tokens for mutations",
            "Streamed, cancellable jobs",
            "Loopback-only, no telemetry",
        ],
        size=10.5,
        gap=6,
        bullet_color=ACCENT,
    )
    put_text(slide, 0.62, 6.9, 7.9, 0.2, "The console is a presentation layer for an already verified workflow.", size=8.5, color=MUTED)
    notes(
        slide,
        "The console is deliberately narrow. It does not reimplement Docker or Oracle logic; it reads state, invokes the audited wrappers, and records jobs. Nine pages cover the full operator loop: overview, schema, data, SQL, operations, backups, tests, logs, and settings.",
    )

    slide = base(prs, "09 · Product", ["Every page exercised", "against the live database."], 10)
    gallery = [
        ("schema.png", "Schema explorer"),
        ("workbench-results.png", "SQL workbench"),
        ("operations.png", "Operations"),
        ("backups.png", "Backups & restore"),
        ("tests.png", "Test center"),
        ("settings-connection.png", "Connection probe"),
    ]
    for index, (file, label) in enumerate(gallery):
        col = index % 3
        row = index // 3
        x = 0.62 + col * 4.07
        y = 1.78 + row * 2.58
        add_picture_fit(slide, DOCS / "screenshots" / file, x, y, 3.82, 2.12, border=True)
        put_text(slide, x, y + 2.18, 3.8, 0.22, label.upper(), size=8, color=SOFT, bold=True, letter=80)
    notes(
        slide,
        "These are live captures, not mockups. The page gallery shows the schema explorer, the workbench returning real rows, operations with the job console, backup inventory, the test center, and a successful connection probe. The UI was driven through headless Chrome after waiting for real render conditions.",
    )

    slide = base(prs, "10 · Guardrails", ["The workbench cannot", "mutate the database."], 11)
    box(slide, 0.7, 1.9, 6.45, 3.98, fill=RGBColor(0x08, 0x10, 0x1A), line=BORDER, radius=0.04)
    put_text(slide, 0.96, 2.12, 3.5, 0.22, "SAMPLES/EMPLOYEES_BY_DEPARTMENT.SQL", size=7.5, color=MUTED, letter=80)
    code_lines = [
        ("SELECT", ACCENT),
        ("  d.department_name,", SOFT),
        ("  COUNT(e.employee_id) AS headcount", SOFT),
        ("FROM employees e", SOFT),
        ("JOIN departments d USING (department_id)", SOFT),
        ("GROUP BY d.department_name", SOFT),
        ("ORDER BY headcount DESC;", SOFT),
    ]
    for index, (line, color) in enumerate(code_lines):
        put_text(slide, 0.96, 2.55 + index * 0.38, 5.9, 0.3, line, size=12, color=color, font="Consolas")
    box(slide, 0.96, 5.32, 3.1, 0.36, fill=RGBColor(0x0D, 0x2A, 0x22), line=RGBColor(0x1E, 0x5B, 0x46), radius=0.3)
    put_text(slide, 0.98, 5.4, 3.05, 0.2, "5 ROWS  ·  1,920 MS  ·  READ ONLY", size=7.5, color=TEAL, bold=True, align=PP_ALIGN.CENTER, letter=50)
    guards = [
        ("One statement", "No multi-statement input."),
        ("SELECT only", "Set operations allowed; DML/DDL/PLSQL rejected."),
        ("Bounded", "20,000 chars; 1–1,000 returned rows."),
        ("Read-only", "SET TRANSACTION READ ONLY at the connection."),
    ]
    for index, (title, body) in enumerate(guards):
        col = index % 2
        row = index // 2
        x = 7.45 + col * 2.62
        y = 1.9 + row * 1.52
        box(slide, x, y, 2.45, 1.34, fill=CARD, line=BORDER, radius=0.08)
        put_text(slide, x + 0.2, y + 0.16, 2.05, 0.3, title, size=12, bold=True, font=FONT_B)
        put_text(slide, x + 0.2, y + 0.53, 2.05, 0.65, body, size=8.5, color=MUTED, line=1.15)
    put_text(
        slide,
        7.45,
        5.1,
        4.95,
        0.5,
        "sqlglot is the error layer. The read-only user and transaction are the boundary.",
        size=10,
        color=ACCENT,
        bold=True,
        line=1.2,
    )
    notes(
        slide,
        "The workbench is SELECT-only by construction. sqlglot rejects everything except a single SELECT or set operation; the connection also runs inside a read-only transaction. Row and length limits keep results bounded. The parser improves errors, but the database privileges are the real boundary.",
    )

    slide = base(prs, "11 · Operations", ["Mutations require intent,", "not a click."], 12)
    tokens = [
        ("STOP", "stop the container cleanly"),
        ("RESTART", "restart and wait for health"),
        ("RECREATE", "force-recreate, preserve volume"),
        ("RESTORE", "restore into the isolated schema"),
        ("FULL", "run the 19-test full gate"),
        ("PRUNE", "apply verified-dump retention"),
    ]
    for index, (token, meaning) in enumerate(tokens):
        y = 1.9 + index * 0.64
        box(slide, 0.7, y, 5.5, 0.56, fill=CARD, line=BORDER, radius=0.12)
        pill(slide, 0.86, y + 0.11, 1.18, token, color=ACCENT, fill=RGBColor(0x1D, 0x14, 0x11))
        put_text(slide, 2.22, y + 0.15, 3.75, 0.26, meaning, size=10, color=SOFT)
    put_text(slide, 0.7, 6.02, 5.5, 0.48, "Validated server-side. The dialog is not the control.", size=10.5, color=MUTED, line=1.2)
    flow_steps = [
        ("Browser", "typed intent"),
        ("FastAPI", "token check"),
        ("Job queue", "one worker"),
        ("Wrapper", "fixed script"),
        ("Docker", "bounded action"),
    ]
    for index, (title, sub) in enumerate(flow_steps):
        y = 1.95 + index * 0.86
        if index < len(flow_steps) - 1:
            put_text(slide, 8.45, y + 0.52, 0.3, 0.24, "↓", size=12, color=ACCENT, align=PP_ALIGN.CENTER)
        box(slide, 6.82, y, 4.35, 0.58, fill=CARD, line=BORDER, radius=0.12)
        put_text(slide, 7.05, y + 0.12, 1.65, 0.26, title, size=10.5, bold=True, font=FONT_B)
        put_text(slide, 8.65, y + 0.14, 2.3, 0.26, sub, size=9, color=MUTED)
    box(slide, 6.82, 6.15, 5.8, 0.5, fill=RGBColor(0x0D, 0x2A, 0x22), line=RGBColor(0x1E, 0x5B, 0x46), radius=0.1)
    put_text(slide, 7.02, 6.25, 5.45, 0.24, "Sequential · streamed output · cancellable · audited", size=9, color=TEAL, bold=True, letter=40)
    notes(
        slide,
        "Every mutation is named and confirmed. Tokens are validated by the API, not just the UI. The backend queues one job at a time, calls a fixed wrapper, streams output, and records transitions. Cancellation kills the PowerShell tree. This is intentionally not a general command endpoint.",
    )

    slide = base(prs, "12 · Safety", ["Safety is what the", "system cannot do."], 13)
    controls = [
        ("Loopback only", "Database on 127.0.0.1:1521; console on 127.0.0.1:8090.", ACCENT),
        ("No Docker socket", "The browser cannot submit arbitrary Docker commands.", TEAL),
        ("No destructive primitives", "No prune, down -v, or volume removal in scripts or console.", ACCENT),
        ("Secrets stay server-side", "Only password_configured is returned; values are masked.", AMBER),
        ("Legacy read-only", "oracle-db and funny_mccarthy are never started or removed.", TEAL),
        ("Redacted evidence", "No full docker inspect, no environment dump, no credentials.", ACCENT),
    ]
    for index, (title, body, color) in enumerate(controls):
        col = index % 3
        row = index // 3
        x = 0.7 + col * 4.05
        y = 1.95 + row * 1.82
        box(slide, x, y, 3.82, 1.56, fill=CARD, line=BORDER, radius=0.06)
        rect(slide, x, y, 3.82, 0.045, fill=color)
        put_text(slide, x + 0.24, y + 0.22, 3.3, 0.3, title, size=12.5, bold=True, font=FONT_B)
        put_text(slide, x + 0.24, y + 0.62, 3.28, 0.78, body, size=9, color=MUTED, line=1.18)
    box(slide, 0.7, 5.85, 11.92, 0.62, fill=RGBColor(0x1A, 0x14, 0x11), line=RGBColor(0x4A, 0x2B, 0x22), radius=0.1)
    rich_paragraphs(
        slide,
        0.96,
        6.02,
        11.3,
        0.34,
        [{
            "parts": [
                ("Residual risk: ", {"size": 10, "bold": True, "color": ACCENT}),
                ("loopback-only is an assumption, not authentication. Do not expose port 8090.", {"size": 10, "color": SOFT}),
            ]
        }],
        anchor=MSO_ANCHOR.MIDDLE,
    )
    notes(
        slide,
        "Safety is a set of absences: no Docker socket, no destructive primitives, no secrets in responses, no lifecycle path for legacy containers. The one assumption is that loopback stays loopback. If the console were exposed, it would need authentication and TLS before use.",
    )

    slide = base(prs, "13 · Assurance", ["Browser proof.", "Preflight. Decisions."], 14)
    box(slide, 0.7, 1.9, 7.45, 4.72, fill=CARD, line=BORDER, radius=0.06)
    rect(slide, 0.7, 1.9, 7.45, 0.055, fill=ACCENT)
    put_text(slide, 0.98, 2.14, 3.2, 0.24, "PLAYWRIGHT · 17/17 PASSED", size=9, color=ACCENT, bold=True, letter=120)
    put_text(slide, 0.98, 2.45, 6.8, 0.4, "Behaviour, not screenshots.", size=19, bold=True, font=FONT_B)
    bullets(
        slide,
        0.98,
        3.05,
        6.75,
        3.2,
        [
            "Overview status read from the live /api/status response",
            "Theme toggle and Ctrl K command palette navigation",
            "Schema constraints, real data rows and the sample SELECT",
            "DELETE FROM employees rejected with HTTP 400",
            "Operations token guard: no POST /api/ops/* request sent",
            "Backup checksums, schedule save/pause, retention preview",
            "Restore proof manifest, audit chain and signatures",
            "Connection probe, env fingerprint and mobile layout",
        ],
        size=10,
        gap=5,
        bullet_color=ACCENT,
        line=1.05,
    )

    box(slide, 8.42, 1.9, 4.2, 2.22, fill=CARD, line=BORDER, radius=0.06)
    rect(slide, 8.42, 1.9, 4.2, 0.055, fill=TEAL)
    put_text(slide, 8.68, 2.12, 3.6, 0.22, "DOCTOR · READ-ONLY", size=8.5, color=TEAL, bold=True, letter=110)
    put_text(slide, 8.68, 2.42, 3.6, 0.32, "12 PASS · 1 WARN · 0 FAIL", size=14, bold=True, font=FONT_B)
    bullets(
        slide,
        8.68,
        2.9,
        3.62,
        1.05,
        [
            "Docker, .env, Compose, digest",
            "Volume, health, loopback, legacy",
            "Safety scan; disk warning: 2.45 GB",
        ],
        size=9.5,
        gap=4,
        bullet_color=TEAL,
        line=1.05,
    )

    box(slide, 8.42, 4.3, 4.2, 2.32, fill=CARD, line=BORDER, radius=0.06)
    rect(slide, 8.42, 4.3, 4.2, 0.055, fill=AMBER)
    put_text(slide, 8.68, 4.52, 3.6, 0.22, "DECISIONS · 11 ADRs + THREAT MODEL", size=8.5, color=AMBER, bold=True, letter=100)
    bullets(
        slide,
        8.68,
        4.95,
        3.62,
        1.45,
        [
            "Named volume and loopback-only console",
            "SELECT-only workbench",
            "Legacy containers read-only",
            "No destructive Docker primitives",
            "Ten threats with residual risks",
        ],
        size=9.5,
        gap=5,
        bullet_color=AMBER,
        line=1.05,
    )
    put_text(
        slide,
        0.7,
        6.78,
        11.9,
        0.24,
        "The browser suite executes no lifecycle, backup or restore action. The preflight changes nothing.",
        size=9.5,
        color=ACCENT,
        bold=True,
    )
    notes(
        slide,
        "This is the new assurance layer. Playwright asserts the live console using installed Chrome: real status, theme and keyboard navigation, schema, data, SQL success and rejection, the typed-token guard, backups with a safe schedule/retention preview, the restore proof, the audit chain and signatures, the connection probe and mobile layout. No lifecycle, backup-apply or restore action runs. Doctor is read-only, reporting 12 passes, one honest disk warning and no failures. Eleven ADRs and a threat model record why the design is narrow and what risk remains.",
    )

    slide = base(prs, "14 · Honesty", ["What this is not."], 15)
    box(slide, 0.7, 1.95, 5.82, 4.2, fill=CARD, line=BORDER, radius=0.05)
    put_text(slide, 0.98, 2.2, 4.8, 0.25, "LIMITS", size=8.5, color=ACCENT, bold=True, letter=150)
    bullets(
        slide,
        0.98,
        2.62,
        5.15,
        3.2,
        [
            "Single node — no RAC, Data Guard or failover",
            "No authentication or TLS on the console",
            "In-process scheduler + opt-in logon task; opt-in copy dir",
            "First-ever image boot is not automated",
            "~1.2 MB JavaScript bundle",
        ],
        size=11,
        gap=8,
        bullet_color=ACCENT,
    )
    box(slide, 6.82, 1.95, 5.8, 4.2, fill=CARD, line=BORDER, radius=0.05)
    put_text(slide, 7.1, 2.2, 4.8, 0.25, "NEXT", size=8.5, color=TEAL, bold=True, letter=150)
    bullets(
        slide,
        7.1,
        2.62,
        5.15,
        3.2,
        [
            "Point-in-time recovery tests",
            "Cron rules, boot service, richer alerts",
            "Code-split editor and charts",
            "Auth, TLS and CSRF before exposure",
            "Disposable-volume first-boot test",
        ],
        size=11,
        gap=8,
        bullet_color=TEAL,
    )
    put_text(slide, 0.7, 6.42, 11.9, 0.35, "Scope is a feature: it keeps the guarantees auditable.", size=13, color=SOFT, bold=True, align=PP_ALIGN.CENTER)
    notes(
        slide,
        "The limits are explicit. This is a single-node local platform, not a production cluster. There is no login, only an in-process scheduler (interval/daily/weekly rules, opt-in logon task, no boot service) and no automated first-boot test. Browser assertions and decision records are now done; the next steps are deeper recovery tests and hardening before any exposure, not pretending the current scope is something else.",
    )

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background(slide, variant=1)
    circle(slide, 9.6, -1.8, 5.8, fill=RGBColor(0x15, 0x23, 0x35))
    put_text(slide, 0.8, 0.6, 6.5, 0.25, "16 · CLOSE", size=9.5, color=ACCENT, bold=True, letter=200)
    rich_paragraphs(
        slide,
        0.8,
        1.18,
        8.4,
        2.0,
        [
            {"parts": [("Deployed.", {"size": 42, "bold": True, "font": FONT_B, "color": WHITE})], "line": 1.0},
            {"parts": [("Persistent. Restorable. Verified.", {"size": 33, "bold": True, "font": FONT_B, "color": ACCENT})], "line": 1.0, "space_before": 2},
        ],
    )
    put_text(
        slide,
        0.82,
        3.25,
        7.2,
        0.7,
        "A reproducible Oracle platform, proven by 19 runtime tests — and an operator console that preserves the same guarantees.",
        size=14,
        color=SOFT,
        line=1.25,
    )
    values = [("19/19", "RUNTIME TESTS"), ("120", "BACKEND TESTS"), ("17/17", "BROWSER CHECKS")]
    for index, (value, label) in enumerate(values):
        x = 0.82 + index * 2.55
        put_text(slide, x, 4.45, 1.8, 0.46, value, size=24, bold=True, font=FONT_B)
        put_text(slide, x, 4.95, 2.1, 0.2, label, size=7.5, color=MUTED, letter=90)
    box(slide, 0.82, 5.72, 5.7, 0.86, fill=RGBColor(0x08, 0x10, 0x1A), line=BORDER, radius=0.06)
    put_text(slide, 1.02, 5.86, 5.3, 0.2, "RUN IT", size=7.5, color=TEAL, bold=True, letter=120)
    put_text(slide, 1.02, 6.1, 5.4, 0.22, ".\\scripts\\studio.ps1 -Open", size=10, color=SOFT, font="Consolas")
    put_text(slide, 1.02, 6.34, 5.4, 0.22, ".\\scripts\\test.ps1 -IncludePersistence -IncludeBackupRestore", size=8.5, color=MUTED, font="Consolas")
    put_text(slide, 8.9, 5.5, 3.7, 0.7, "Questions", size=30, bold=True, font=FONT_B, align=PP_ALIGN.RIGHT)
    put_text(slide, 8.9, 6.25, 3.7, 0.25, "Thank you", size=12, color=MUTED, align=PP_ALIGN.RIGHT)
    put_text(slide, 8.9, 6.58, 3.7, 0.22, "127.0.0.1:8090", size=8.5, color=ACCENT, align=PP_ALIGN.RIGHT, font="Consolas")
    notes(
        slide,
        "Close with the three claims: deployed, persistent and restorable, verified. The live console is on 127.0.0.1:8090, and its browser behaviour is now asserted by 17 checks. The full gate command is on screen; it recreates the container and performs the Data Pump round trip. Then invite questions.",
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print(f"saved {OUT} ({OUT.stat().st_size / 1024:.0f} KB), {len(prs.slides.__iter__.__self__._sldIdLst)} slides")


if __name__ == "__main__":
    build()
