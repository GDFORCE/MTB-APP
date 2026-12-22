"""The PDF and Excel files behind Me > Reports: plain headings, wrapped text, and what the report covers at the top."""
import html
import io
from typing import List, Tuple

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
NAVY, LINE, BAND = '#0D2A4F', '#DDE3EA', '#F4F6F9'
EMPTY = 'Nothing to show for these trials and dates.'


def _latin(text: str) -> bool:
    try:
        text.encode('cp1252')
        return True
    except UnicodeEncodeError:
        return False


def _picture(text: str, width: float, size: float):
    """Text the PDF's own fonts lack (Hindi, Telugu, Tamil, ...), drawn with MuPDF's fonts."""
    import fitz
    from reportlab.platypus import Image

    with fitz.open() as doc:
        page = doc.new_page(width=width, height=400)
        spare, _scale = page.insert_htmlbox(page.rect, f'<div style="font-size:{size}pt">{html.escape(text)}</div>')
        height = max(size * 1.4, 400 - spare)
        png = page.get_pixmap(dpi=200, clip=fitz.Rect(0, 0, width, height)).tobytes('png')
    return Image(io.BytesIO(png), width=width, height=height)


def _pdf(title: str, details: List[str], headers: List[str], rows: List[list], widths: List[float]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    cell = ParagraphStyle('cell', fontName='Helvetica', fontSize=9, leading=12)
    head = ParagraphStyle('head', parent=cell, fontName='Helvetica-Bold', textColor=colors.white)
    small = ParagraphStyle('small', parent=cell, textColor=colors.HexColor('#556275'), leading=14)
    big = ParagraphStyle('big', parent=cell, fontName='Helvetica-Bold', fontSize=18, leading=24)
    page_width = landscape(A4)[0] - 24 * mm
    columns = [page_width * w / sum(widths) for w in widths]

    def text(value, style, width):
        value = '' if value is None else str(value)
        return Paragraph(html.escape(value), style) if _latin(value) else _picture(value, width, style.fontSize)

    def footer(canvas, document):
        canvas.setFont('Helvetica', 8)
        canvas.setFillColor(colors.HexColor('#556275'))
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 7 * mm, f'Page {document.page}')

    table = Table([[Paragraph(h, head) for h in headers]]
                  + [[text(v, cell, w - 12) for v, w in zip(row, columns)] for row in rows],
                  repeatRows=1, colWidths=columns)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(NAVY)),
        ('LINEBELOW', (0, 0), (-1, -1), 0.5, colors.HexColor(LINE)),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor(BAND)]),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                      topMargin=12 * mm, bottomMargin=14 * mm, title=title).build(
        [Paragraph(title, big), *[text(line, small, page_width) for line in details], Spacer(1, 5 * mm), table,
         *([] if rows else [Spacer(1, 4 * mm), Paragraph(EMPTY, small)])],
        onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def _excel(title: str, details: List[str], headers: List[str], rows: List[list]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    book = Workbook()
    sheet = book.active
    sheet.title = 'Report'
    about = book.create_sheet('About')
    for target, lines in ((sheet, [headers, *rows]), (about, [[title], *[[line] for line in details]])):
        for r, line in enumerate(lines, 1):
            for c, value in enumerate(line, 1):
                cell = target.cell(r, c, '' if value is None else value)
                if isinstance(value, str):
                    cell.data_type = 's'      # a name starting with "=" is text, never a formula
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor=NAVY[1:])
    about['A1'].font = Font(bold=True)
    about.column_dimensions['A'].width = 80
    sheet.freeze_panes = 'A2'
    for column in sheet.columns:
        longest = max(len(str(cell.value or '')) for cell in column)
        sheet.column_dimensions[column[0].column_letter].width = min(max(longest + 2, 12), 60)
        for cell in column[1:]:
            cell.alignment = Alignment(wrap_text=True, vertical='top')
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def build(fmt: str, title: str, details: List[str], headers: List[str], rows: List[list],
          widths: List[float]) -> Tuple[bytes, str, str]:
    if fmt == 'xlsx':
        return _excel(title, details, headers, rows), XLSX, 'xlsx'
    return _pdf(title, details, headers, rows, widths), 'application/pdf', 'pdf'
