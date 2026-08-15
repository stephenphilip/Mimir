"""
===============================================================================
UNIVERSAL REPORTLAB PDF GENERATOR BOILERPLATE
===============================================================================
A reusable, production-ready Python template for generating any type of PDF
(Business Reports, User Manuals, Invoices, Technical Sheets, Proposals, etc.).

Key Features:
1. Two-pass NumberedCanvas: Computes exact total pages ("Page X of Y").
2. Reusable Design System / Themes: Modern palettes (Blue, Dark, Teal, Minimal).
3. Dynamic Components: Cover pages, KPI Stat Cards, Callout boxes, Tables, Lists.
4. Flexible Layout Engine: Simple API to assemble any document flow.
===============================================================================
"""

import os
import sys
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT, TA_JUSTIFY
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle,
    ListFlowable, ListItem, HRFlowable, KeepTogether
)

# ---------------------------------------------------------------------------
# 1. COLOR THEMES & DESIGN SYSTEM
# ---------------------------------------------------------------------------
THEMES = {
    "modern_blue": {
        "primary": colors.HexColor("#1F4E79"),
        "secondary": colors.HexColor("#2E75B6"),
        "accent": colors.HexColor("#5B9BD5"),
        "dark": colors.HexColor("#262626"),
        "light_bg": colors.HexColor("#F2F5F9"),
        "note_bg": colors.HexColor("#E7F1FA"),
        "note_border": colors.HexColor("#1F4E79"),
        "warn_bg": colors.HexColor("#FCEBEA"),
        "warn_border": colors.HexColor("#C0392B"),
        "success_bg": colors.HexColor("#EAF2E8"),
        "success_border": colors.HexColor("#27AE60"),
        "grid_line": colors.HexColor("#D9D9D9")
    },
    "teal_corporate": {
        "primary": colors.HexColor("#005F73"),
        "secondary": colors.HexColor("#0A9396"),
        "accent": colors.HexColor("#94D2BD"),
        "dark": colors.HexColor("#1D2D44"),
        "light_bg": colors.HexColor("#F4F7F6"),
        "note_bg": colors.HexColor("#E0F2F1"),
        "note_border": colors.HexColor("#005F73"),
        "warn_bg": colors.HexColor("#FFEBEE"),
        "warn_border": colors.HexColor("#D32F2F"),
        "success_bg": colors.HexColor("#E8F5E9"),
        "success_border": colors.HexColor("#388E3C"),
        "grid_line": colors.HexColor("#E0E0E0")
    },
    "minimal_dark": {
        "primary": colors.HexColor("#1A1A1A"),
        "secondary": colors.HexColor("#4A4A4A"),
        "accent": colors.HexColor("#7F7F7F"),
        "dark": colors.HexColor("#111111"),
        "light_bg": colors.HexColor("#F8F9FA"),
        "note_bg": colors.HexColor("#F1F3F5"),
        "note_border": colors.HexColor("#495057"),
        "warn_bg": colors.HexColor("#FFF5F5"),
        "warn_border": colors.HexColor("#E03131"),
        "success_bg": colors.HexColor("#F4FCE3"),
        "success_border": colors.HexColor("#37B24D"),
        "grid_line": colors.HexColor("#E9ECEF")
    }
}


