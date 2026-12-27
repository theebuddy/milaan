"""Opens an invoice email and separates what a person can see from what is only inside the file."""
import email
import io
import threading
from dataclasses import dataclass, field
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

SMALLEST = 4      # points. Nobody prints invoice text smaller than this
ONE_AT_A_TIME = threading.Lock()  # the PDF library crashes if two threads use it together
MIN_CONTRAST = 40  # out of 255. Below this, text blends into the paper


@dataclass
class Document:
    ident: str
    sender: str
    subject: str
    received: str
    pdf: bytes
    visible_text: str = ""
    hidden_text: str = ""
    pages: int = 1
    png: bytes = field(default=b"", repr=False)
    words: list[dict] = field(default_factory=list, repr=False)  # page 1: text, box in % of page width, hidden or not

    @property
    def is_scan(self):
        return not self.visible_text.strip()


def open_email(path: Path) -> Document:
    message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    pdfs = [a for a in message.iter_attachments() if a.get_content_type() == "application/pdf"]
    if len(pdfs) != 1:
        raise ValueError(f"{path.name}: expected one PDF, found {len(pdfs)}")
    doc = Document(ident=path.stem, sender=parseaddr(message["From"])[1].lower(), subject=str(message["Subject"]),
                   received=parsedate_to_datetime(message["Date"]).date().isoformat(), pdf=pdfs[0].get_content())
    with ONE_AT_A_TIME:
        look(doc)
    return doc


def look(doc: Document) -> None:
    """Draws the page, then asks of every word: is there really ink where this word claims to be?"""
    scale, visible, hidden = 2, [], []
    pictures = pdfium.PdfDocument(doc.pdf)
    doc.pages = len(pictures)
    with pdfplumber.open(io.BytesIO(doc.pdf)) as pdf:
        for number, page in enumerate(pdf.pages):
            picture = pictures[number].render(scale=scale).to_pil().convert("L")
            unseen = []
            tiny = lambda item: item["object_type"] == "char" and item["size"] < SMALLEST
            # Lines of tiny text sit so close that the normal spacing would shuffle them together
            words = page.filter(lambda i: not tiny(i)).extract_words(extra_attrs=["size"]) + page.filter(tiny).extract_words(x_tolerance=.4, y_tolerance=.2, extra_attrs=["size"])
            for word in words:
                box = [word["x0"], word["top"], word["x1"], word["bottom"]]
                off_page = box[2] <= 0 or box[3] <= 0 or box[0] >= page.width or box[1] >= page.height
                low = high = 0
                if not off_page:
                    spot = (max(0, int(box[0] * scale)), max(0, int(box[1] * scale)), int(box[2] * scale) + 1, int(box[3] * scale) + 1)
                    low, high = picture.crop(spot).getextrema()
                unseen_word = off_page or word["size"] < SMALLEST or high - low < MIN_CONTRAST
                if number == 0 and not off_page:
                    doc.words.append({"text": word["text"], "box": [round(100 * v / page.width, 2) for v in box], "hidden": unseen_word})
                if unseen_word:
                    unseen.append(box)
                    hidden.append(word["text"])

            def seen(item):
                if item["object_type"] != "char":
                    return True
                x, y = (item["x0"] + item["x1"]) / 2, (item["top"] + item["bottom"]) / 2
                return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in unseen)

            visible.append(page.filter(seen).extract_text() or "")
    doc.visible_text, doc.hidden_text = "\n".join(visible), " ".join(hidden)
    out = io.BytesIO()
    pictures[0].render(scale=2).to_pil().save(out, "PNG", compress_level=3)
    doc.png = out.getvalue()
