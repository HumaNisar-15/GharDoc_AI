"""Professional GharDoc AI branded PDF inspection report in English, Roman Urdu, and Urdu (RTL).

STRICT LANGUAGE REQUIREMENT:
- English: Entire report in English.
- Urdu: Entire report in proper Urdu script, RTL layout, connected letters (arabic_reshaper + python-bidi + Noto Naskh Arabic).
  No Roman Urdu or English explanatory sentences.
- Roman Urdu: Entire report in natural Roman Urdu. No Urdu-script words or English explanatory sentences.
Official product names, brand names, formulas, numbers, and standard technical units may remain unchanged.
"""
import io
import os
import subprocess

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from product_localization import localize_calc
from i18n import t as translate
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether

ROOT = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(ROOT, "assets", "logo.png")

BRAND_PRIMARY = colors.HexColor("#6338D8")
BRAND_DARK = colors.HexColor("#202039")
BRAND_MUTED = colors.HexColor("#6C6A8A")
BRAND_SOFT = colors.HexColor("#F1EDFF")
BRAND_LINE = colors.HexColor("#E2DCF7")
SEV_COLORS = {
    "green": colors.HexColor("#12A150"),
    "yellow": colors.HexColor("#D98A04"),
    "red": colors.HexColor("#E5484D"),
}

_FONTS_REGISTERED = False


def _register_fonts():
    """Bundled static fonts, including every ReportLab family mapping; portable to Windows."""
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return
    fonts = {
        "GDLatin": "DejaVuSans.ttf", "GDLatinBold": "DejaVuSans-Bold.ttf",
        "GDLatinItalic": "DejaVuSans-Oblique.ttf", "GDLatinBoldItalic": "DejaVuSans-BoldOblique.ttf",
        "GDUrdu": "NotoNaskhArabic.ttf", "GDUrduBold": "NotoNaskhArabic-Bold.ttf",
    }
    for name, filename in fonts.items():
        pdfmetrics.registerFont(TTFont(name, os.path.join(ROOT, "assets", "fonts", filename)))
    pdfmetrics.registerFontFamily("GDLatin", normal="GDLatin", bold="GDLatinBold", italic="GDLatinItalic", boldItalic="GDLatinBoldItalic")
    # The Urdu family has no true italic face. Explicit upright fallbacks are intentional.
    pdfmetrics.registerFontFamily("GDUrdu", normal="GDUrdu", bold="GDUrduBold", italic="GDUrdu", boldItalic="GDUrduBold")
    _FONTS_REGISTERED = True


import re
from html import escape
from reportlab.platypus import Flowable


def shape_text(text, lang, wrap_width=72):
    """For one line only; wrapping happens in logical order in UrduParagraph."""
    text = str(text or "")
    if lang != "ur":
        return text
    # Isolate standard Latin identifiers/units as LTR embeddings before bidi.
    pattern = r"[A-Za-z0-9][A-Za-z0-9²³_.:/%+×–−-]*(?:[ ]+[A-Za-z0-9][A-Za-z0-9²³_.:/%+×–−-]*)*"
    isolated = re.sub(pattern, lambda m: "\u202a" + m.group(0) + "\u202c", text)
    return get_display(arabic_reshaper.reshape(isolated), base_dir="R")


