"""PDF penawaran untuk pelanggan. Dibuat dari data tersimpan, tanpa harga pokok atau margin.

Memakai font bawaan PDF (Helvetica, Latin-1), jadi teks dibersihkan dulu dari karakter di luar Latin-1.
"""

from datetime import date

from fpdf import FPDF

BRAND = (6, 95, 70)
INK = (16, 35, 28)
MUTED = (100, 116, 112)
LINE = (226, 232, 230)
MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
          "Oktober", "November", "Desember")


def _t(text) -> str:
    text = str(text or "")
    for a, b in {"–": "-", "—": "-", "×": "x", "’": "'", "“": '"', "”": '"', "²": "2", "³": "3"}.items():
        text = text.replace(a, b)
    return text.encode("latin-1", "replace").decode("latin-1")


def rupiah(value: int) -> str:
    return "Rp" + f"{value:,}".replace(",", ".")


def pct(value) -> str:
    return f"{float(value):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def long_date(value: str | date | None) -> str:
    if not value:
        return "-"
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


class QuotePdf(FPDF):
    def __init__(self, quote: dict):
        super().__init__(format="A4")
        self.quote = quote
        self.set_auto_page_break(True, margin=22)
        self.set_margins(16, 16, 16)
        self.set_title(_t(f"Penawaran {quote['number']}"))
        self.set_author(_t(quote["company"]))
        self.set_creator("Tom Niaga")

    def header(self):
        # Tanda air: penawaran ini dibuat aplikasi portofolio, bukan dokumen dagang sungguhan.
        with self.local_context(fill_opacity=0.06, text_color=BRAND):
            self.set_font("Helvetica", "B", 90)
            with self.rotation(35, self.w / 2, self.h / 2):
                self.text(self.w / 2 - 82, self.h / 2 + 12, "SIMULASI")
        self.set_fill_color(*BRAND)
        self.rect(0, 0, self.w, 4, "F")

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 5, _t(f"{self.quote['company']} · {self.quote['number']} · dibuat dengan Tom Niaga (simulasi, "
                           "bukan dokumen dagang)"), align="L")
        self.cell(0, 5, f"{self.page_no()}/{{nb}}", align="R")


def render(quote: dict) -> bytes:
    """`quote` berbentuk seperti hasil workflow.public_quote."""
    pdf = QuotePdf(quote)
    pdf.alias_nb_pages()
    pdf.add_page()

    # Kop
    initials = "".join(w[0] for w in quote["company"].replace("PT ", "").replace("CV ", "").split()[:2]).upper()
    pdf.set_fill_color(*BRAND)
    pdf.rect(16, 14, 14, 14, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_xy(16, 14)
    pdf.cell(14, 14, _t(initials or "TN"), align="C")
    pdf.set_xy(34, 14)
    pdf.set_text_color(*INK)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(100, 7, _t(quote["company"]))
    pdf.set_xy(34, 21)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.cell(100, 6, "Distributor")

    pdf.set_xy(120, 13)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*BRAND)
    pdf.cell(74, 8, "PENAWARAN HARGA", align="R")
    pdf.set_xy(120, 21)
    pdf.set_font("Courier", "B", 11)
    pdf.set_text_color(*INK)
    pdf.cell(74, 6, _t(quote["number"]), align="R")

    # Info
    pdf.set_y(36)
    pdf.set_draw_color(*LINE)
    pdf.line(16, 34, 194, 34)
    info = [
        ("Kepada", quote["customer"]["name"] + (f", {quote['customer']['city']}" if quote["customer"].get("city") else "")),
        ("Tanggal", long_date(quote.get("approved_at"))),
        ("Berlaku sampai", long_date(quote["valid_until"])),
        ("Sales", f"{quote['sales']['name']} ({quote['sales']['email']})"),
    ]
    for label, value in info:
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(*MUTED)
        pdf.cell(32, 6, _t(label))
        pdf.set_font("Helvetica", "B" if label == "Kepada" else "", 10)
        pdf.set_text_color(*INK)
        pdf.cell(0, 6, _t(value), new_x="LMARGIN", new_y="NEXT")
    if quote["status"] == "expired":
        pdf.ln(2)
        pdf.set_text_color(185, 28, 28)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 6, "Penawaran ini sudah melewati masa berlaku.", new_x="LMARGIN", new_y="NEXT")

    # Tabel
    pdf.ln(5)
    widths = (8, 70, 24, 26, 18, 32)
    heads = ("No", "Produk", "Jumlah", "Harga dasar", "Diskon", "Subtotal")
    aligns = ("C", "L", "R", "R", "R", "R")
    pdf.set_fill_color(240, 245, 243)
    pdf.set_text_color(*MUTED)
    pdf.set_font("Helvetica", "B", 8.5)
    for w, h, a in zip(widths, heads, aligns):
        pdf.cell(w, 8, h, align=a, fill=True)
    pdf.ln(8)
    for i, line in enumerate(quote["lines"], start=1):
        discount = []
        if line["tier_discount_pct"]:
            discount.append(f"{pct(line['tier_discount_pct'])}%")
        if line["extra_discount_pct"]:
            discount.append(f"+{pct(line['extra_discount_pct'])}%")
        if pdf.will_page_break(13):
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_text_color(*INK)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(widths[0], 6, str(i), align="C")
        x = pdf.get_x()
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(widths[1], 6, _t(pdf_fit(pdf, line["name"], widths[1])))
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(widths[2], 6, _t(f"{line['qty']:,} {line['unit']}".replace(",", ".")), align="R")
        pdf.cell(widths[3], 6, rupiah(line["base_price"]), align="R")
        pdf.cell(widths[4], 6, " ".join(discount) or "-", align="R")
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(widths[5], 6, rupiah(line["line_total"]), align="R")
        pdf.set_xy(x, y + 5.5)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_text_color(*MUTED)
        detail = line["sku"] + (f" · {line['unit_content']}" if line["unit_content"] else "")
        detail += f" · harga satuan {rupiah(line['unit_price'])}"
        if line["tier_name"]:
            detail += f" ({line['tier_name']})"
        pdf.cell(sum(widths[1:]), 5, _t(detail))
        pdf.set_xy(16, y + 12)
        pdf.set_draw_color(*LINE)
        pdf.line(16, y + 12, 194, y + 12)
        pdf.set_y(y + 13)

    # Total
    pdf.ln(2)
    for label, value, bold in (("Harga dasar", rupiah(quote["gross_total"]), False),
                               ("Potongan", "-" + rupiah(quote["discount_total"]), False),
                               ("Total", rupiah(quote["total"]), True)):
        pdf.set_x(120)
        pdf.set_font("Helvetica", "B" if bold else "", 12 if bold else 9.5)
        pdf.set_text_color(*(INK if bold else MUTED))
        pdf.cell(40, 7 if bold else 6, label)
        pdf.set_text_color(*(BRAND if bold else INK))
        pdf.cell(34, 7 if bold else 6, value, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(120)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*MUTED)
    pdf.cell(74, 5, "Harga belum termasuk PPN dan ongkos kirim.", align="R", new_x="LMARGIN", new_y="NEXT")

    if quote.get("note"):
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(*INK)
        pdf.cell(0, 6, "Catatan", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(0, 5, _t(quote["note"]))
    return bytes(pdf.output())


def pdf_fit(pdf: FPDF, text: str, width: float) -> str:
    """Potong teks dengan elipsis supaya muat di satu sel."""
    text = _t(text)
    if pdf.get_string_width(text) <= width - 2:
        return text
    while text and pdf.get_string_width(text + "...") > width - 2:
        text = text[:-1]
    return text + "..."
