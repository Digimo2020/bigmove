"""Makes ui/sample-form.pdf, the practice form of Folio. Only needed to change that form:
    pip install reportlab && python tests/make_sample_form.py"""
import os
from reportlab.lib.colors import HexColor, white
from reportlab.pdfgen import canvas

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "sample-form.pdf")
INK, MUTED, LINE, ACCENT = HexColor("#1f2937"), HexColor("#6b7280"), HexColor("#9ca3af"), HexColor("#097b6d")
c = canvas.Canvas(OUT, pagesize=(595, 842), invariant=1)
c.setTitle("Sample form")
form = c.acroForm


def label(x, y, text):
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(x, y, text)


def box(x, y, w, name, text, h=22, flags=""):
    label(x, y + h + 5, text)
    form.textfield(name=name, tooltip=text, x=x, y=y, width=w, height=h, fontName="Helvetica", fontSize=11,
                   borderColor=LINE, fillColor=white, textColor=INK, borderWidth=.7, forceBorder=True, fieldFlags=flags)


def heading(y, text):
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(ACCENT)
    c.drawString(50, y, text)


def top(title, line):
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(50, 775, title)
    c.setFont("Helvetica", 10)
    c.setFillColor(MUTED)
    c.drawString(50, 757, line)


top("Registration form", "A practice form for Folio. It is not a real form and is not sent anywhere.")
heading(722, "About you")
box(50, 670, 495, "full_name", "Full name")
box(50, 622, 240, "first_name", "First name")
box(305, 622, 240, "last_name", "Last name")
box(50, 574, 240, "birth_date", "Date of birth")
box(305, 574, 240, "nif", "Tax number (NIF)")
heading(540, "Contact")
box(50, 488, 240, "email", "Email address")
box(305, 488, 240, "phone", "Phone number")
box(50, 440, 495, "address", "Address")
box(50, 392, 130, "postal_code", "Postal code")
box(195, 392, 170, "city", "City")
label(380, 419, "Country")
form.choice(name="country", tooltip="Country", x=380, y=392, width=165, height=22, value=" ", fontName="Helvetica", fontSize=11,
            options=[" ", "Portugal", "Spain", "France", "Germany", "United Kingdom", "Bangladesh", "Brazil", "Other"],
            borderColor=LINE, fillColor=white, textColor=INK, borderWidth=.7, forceBorder=True, fieldFlags="combo")
heading(358, "Work")
box(50, 306, 495, "company", "Company name")
box(50, 258, 240, "website", "Website")
box(305, 258, 240, "blog", "Blog")
heading(224, "Choices")
c.setFont("Helvetica", 10)
c.setFillColor(INK)
c.drawString(50, 199, "Contact me by")
for x, value, text in ((140, "email", "Email"), (215, "phone", "Phone"), (290, "post", "Post")):
    form.radio(name="contact_by", tooltip="Contact me by " + text, value=value, x=x, y=195, size=14, borderColor=LINE,
               fillColor=white, textColor=INK, buttonStyle="circle", shape="circle", forceBorder=True)
    c.drawString(x + 19, 199, text)
form.checkbox(name="news", tooltip="Send me news", x=50, y=165, size=14, borderColor=LINE, fillColor=white, textColor=INK, forceBorder=True)
c.drawString(70, 169, "Send me news")
form.checkbox(name="terms", tooltip="I agree to the terms", x=165, y=165, size=14, borderColor=LINE, fillColor=white, textColor=INK, forceBorder=True)
c.drawString(185, 169, "I agree to the terms")
label(50, 92, "Signature (use Sign)")
label(380, 92, "Date (use Text)")
c.setStrokeColor(LINE)
c.line(50, 105, 340, 105)
c.line(380, 105, 545, 105)
c.showPage()

top("Try the tools", "Page 2 of the practice form.")
c.setFillColor(INK)
c.setFont("Helvetica", 12)
for n, text in enumerate(["Edit: click this line and change the words.", "Mark: click this line to highlight it.",
                          "Text: click on an empty part of the page and type.", "Pages: delete this page, then use Undo to bring it back."]):
    c.drawString(50, 715 - n * 30, text)
box(50, 480, 495, "notes", "Notes", h=90, flags="multiline")
box(50, 425, 240, "contact_name", "Emergency contact name (Fill leaves this empty)")
c.save()