class UrduParagraph(Flowable):
    """Wrap logical Urdu to the actual cell width, then shape and reorder each line.

    ReportLab's normal Paragraph wraps already-reordered text left to right; that
    reverses reading order across lines. This flowable instead shapes each final
    line and draws right-aligned runs, using Latin fallback for official names.
    """
    def __init__(self, text, style, visual_lines=None):
        super().__init__()
        self.text = str(text or "")
        self.style = style
        self.visual_lines = visual_lines
        self.spaceBefore = style.spaceBefore
        self.spaceAfter = style.spaceAfter
        self.keepWithNext = getattr(style, "keepWithNext", False)

    def runs(self, visual):
        bold = "Bold" in self.style.fontName
        arabic_font = "GDUrduBold" if bold else "GDUrdu"
        latin_font = "GDLatinBold" if bold else "GDLatin"
        runs = []
        for char in visual:
            font = arabic_font if ("\u0600" <= char <= "\u06ff" or "\ufb50" <= char <= "\ufdff" or "\ufe70" <= char <= "\ufeff") else latin_font
            if runs and runs[-1][0] == font:
                runs[-1] = (font, runs[-1][1] + char)
            else:
                runs.append((font, char))
        return runs

    def measure(self, visual):
        return sum(pdfmetrics.stringWidth(text, font, self.style.fontSize) for font, text in self.runs(visual))

    def wrap(self, width, height):
        self.width = width
        if self.visual_lines is None:
            self.lines = []
            for paragraph in self.text.splitlines() or [""]:
                current = ""
                for word in paragraph.split():
                    candidate = (current + " " + word).strip()
                    if current and self.measure(shape_text(candidate, "ur")) > width:
                        self.lines.append(shape_text(current, "ur"))
                        current = ""
                    # Exceptional identifiers longer than the available width are split,
                    # but ordinary official product names are never clipped.
                    if self.measure(shape_text(word, "ur")) > width:
                        chunk = ""
                        for char in word:
                            candidate = chunk + char
                            if chunk and self.measure(shape_text(candidate, "ur")) > width:
                                self.lines.append(shape_text(chunk, "ur"))
                                chunk = char
                            else:
                                chunk = candidate
                        current = chunk
                    else:
                        current = (current + " " + word).strip()
                self.lines.append(shape_text(current, "ur"))
        else:
            self.lines = self.visual_lines
        self.height = len(self.lines) * self.style.leading
        return width, self.height

    def split(self, width, height):
        self.wrap(width, height)
        count = int(height // self.style.leading)
        if count <= 0 or count >= len(self.lines):
            return []
        return [UrduParagraph("", self.style, self.lines[:count]), UrduParagraph("", self.style, self.lines[count:])]

    def draw(self):
        c = self.canv
        c.setFillColor(self.style.textColor)
        for i, line in enumerate(self.lines):
            x = self.width - self.measure(line)
            y = self.height - (i + 1) * self.style.leading + (self.style.leading - self.style.fontSize) / 2
            for font, text in self.runs(line):
                c.setFont(font, self.style.fontSize)
                c.drawString(x, y, text)
                x += pdfmetrics.stringWidth(text, font, self.style.fontSize)


PDF_STRINGS = {
    "en": {
        "title": "GharDoc AI — Waterproofing & Home Inspection Report",
        "report_id": "Report ID",
        "date": "Date",
        "city": "City",
        "photo_sec": "Uploaded Inspection Photograph",
        "diag_sec": "1. Problem Identification & Visible Observations",
        "issue": "Identified Problem",
        "severity": "Severity Level",
        "confidence": "AI Confidence",
        "urgency": "Urgency",
        "summary": "Summary",
        "observations": "Visible Observations (Directly Visible in Photo)",
        "causes_sec": "2. Possible Causes & Risks If Ignored",
        "causes": "Possible Causes",
        "risks": "Risks If Ignored",
        "repair_sec": "3. Recommended Repair Method & Step-by-Step Instructions",
        "method": "Recommended Repair Method",
        "steps": "Step-by-Step Instructions",
        "who": "Recommended Specialist",
        "products_sec": "4. Recommended Ultra Chemicals Products",
        "no_products": "No matching product recommendation available for this issue.",
        "calc_sec": "5. Product Quantity Calculation",
        "cost_sec": "6. Detailed Cost Breakdown",
        "safety_sec": "7. Safety Precautions",
        "questions_sec": "8. Follow-Up Questions",
        "disclaimer_title": "Professional Inspection Disclaimer",
        "disclaimer_body": (
            "This report is an AI-assisted visual estimate based on the uploaded photograph and user notes. "
            "A photograph cannot confirm hidden structural damage, internal plumbing faults, or concealed moisture paths. "
            "For severe cracks, recurring leakage, or structural concerns, always consult a qualified civil or structural engineer."
        ),
        "not_available": "Not available",
        "lbl_work": "Repair Work",
        "lbl_product": "Product Name",
        "lbl_area": "Surface Area",
        "lbl_coverage": "Documented Coverage",
        "lbl_qty": "Required Quantity",
        "lbl_packs": "Pack Size & Packs",
        "lbl_price": "Product Price",
        "lbl_mat_cost": "Material Cost",
        "lbl_lab_cost": "Labour / Job Cost (Verified)",
        "lbl_add_cost": "Additional Costs",
        "lbl_total": "Confirmed subtotal (incomplete estimate)",
        "unverified_note": "Note: Unverified rates and unpriced products are excluded from confirmed totals.",
        "sev": {"green": "Low Severity", "yellow": "Medium Severity", "red": "High Severity"},
        "issues": {
            "dampness": "Wall Dampness",
            "seepage": "Water Seepage",
            "roof_leakage": "Roof Leakage",
            "bathroom_leakage": "Bathroom Leakage",
            "hairline_crack": "Hairline Crack",
            "structural_crack": "Structural Crack",
            "water_cracks": "Water-Related Cracks",
            "plaster_peeling": "Peeling Paint / Plaster (Moisture)",
            "pipe_leak": "Pipe Leakage",
            "no_visible_issue": "No Visible Issue",
            "unclear": "Unclear — More Photos Needed",
        },
        "workers": {"plumber": "Plumber", "mason": "Mason / Waterproofing Technician", "painter": "Painter", "engineer": "Civil / Structural Engineer"},
    },
    "roman": {
        "title": "GharDoc AI — Waterproofing aur Ghar Muaina Report",
        "report_id": "Report ID",
        "date": "Tareekh",
        "city": "Shehar",
        "photo_sec": "Upload Ki Gayi Tasveer",
        "diag_sec": "1. Maslay Ki Shanakht aur Zahiri Mushahidat",
        "issue": "Maslay Ki Qism",
        "severity": "Shiddat Ka Darja",
        "confidence": "AI Aitemad",
        "urgency": "Fauri Zaroorat",
        "summary": "Khulasa",
        "observations": "Zahiri Mushahidat (Jo Tasveer Mein Nazar Aa Raha Hai)",
        "causes_sec": "2. Mumkina Wajuhaat aur Nazar-Andaz Karne Ke Khatraat",
        "causes": "Mumkina Wajuhaat",
        "risks": "Nazar-Andaz Karne Ke Khatraat",
        "repair_sec": "3. Tajweez Karda Marammat aur Marhala-Waar Hidayat",
        "method": "Marammat Ka Tareeqa",
        "steps": "Marhala-Waar Hidayat",
        "who": "Kis Mahir Ko Bulayein",
        "products_sec": "4. Tajweez Karda Ultra Chemicals Products",
        "no_products": "Is maslay ke liye koi munasib product tajweez dastiyab nahi.",
        "calc_sec": "5. Product Miqdar Ka Hisab",
        "cost_sec": "6. Tafseeli Kharch Ka Takhmina",
        "safety_sec": "7. Hifazati Ehtiyat",
        "questions_sec": "8. Mazeed Sawalat",
        "disclaimer_title": "Mahir Muaina Ki Wazaahat",
        "disclaimer_body": (
            "Ye report upload ki gayi tasveer aur sarif ki maloomat par mabni AI takhmina hai. "
            "Sirf tasveer se chhupa hua structural nuqsan ya androoni pipe ki kharabi yaqeen se sabit nahi ho sakti. "
            "Gehri daraaron ya bar-bar hone wali leakage ke liye hamesha qualified civil ya structural engineer se muaina karwayein."
        ),
        "not_available": "Dastiyab nahi",
        "lbl_work": "Marammat Ka Kaam",
        "lbl_product": "Product Ka Naam",
        "lbl_area": "Satah Ka Raqba",
        "lbl_coverage": "Catalogue Coverage",
        "lbl_qty": "Matlooba Miqdar",
        "lbl_packs": "Pack Size aur Tadaad",
        "lbl_price": "Product Ki Qeemat",
        "lbl_mat_cost": "Material Ka Kharch",
        "lbl_lab_cost": "Mazdoori / Kaam Ka Kharch (Tasdeeq Shuda)",
        "lbl_add_cost": "Izafi Kharch",
        "lbl_total": "Tasdeeq shuda juzvi raqam (na-mukammal andaza)",
        "unverified_note": "Note: Ghair-tasdeeq shuda rates aur baghair qeemat products kul takhmina mein shamil nahi hain.",
        "sev": {"green": "Kam Shiddat", "yellow": "Darmiyani Shiddat", "red": "Zyada Shiddat"},
        "issues": {
            "dampness": "Deewar Ki Seelan",
            "seepage": "Pani Ka Risao (Seepage)",
            "roof_leakage": "Chhat Ki Leakage",
            "bathroom_leakage": "Bathroom Ki Leakage",
            "hairline_crack": "Bareek Daraar",
            "structural_crack": "Structural Daraar",
            "water_cracks": "Pani Se Mutasira Daraarein",
            "plaster_peeling": "Nami Se Paint / Plaster Ukhadna",
            "pipe_leak": "Pipe Ki Leakage",
            "no_visible_issue": "Koi Zahiri Masla Nahi",
            "unclear": "Wazeh Nahi — Mazeed Tasveerein Darkar",
        },
        "workers": {"plumber": "Plumber", "mason": "Mistri / Waterproofing Mahir", "painter": "Painter", "engineer": "Civil / Structural Engineer"},
    },
    "ur": {
        "title": "گھر ڈاک اے آئی — واٹر پروفنگ اور معائنہ رپورٹ",
        "report_id": "رپورٹ نمبر",
        "date": "تاریخ",
        "city": "شہر",
        "photo_sec": "اپ لوڈ کردہ تصویر",
        "diag_sec": "1۔ مسئلے کی شناخت اور ظاہری مشاہدات",
        "issue": "مسئلے کی قسم",
        "severity": "شدت کا درجہ",
        "confidence": "اے آئی اعتماد",
        "urgency": "فوری ضرورت",
        "summary": "خلاصہ",
        "observations": "ظاہری مشاہدات (جو تصویر میں واضح نظر آ رہا ہے)",
        "causes_sec": "2۔ ممکنہ وجوہات اور نظر انداز کرنے کے خطرات",
        "causes": "ممکنہ وجوہات",
        "risks": "نظر انداز کرنے کے خطرات",
        "repair_sec": "3۔ تجویز کردہ مرمت اور مرحلہ وار ہدایات",
        "method": "مرمت کا طریقہ",
        "steps": "مرحلہ وار ہدایات",
        "who": "متعلقہ ماہر",
        "products_sec": "4۔ تجویز کردہ مصنوعات (Ultra Chemicals)",
        "no_products": "اس مسئلے کے لیے کوئی موزوں مصنوعات دستیاب نہیں۔",
        "calc_sec": "5۔ مصنوعات کی مقدار کا حساب",
        "cost_sec": "6۔ تفصیلی لاگت کا تخمینہ",
        "safety_sec": "7۔ حفاظتی احتیاطیں",
        "questions_sec": "8۔ مزید سوالات",
        "disclaimer_title": "پیشہ ورانہ معائنہ کی وضاحت",
        "disclaimer_body": (
            "یہ رپورٹ اپ لوڈ کی گئی تصویر اور صارف کی معلومات پر مبنی اے آئی تخمینہ ہے۔ "
            "صرف تصویر سے پوشیدہ تعمیراتی نقصان یا اندرونی پائپ کی خرابی کی حتمی تصدیق نہیں ہو سکتی۔ "
            "گہری دراڑوں یا بار بار لیکیج کی صورت میں ہمیشہ مستند سول یا اسٹرکچرل انجینئر سے معائنہ کروائیں۔"
        ),
        "not_available": "دستیاب نہیں",
        "lbl_work": "مرمت کا کام",
        "lbl_product": "پروڈکٹ کا نام",
        "lbl_area": "سطح کا رقبہ",
        "lbl_coverage": "مستند کوریج",
        "lbl_qty": "مطلوبہ مقدار",
        "lbl_packs": "پیک سائز اور تعداد",
        "lbl_price": "پروڈکٹ کی قیمت",
        "lbl_mat_cost": "میٹریل کی لاگت",
        "lbl_lab_cost": "مزدوری / کام کی لاگت (تصدیق شدہ)",
        "lbl_add_cost": "اضافی اخراجات",
        "lbl_total": "تصدیق شدہ جزوی رقم (نامکمل تخمینہ)",
        "unverified_note": "نوٹ: غیر تصدیق شدہ ریٹس اور بغیر قیمت مصنوعات کل تخمینہ میں شامل نہیں ہیں۔",
        "sev": {"green": "کم شدت", "yellow": "درمیانی شدت", "red": "زیادہ شدت"},
        "issues": {
            "dampness": "دیوار کی سیلن",
            "seepage": "پانی کا رساؤ",
            "roof_leakage": "چھت کی لیکیج",
            "bathroom_leakage": "باتھ روم کی لیکیج",
            "hairline_crack": "باریک دراڑ",
            "structural_crack": "اسٹرکچرل دراڑ",
            "water_cracks": "پانی سے متاثرہ دراڑیں",
            "plaster_peeling": "نمی سے پینٹ یا پلاسٹر اکھڑنا",
            "pipe_leak": "پائپ کی لیکیج",
            "no_visible_issue": "کوئی ظاہری مسئلہ نہیں",
            "unclear": "واضح نہیں — مزید تصاویر درکار ہیں",
        },
        "workers": {"plumber": "پلمبر", "mason": "مستری / واٹر پروفنگ ماہر", "painter": "پینٹر", "engineer": "سول / اسٹرکچرل انجینئر"},
    },
}


def generate_pdf_bytes(scan_record, lang="en", photo_bytes=None):
    """Generate a complete branded PDF report and return bytes."""
    _register_fonts()
    if lang not in PDF_STRINGS:
        lang = "en"
    L = PDF_STRINGS[lang]
    is_ur = lang == "ur"
    font_reg = "GDUrdu" if is_ur else "GDLatin"
    font_bold = "GDUrduBold" if is_ur else "GDLatinBold"
    align = TA_RIGHT if is_ur else TA_LEFT

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )

    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("GDTitle", parent=styles["Normal"], fontName=font_bold, fontSize=15, leading=22, textColor=colors.white, alignment=align)
    st_meta = ParagraphStyle("GDMeta", parent=styles["Normal"], fontName=font_reg, fontSize=9, leading=14, textColor=colors.HexColor("#EDE9FE"), alignment=align)
    st_h2 = ParagraphStyle("GDH2", parent=styles["Normal"], fontName=font_bold, fontSize=11.5, leading=17, textColor=BRAND_PRIMARY, spaceBefore=10, spaceAfter=4, alignment=align, keepWithNext=True)
    st_body = ParagraphStyle("GDBody", parent=styles["Normal"], fontName=font_reg, fontSize=9.5, leading=15, textColor=BRAND_DARK, alignment=align)
    st_bold = ParagraphStyle("GDBold", parent=styles["Normal"], fontName=font_bold, fontSize=9.5, leading=15, textColor=BRAND_DARK, alignment=align)
    st_small = ParagraphStyle("GDSmall", parent=styles["Normal"], fontName=font_reg, fontSize=8.5, leading=13, textColor=BRAND_MUTED, alignment=align)

    def P(text, style=st_body):
        return UrduParagraph(text, style) if is_ur else Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)

    story = []

    # Header banner with logo
    report_id = scan_record.get("report_id", "GD-REPORT")
    created_at = scan_record.get("created_at", "")
    city = scan_record.get("city", "Lahore")
    meta_line = f"{L['report_id']}: {report_id}   |   {L['date']}: {created_at}   |   {L['city']}: {city}"

    header_text = [P(L["title"], st_title), Spacer(1, 3), P(meta_line, st_meta)]
    if os.path.exists(LOGO_PATH):
        logo_img = RLImage(LOGO_PATH, width=16 * mm, height=16 * mm)
        hdr_row = [header_text, logo_img] if is_ur else [logo_img, header_text]
        col_w = [156 * mm, 22 * mm] if is_ur else [22 * mm, 156 * mm]
    else:
        hdr_row = [header_text]
        col_w = [178 * mm]

    hdr_tbl = Table([hdr_row], colWidths=col_w)
    hdr_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND_PRIMARY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 8))

    # Uploaded photograph
    if photo_bytes:
        story.append(P(L["photo_sec"], st_h2))
        try:
            img_rl = RLImage(io.BytesIO(photo_bytes), width=70 * mm, height=52 * mm, kind="proportional")
            img_tbl = Table([[img_rl]], colWidths=[178 * mm])
            img_tbl.setStyle(TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.5, BRAND_LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(img_tbl)
            story.append(Spacer(1, 6))
        except Exception:
            pass

    d = scan_record.get("d", {})
    level = scan_record.get("level", "yellow")
    issue_label = L["issues"].get(d.get("issue_type", "unclear"), d.get("issue_type", ""))
    sev_label = L["sev"].get(level, level)
    conf_pct = "%d%%" % int(round(float(d["confidence"]) * 100)) if d.get("confidence") is not None else L["not_available"]

    # 1. Diagnosis & visible observations
    story.append(P(L["diag_sec"], st_h2))
    kv_rows = [
        [P(L["issue"], st_bold), P(issue_label, st_body)],
        [P(L["severity"], st_bold), P(sev_label, st_bold)],
        [P(L["confidence"], st_bold), P(conf_pct, st_body)],
    ]
    if d.get("urgency"):
        kv_rows.append([P(L["urgency"], st_bold), P(d["urgency"], st_body)])
    if is_ur:
        kv_rows = [[r[1], r[0]] for r in kv_rows]
    kv_tbl = Table(kv_rows, colWidths=[122 * mm, 56 * mm] if is_ur else [56 * mm, 122 * mm])
    kv_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND_SOFT),
        ("GRID", (0, 0), (-1, -1), 0.5, BRAND_LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(kv_tbl)
    story.append(Spacer(1, 4))

    if d.get("reason"):
        story.append(P(L["summary"] + ":", st_bold))
        story.append(P(d["reason"], st_body))
    if d.get("visible_observations"):
        story.append(Spacer(1, 3))
        story.append(P(L["observations"] + ":", st_bold))
        for obs in d["visible_observations"]:
            story.append(P("• " + str(obs), st_body))

    # 2. Possible causes & risks
    story.append(P(L["causes_sec"], st_h2))
    if d.get("probable_causes"):
        story.append(P(L["causes"] + ":", st_bold))
        for c in d["probable_causes"]:
            story.append(P("• " + str(c), st_body))
    if d.get("risks_if_ignored"):
        story.append(Spacer(1, 3))
        story.append(P(L["risks"] + ":", st_bold))
        for r in d["risks_if_ignored"]:
            story.append(P("• " + str(r), st_body))

    # 3. Repair recommendations
    story.append(P(L["repair_sec"], st_h2))
    if d.get("repair_method"):
        story.append(P(L["method"] + ": " + str(d["repair_method"]), st_body))
    if d.get("recommended_fixes"):
        story.append(Spacer(1, 3))
        story.append(P(L["steps"] + ":", st_bold))
        for idx_s, step in enumerate(d["recommended_fixes"], 1):
            story.append(P(f"{idx_s}. {step}", st_body))
    worker_label = L["workers"].get(d.get("worker_type", "engineer"), d.get("worker_type", ""))
    story.append(Spacer(1, 3))
    story.append(P(f"{L['who']}: {worker_label}", st_bold))

    # 4. Recommended products
    story.append(P(L["products_sec"], st_h2))
    rec_prods = scan_record.get("recommended_products") or []
    if rec_prods:
        for rp in rec_prods:
            pages = ", ".join(str(p) for p in rp.get("pages", []))
            story.append(KeepTogether([P(f"• {rp.get('name', '')} (p. {pages}) — {rp.get('reason', '')}", st_body)]))
    else:
        story.append(P(L["no_products"], st_small))

    # 5 & 6. Quantity calculation & Detailed Cost Breakdown
    cost = scan_record.get("cost") or {}
    pcalc = localize_calc(cost["product_calc"], lang) if cost.get("product_calc") else None
    na = L["not_available"]

    story.append(P(L["calc_sec"], st_h2))
    work_names = ", ".join(e["kaam"] for e in (cost.get("verified_labour") or [])) or na
    prod_name = pcalc["product_name"] if pcalc else (rec_prods[0]["name"] if rec_prods else na)
    area_val = f"{int(cost.get('area_sqft', 0))} sq ft" if cost.get("area_sqft") else na
    cov_val = pcalc["coverage_text"] if pcalc else na
    if pcalc and pcalc.get("calculable"):
        qty_val = f"{pcalc['total_kg_min']} - {pcalc['total_kg_max']} kg"
        packs_val = f"{pcalc['packs_min']} - {pcalc['packs_max']} x {pcalc['pack_label']}"
        price_val = f"Rs {int(pcalc['unit_price_pkr']):,}" if pcalc.get("unit_price_pkr") else na
        mat_val = f"Rs {int(pcalc['material_cost_min']):,} - {int(pcalc['material_cost_max']):,}" if pcalc.get("material_cost_min") else na
    else:
        qty_val = na
        packs_val = na
        price_val = na
        mat_val = na

    lab_val = (
        f"Rs {int(cost['labour_total_min']):,} - {int(cost['labour_total_max']):,}"
        if cost.get("labour_total_min") is not None
        else na
    )
    tot_val = (
        f"Rs {int(cost['confirmed_total_min']):,} - {int(cost['confirmed_total_max']):,}"
        if cost.get("confirmed_total_min") is not None
        else na
    )

    cost_rows = [
        [P(L["lbl_work"], st_bold), P(work_names, st_body)],
        [P(L["lbl_product"], st_bold), P(prod_name, st_body)],
        [P(L["lbl_area"], st_bold), P(area_val, st_body)],
        [P(L["lbl_coverage"], st_bold), P(cov_val, st_body)],
        [P(L["lbl_qty"], st_bold), P(qty_val, st_body)],
        [P(L["lbl_packs"], st_bold), P(packs_val, st_body)],
        [P(L["lbl_price"], st_bold), P(price_val, st_body)],
        [P(L["lbl_mat_cost"], st_bold), P(mat_val, st_body)],
        [P(L["lbl_lab_cost"], st_bold), P(lab_val, st_body)],
        [P(L["lbl_add_cost"], st_bold), P(na, st_body)],
        [P(L["lbl_total"], st_bold), P(tot_val, st_bold)],
    ]
    if is_ur:
        cost_rows = [[r[1], r[0]] for r in cost_rows]
    # Quantity and cost remain separate sections; repeat a heading rather than orphan it.
    quantity_rows = cost_rows[1:6]
    quantity_tbl = Table(quantity_rows, colWidths=[116 * mm, 62 * mm] if is_ur else [62 * mm, 116 * mm])
    quantity_tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, BRAND_LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(quantity_tbl)
    story.append(P(L["cost_sec"], st_h2))
    cost_rows = [cost_rows[0]] + cost_rows[6:]
    cost_tbl = Table(cost_rows, colWidths=[116 * mm, 62 * mm] if is_ur else [62 * mm, 116 * mm])
    cost_tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, BRAND_LINE),
        ("BACKGROUND", (0, -1), (-1, -1), BRAND_SOFT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(cost_tbl)
    story.append(Spacer(1, 3))
    story.append(P(L["unverified_note"], st_small))
    for item in cost.get("unverified_labour", []):
        story.append(P(translate("rate_unverified", lang) + ": " + item["kaam"], st_small))
    for item in cost.get("missing_prices", []):
        story.append(P(translate("missing_price", lang) + ": " + item["kaam"], st_small))
    if not cost.get("is_complete", False):
        story.append(P(translate("incomplete_estimate", lang), st_small))
    if cost.get("missing_quantities"):
        story.append(P(translate("quantity_missing", lang), st_small))

    # 7. Safety precautions
    if d.get("safety_precautions"):
        story.append(P(L["safety_sec"], st_h2))
        for sp in d["safety_precautions"]:
            story.append(P("• " + str(sp), st_body))

    # 8. Follow-up questions
    if d.get("questions"):
        story.append(P(L["questions_sec"], st_h2))
        for q in d["questions"]:
            story.append(P("• " + str(q), st_body))

    # Disclaimer box
    story.append(Spacer(1, 8))
    disc_tbl = Table([[ [P(L["disclaimer_title"], st_bold), Spacer(1, 2), P(L["disclaimer_body"], st_small)] ]], colWidths=[178 * mm])
    disc_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF5E1")),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#D98A04")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(disc_tbl)

    doc.build(story)
    return buf.getvalue()
