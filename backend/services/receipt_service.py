from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Flowable
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.graphics import renderPDF
from datetime import datetime
from html import escape
import os
import secrets

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class QRCodeFlowable(Flowable):
    """Render a QR code directly with ReportLab, without image libraries."""

    def __init__(self, value: str, size: int = 100):
        super().__init__()
        widget = QrCodeWidget(value)
        x1, y1, x2, y2 = widget.getBounds()
        width, height = x2 - x1, y2 - y1
        self.width = size
        self.height = size
        self.drawing = Drawing(
            size,
            size,
            transform=[size / width, 0, 0, size / height, -x1 * size / width, -y1 * size / height],
        )
        self.drawing.add(widget)

    def draw(self):
        renderPDF.draw(self.drawing, self.canv, 0, 0)


def generate_receipt_number(donation):
    year = datetime.now().year
    fin_year = f"{year}-{str(year + 1)[-2:]}"
    serial = str(donation.id).zfill(6)
    return f"SKUMT/{fin_year}/DEOS/{serial}"


def generate_receipt(donation, db):
    """Create a PDF receipt whose public URL contains a random access token."""
    receipt_no = donation.receipt_no or generate_receipt_number(donation)
    token = donation.receipt_token or secrets.token_urlsafe(32)
    donation.receipt_no = receipt_no
    donation.receipt_token = token
    db.commit()

    file_name = f"receipt_{donation.id}_{token}.pdf"
    receipts_dir = os.path.join(BACKEND_DIR, "receipts")
    os.makedirs(receipts_dir, exist_ok=True)
    file_path = os.path.join(receipts_dir, file_name)

    doc = SimpleDocTemplate(file_path)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph(
        "<b>SHRI KRISHNA UDHAV MEMORIAL TRUST</b><br/>"
        "Registered u/s 12A & Approved u/s 80G of Income Tax Act",
        styles["Title"],
    ))
    elements.append(Spacer(1, 10))
    elements.append(Paragraph(
        "<b>PAN:</b> AABTS1234C &nbsp;&nbsp; "
        "<b>80G Reg No:</b> SKT/80G/UP/2019/001<br/>"
        "<b>Donation Eligible for Tax Exemption under Section 80G</b>",
        styles["Normal"],
    ))
    elements.append(Spacer(1, 15))

    details = [
        ["Receipt No", escape(str(receipt_no))],
        ["Date", datetime.now().strftime("%d-%m-%Y")],
        ["Transaction ID", escape(str(donation.transaction_id or ""))],
        ["Payment Status", escape(str(donation.payment_status or ""))],
    ]
    table = Table(details, colWidths=[180, 300])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f2f2f2")),
        ("PADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.extend([table, Spacer(1, 15)])

    donor = [
        ["Name", escape(str(donation.donor_name or ""))],
        ["Email", escape(str(donation.donor_email or ""))],
        ["PAN (Optional for 80G)", escape(str(donation.donor_pan or "N/A"))],
        ["Amount", f"₹ {donation.amount}"],
        ["Purpose", escape(str(donation.purpose or "General Donation"))],
    ]
    table2 = Table(donor, colWidths=[180, 300])
    table2.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
        ("PADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.extend([table2, Spacer(1, 20)])

    qr_data = (
        f"Receipt: {receipt_no}\n"
        f"Name: {donation.donor_name}\n"
        f"Amount: {donation.amount}\n"
        f"PAN: {donation.donor_pan or 'N/A'}"
    )
    elements.extend([QRCodeFlowable(qr_data, size=100), Spacer(1, 20)])

    elements.append(Paragraph(
        "This receipt is issued for donation received by Shri Krishna Udhav Memorial Trust.<br/>"
        "Eligible for deduction under Section 80G of Income Tax Act, subject to applicable rules.",
        styles["Normal"],
    ))
    elements.extend([
        Spacer(1, 30),
        Paragraph(
            "<b>Authorized Signatory</b><br/>"
            "Finance Department<br/>Shri Krishna Udhav Memorial Trust",
            styles["Normal"],
        ),
    ])

    def watermark(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 45)
        canvas.setFillColorRGB(0.92, 0.92, 0.92)
        canvas.rotate(45)
        canvas.drawCentredString(300, 0, "80G APPROVED DONATION")
        canvas.restoreState()

    doc.build(elements, onFirstPage=watermark)
    return receipt_no, f"/receipts/{token}"