# ---------------------------------------------------------------------------
# 2. TWO-PASS CANVAS FOR "PAGE X OF Y" + HEADERS & FOOTERS
# ---------------------------------------------------------------------------
class NumberedCanvas(canvas.Canvas):
    """
    Two-pass canvas to dynamically compute total page count and render
    professional headers & footers on every page.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        doc_info = getattr(self, "_doc_info", {})
        title = doc_info.get("title", "Document")
        header_text = doc_info.get("header_text", title)
        footer_text = doc_info.get("footer_text", "Confidential")
        theme = doc_info.get("theme", THEMES["modern_blue"])
        has_cover = doc_info.get("has_cover", True)

        page_w, page_h = letter
        margin = 0.75 * inch

        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(theme["dark"])
        self.setStrokeColor(theme["primary"])
        self.setLineWidth(0.75)

        # Header (Skip on Cover Page if present)
        if not has_cover or self._pageNumber > 1:
            self.line(margin, page_h - 0.6 * inch, page_w - margin, page_h - 0.6 * inch)
            self.drawString(margin, page_h - 0.5 * inch, str(header_text))
            self.drawRightString(page_w - margin, page_h - 0.5 * inch, f"Date: 2026")

        # Footer (On all pages)
        self.setStrokeColor(theme["grid_line"])
        self.line(margin, 0.65 * inch, page_w - margin, 0.65 * inch)
        self.drawString(margin, 0.45 * inch, str(footer_text))
        
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(page_w - margin, 0.45 * inch, page_str)

        self.restoreState()


# ---------------------------------------------------------------------------
# 3. UNIVERSAL PDF DOCUMENT ENGINE
# ---------------------------------------------------------------------------
class PDFEngine:
    def __init__(self, filename="output.pdf", theme_name="teal_corporate", has_cover=True,
                 header_text="", footer_text="Generated Document"):
        self.filename = filename
        self.theme = THEMES.get(theme_name, THEMES["modern_blue"])
        self.has_cover = has_cover
        self.header_text = header_text
        self.footer_text = footer_text
        self.story = []
        
        # Setup Document Template
        self.doc = SimpleDocTemplate(
            self.filename,
            pagesize=letter,
            topMargin=0.85 * inch,
            bottomMargin=0.85 * inch,
            leftMargin=0.75 * inch,
            rightMargin=0.75 * inch
        )
        
        # Init Stylesheet
        self._init_styles()

    def _init_styles(self):
        self.styles = getSampleStyleSheet()
        
        # Modify default styles or add custom ones
        self.styles.add(ParagraphStyle(
            name="DocTitle", fontName="Helvetica-Bold", fontSize=28,
            leading=34, textColor=self.theme["primary"], alignment=TA_CENTER, spaceAfter=8
        ))
        self.styles.add(ParagraphStyle(
            name="DocSubtitle", fontName="Helvetica", fontSize=14,
            leading=18, textColor=self.theme["secondary"], alignment=TA_CENTER, spaceAfter=12
        ))
        self.styles.add(ParagraphStyle(
            name="MetaText", fontName="Helvetica", fontSize=10,
            leading=14, textColor=self.theme["dark"], alignment=TA_CENTER
        ))
        self.styles.add(ParagraphStyle(
            name="Heading1_Custom", fontName="Helvetica-Bold", fontSize=18,
            leading=22, textColor=self.theme["primary"], spaceBefore=14, spaceAfter=8, keepWithNext=True
        ))
        self.styles.add(ParagraphStyle(
            name="Heading2_Custom", fontName="Helvetica-Bold", fontSize=13,
            leading=16, textColor=self.theme["secondary"], spaceBefore=10, spaceAfter=6, keepWithNext=True
        ))
        self.styles.add(ParagraphStyle(
            name="Body_Custom", fontName="Helvetica", fontSize=10,
            leading=14.5, textColor=colors.black, spaceAfter=6, alignment=TA_LEFT
        ))
        self.styles.add(ParagraphStyle(
            name="CalloutTitle", fontName="Helvetica-Bold", fontSize=10,
            leading=13, spaceAfter=2
        ))
        self.styles.add(ParagraphStyle(
            name="CalloutBody", fontName="Helvetica", fontSize=9.5,
            leading=13.5, textColor=colors.black
        ))
        self.styles.add(ParagraphStyle(
            name="TableHeader", fontName="Helvetica-Bold", fontSize=9.5,
            leading=12, textColor=colors.white, alignment=TA_LEFT
        ))
        self.styles.add(ParagraphStyle(
            name="TableCell", fontName="Helvetica", fontSize=9,
            leading=12, textColor=colors.black, alignment=TA_LEFT
        ))
        self.styles.add(ParagraphStyle(
            name="StatNumber", fontName="Helvetica-Bold", fontSize=22,
            leading=26, textColor=self.theme["primary"], alignment=TA_CENTER
        ))
        self.styles.add(ParagraphStyle(
            name="StatLabel", fontName="Helvetica", fontSize=9,
            leading=11, textColor=self.theme["dark"], alignment=TA_CENTER
        ))

    # --- COMPONENT BUILDERS ---

    def add_cover_page(self, title, subtitle="", author="", organization="", version=""):
        """Generate a sleek, modern cover page."""
        self.story.append(Spacer(1, 1.8 * inch))
        self.story.append(Paragraph(title, self.styles["DocTitle"]))
        
        if subtitle:
            self.story.append(Paragraph(subtitle, self.styles["DocSubtitle"]))
            
        self.story.append(Spacer(1, 0.3 * inch))
        self.story.append(HRFlowable(width="35%", thickness=2, color=self.theme["primary"], hAlign="CENTER"))
        self.story.append(Spacer(1, 0.4 * inch))
        
        if author:
            self.story.append(Paragraph(f"<b>Prepared By:</b> {author}", self.styles["MetaText"]))
        if organization:
            self.story.append(Paragraph(f"<b>Organization:</b> {organization}", self.styles["MetaText"]))
        if version:
            self.story.append(Paragraph(f"<b>Version:</b> {version}", self.styles["MetaText"]))
            
        self.story.append(PageBreak())

    def add_heading(self, text, level=1):
        style_name = "Heading1_Custom" if level == 1 else "Heading2_Custom"
        self.story.append(Paragraph(text, self.styles[style_name]))

    def add_paragraph(self, text):
        self.story.append(Paragraph(text, self.styles["Body_Custom"]))

    def add_callout(self, title, body, kind="info"):
        """Add a callout box (kind: 'info', 'warning', 'success')."""
        bg = self.theme["note_bg"]
        border = self.theme["note_border"]
        prefix = "NOTE"

        if kind == "warning":
            bg = self.theme["warn_bg"]
            border = self.theme["warn_border"]
            prefix = "WARNING"
        elif kind == "success":
            bg = self.theme["success_bg"]
            border = self.theme["success_border"]
            prefix = "SUCCESS"

        content = [
            Paragraph(f'<font color="{border.hexval()}"><b>{prefix}: {title}</b></font>', self.styles["CalloutTitle"]),
            Paragraph(body, self.styles["CalloutBody"]),
        ]
        
        box = Table([[content]], colWidths=[7.0 * inch])
        box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), bg),
            ("LINELEFT", (0, 0), (-1, -1), 3.5, border),
            ("BOX", (0, 0), (-1, -1), 0.5, self.theme["grid_line"]),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ]))
        self.story.append(box)
        self.story.append(Spacer(1, 6))

    def add_kpi_cards(self, kpi_list):
        """
        Add a row of KPI stat cards.
        kpi_list format: [("Value", "Label"), ("$124,000", "Total Revenue"), ...]
        """
        num_cards = len(kpi_list)
        col_w = (7.0 * inch) / num_cards
        
        card_cells = []
        for val, label in kpi_list:
            cell_content = [
                Paragraph(str(val), self.styles["StatNumber"]),
                Spacer(1, 2),
                Paragraph(str(label), self.styles["StatLabel"])
            ]
            card_cells.append(cell_content)
            
        t = Table([card_cells], colWidths=[col_w] * num_cards)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), self.theme["light_bg"]),
            ("BOX", (0, 0), (-1, -1), 0.5, self.theme["grid_line"]),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, self.theme["grid_line"]),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        self.story.append(t)
        self.story.append(Spacer(1, 8))

    def add_table(self, headers, rows, col_widths=None):
        """Add a cleanly styled data table with auto-wrapped text cells."""
        table_data = []
        
        # Headers
        header_row = [Paragraph(str(h), self.styles["TableHeader"]) for h in headers]
        table_data.append(header_row)
        
        # Data Rows
        for r in rows:
            table_data.append([Paragraph(str(cell), self.styles["TableCell"]) for cell in r])

        if col_widths is None:
            col_widths = [7.0 * inch / len(headers)] * len(headers)

        t = Table(table_data, colWidths=col_widths)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), self.theme["primary"]),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, self.theme["light_bg"]]),
            ("GRID", (0, 0), (-1, -1), 0.5, self.theme["grid_line"]),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ]))
        self.story.append(t)
        self.story.append(Spacer(1, 8))

    def add_list(self, items, numbered=False):
        """Add a bulleted or numbered list."""
        list_items = [ListItem(Paragraph(str(i), self.styles["Body_Custom"]), spaceAfter=3) for i in items]
        bullet_type = "1" if numbered else "bullet"
        lf = ListFlowable(
            list_items, bulletType=bullet_type, leftIndent=15,
            bulletFontName="Helvetica-Bold", bulletColor=self.theme["primary"]
        )
        self.story.append(lf)
        self.story.append(Spacer(1, 6))

    def add_spacer(self, height_inches=0.15):
        self.story.append(Spacer(1, height_inches * inch))

    def add_page_break(self):
        self.story.append(PageBreak())

    def build(self):
        """Compile and build the final PDF."""
        # Attach doc info for canvas callback
        def make_canvas(*args, **kwargs):
            c = NumberedCanvas(*args, **kwargs)
            c._doc_info = {
                "title": self.header_text or "PDF Document",
                "header_text": self.header_text,
                "footer_text": self.footer_text,
                "theme": self.theme,
                "has_cover": self.has_cover
            }
            return c

        self.doc.build(self.story, canvasmaker=make_canvas)
        print(f"[SUCCESS] Generated PDF: {os.path.abspath(self.filename)}")


# ---------------------------------------------------------------------------
# 4. SAMPLE PRESETS / DEMONSTRATIONS
# ---------------------------------------------------------------------------
def generate_sample_report():
    """Example 1: Executive Business Report"""
    pdf = PDFEngine(
        filename="Executive_Report.pdf",
        theme_name="modern_blue",
        has_cover=True,
        header_text="Q3 Financial & Operational Report",
        footer_text="Company Confidential | AI Generated"
    )
    
    # Cover
    pdf.add_cover_page(
        title="Q3 Executive Performance Report",
        subtitle="Quarterly Growth, Revenue & Operations Overview",
        author="Analytics AI Subagent",
        organization="Acme Corporation",
        version="v2.4 | August 2026"
    )
    
    # Section 1: Executive Summary & KPIs
    pdf.add_heading("1. Executive Summary", level=1)
    pdf.add_paragraph(
        "This report provides a comprehensive summary of operational performance during Q3. "
        "Key highlights include a 24% increase in recurring revenue and successful expansion into "
        "new regional markets."
    )
    
    pdf.add_kpi_cards([
        ("$4.2M", "Quarterly Revenue"),
        ("+24.8%", "YoY Growth"),
        ("98.4%", "Customer Retention"),
        ("1,420", "New Enterprise Clients")
    ])
    
    pdf.add_callout(
        title="Record Operational Metric",
        body="Q3 achieved the highest customer satisfaction score (CSAT: 4.9/5) in company history.",
        kind="success"
    )
    
    # Section 2: Regional Performance Table
    pdf.add_heading("2. Financial Breakdown", level=1)
    pdf.add_paragraph("Revenue contribution categorized by geographical region:")
    
    headers = ["Region", "Target Revenue", "Actual Revenue", "Variance (%)", "Status"]
    rows = [
        ["North America", "$2,000,000", "$2,250,000", "+12.5%", "Exceeded"],
        ["Europe / UK", "$1,200,000", "$1,180,000", "-1.6%", "On Track"],
        ["Asia Pacific", "$800,000", "$970,000", "+21.25%", "Exceeded"],
        ["Latin America", "$300,000", "$315,000", "+5.0%", "Exceeded"]
    ]
    pdf.add_table(headers, rows, col_widths=[1.5*inch, 1.4*inch, 1.4*inch, 1.2*inch, 1.5*inch])
    
    # Section 3: Recommendations
    pdf.add_heading("3. Key Strategic Takeaways", level=1)
    pdf.add_list([
        "Accelerate sales hiring in Asia Pacific to capture expanding demand.",
        "Optimize cloud infrastructure costs to improve gross margins by 3-5%.",
        "Launch the automated client onboarding workflow before Q4 starts."
    ], numbered=True)
    
    pdf.add_callout(
        title="Resource Constraint Warning",
        body="Server capacity is operating at 82% peak load. Infrastructure upgrade is recommended before Q4 sales surge.",
        kind="warning"
    )
    
    pdf.build()


def generate_sample_invoice():
    """Example 2: Commercial Invoice"""
    pdf = PDFEngine(
        filename="Sample_Invoice.pdf",
        theme_name="teal_corporate",
        has_cover=False,  # Single/Multi-page invoice without cover page
        header_text="INVOICE #INV-2026-0891",
        footer_text="Thank you for your business!"
    )
    
    pdf.add_heading("INVOICE", level=1)
    pdf.add_paragraph("<b>Billed To:</b> Globex Corporation<br/><b>Invoice Date:</b> August 15, 2026<br/><b>Due Date:</b> September 15, 2026")
    
    pdf.add_spacer(0.1)
    headers = ["Item Description", "Qty", "Unit Price", "Total Amount"]
    rows = [
        ["Custom Software Architecture & Design", "1", "$4,500.00", "$4,500.00"],
        ["Cloud Infrastructure Setup & Security Audit", "1", "$2,200.00", "$2,200.00"],
        ["Monthly AI Subagent Integration Maintenance", "3", "$650.00", "$1,950.00"],
        ["<b>Total Amount Due:</b>", "", "", "<b>$8,650.00</b>"]
    ]
    pdf.add_table(headers, rows, col_widths=[3.5*inch, 0.8*inch, 1.3*inch, 1.4*inch])
    
    pdf.add_callout(
        title="Payment Terms",
        body="Please remit payment via wire transfer within 30 days. Accounts past due are subject to 1.5% monthly fee.",
        kind="info"
    )
    
    pdf.build()


if __name__ == "__main__":
    print("Generating sample PDFs using Universal PDF Boilerplate...")
    generate_sample_report()
    generate_sample_invoice()
    print("[OK] All sample PDFs generated successfully!")
