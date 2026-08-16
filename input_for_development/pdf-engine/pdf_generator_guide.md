# Universal ReportLab PDF Generator Guide & AI Agent Reference

This guide provides a universal, modular Python boilerplate (`PDFEngine`) using `reportlab` to generate **any** type of PDF document (Business Reports, User Manuals, Invoices, Datasheets, Research Papers, Certificates, etc.).

---

## 🚀 Why Use This Boilerplate?

Standard ReportLab scripts are often rigid, single-purpose, or fail to calculate dynamic total page numbers. 

### Key Capabilities:
1. **Dynamic Two-Pass Page Counter (`NumberedCanvas`)**: Automatically renders running headers and dynamic footers ("Page X of Y") without hardcoding page numbers.
2. **Design Themes System (`THEMES`)**: Pre-built professional color palettes (`modern_blue`, `teal_corporate`, `minimal_dark`).
3. **Modular Building Blocks**:
   - `add_cover_page(title, subtitle, author, organization, version)`
   - `add_heading(text, level=1)`
   - `add_paragraph(text)`
   - `add_callout(title, body, kind='info'|'warning'|'success')`
   - `add_kpi_cards([("Value", "Label"), ...])`
   - `add_table(headers, rows, col_widths)`
   - `add_list(items, numbered=False)`
   - `add_spacer(height_inches)`
   - `add_page_break()`

---

## 📦 File Location

- **Boilerplate Code**: [pdf_generator_template.py](file:///C:/Users/Jerin/Downloads/pdf_generator_template.py)

---

## 🛠️ How an AI Agent / Developer Uses `PDFEngine`

```python
from pdf_generator_template import PDFEngine

# 1. Initialize Engine
pdf = PDFEngine(
    filename="Project_Proposal.pdf",
    theme_name="modern_blue",   # 'modern_blue', 'teal_corporate', 'minimal_dark'
    has_cover=True,
    header_text="Project Proposal 2026",
    footer_text="Confidential | Prepared for Client"
)

# 2. Add Cover Page (Optional)
pdf.add_cover_page(
    title="AI Agent Automation Proposal",
    subtitle="Enterprise Workflow Optimization",
    author="Lead AI Engineer",
    organization="Acme Systems Inc.",
    version="v1.0"
)

# 3. Add Content
pdf.add_heading("1. Executive Summary", level=1)
pdf.add_paragraph("This proposal outlines the deployment of AI subagents for enterprise automation.")

# KPI Stat Cards
pdf.add_kpi_cards([
    ("85%", "Efficiency Boost"),
    ("< 2s", "Response Latency"),
    ("99.9%", "Uptime SLA")
])

# Callout Alert Box
pdf.add_callout(
    title="Implementation Prerequisite",
    body="Ensure Python 3.10+ and ReportLab are installed on server instances.",
    kind="info"  # 'info', 'warning', 'success'
)

# Tables
headers = ["Phase", "Deliverables", "Duration", "Cost"]
rows = [
    ["Phase 1", "Requirements & Architecture", "2 weeks", "$5,000"],
    ["Phase 2", "Subagent Development & Integration", "4 weeks", "$12,000"],
    ["Phase 3", "Deployment & Verification", "1 week", "$3,000"]
]
pdf.add_table(headers, rows)

# Bullet / Numbered Lists
pdf.add_heading("2. Core Features", level=1)
pdf.add_list([
    "Automated background processing",
    "Self-correcting verification loops",
    "Multi-format PDF and data export"
], numbered=False)

# 4. Build Document
pdf.build()
```

---

## 📊 Presets Supported

| Document Type | Has Cover Page | Primary Preset |
| :--- | :--- | :--- |
| **Business / Executive Report** | Yes | `theme_name="modern_blue"` |
| **Commercial Invoice / Receipt** | No | `theme_name="teal_corporate"` |
| **User Manual / Technical Guide** | Yes | `theme_name="modern_blue"` |
| **Minimal Data Sheet / Summary** | No | `theme_name="minimal_dark"` |

---

## 💡 Best Practices for AI Agents Generating PDFs

1. **Cell Wrapping**: Always wrap table cell strings in ReportLab `Paragraph` flowables (done automatically inside `pdf.add_table()`) to prevent text clipping.
2. **Page Budgeting**: Set `keepWithNext=True` on headings to avoid orphan headings at the bottom of pages.
3. **Table Widths**: Total column widths for standard Letter page with 0.75" margins should equal `7.0 inches` (480 points).
