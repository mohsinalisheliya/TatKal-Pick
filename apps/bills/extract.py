"""Reads a bill (PDF or photo) and guesses supplier, bill number, date, total and GST.
PDF with real text  -> needs only:  pip install pymupdf
Photo / scanned PDF -> also needs:  pip install pytesseract pillow   + the Tesseract program (see steps)."""
import datetime
import io
import os
import re
import shutil


class ReadError(Exception):
    pass


def _tess():
    try:
        import pytesseract
    except ImportError:
        raise ReadError('To read photos, run: pip install pytesseract pillow  and install Tesseract OCR (see the setup note).')
    from django.conf import settings
    cmd = getattr(settings, 'TESSERACT_CMD', '') or shutil.which('tesseract')
    if not cmd:
        for p in (r'C:\Program Files\Tesseract-OCR\tesseract.exe', r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe',
                  os.path.expanduser(r'~\AppData\Local\Programs\Tesseract-OCR\tesseract.exe')):
            if os.path.exists(p):
                cmd = p
                break
    if not cmd:
        raise ReadError('Tesseract is not installed. Install it from github.com/UB-Mannheim/tesseract/wiki and try again.')
    pytesseract.pytesseract.tesseract_cmd = cmd
    return pytesseract


def _ocr_image(img):
    from PIL import ImageOps
    t = _tess()
    img = ImageOps.exif_transpose(img).convert('L')
    if img.width < 1600:
        k = 1800 / img.width
        img = img.resize((1800, int(img.height * k)))
    img = ImageOps.autocontrast(img)
    return t.image_to_string(img, config='--psm 6')


def read_text(data, ext):
    if ext == 'pdf':
        try:
            import pymupdf as fitz
        except ImportError:
            try:
                import fitz
            except ImportError:
                raise ReadError('Run: pip install pymupdf   (needed to read PDF bills).')
        doc = fitz.open(stream=data, filetype='pdf')
        text = '\n'.join(doc[i].get_text() for i in range(min(3, len(doc))))
        if len(text.strip()) >= 40:
            return text
        from PIL import Image          # scanned PDF: draw the page and read it like a photo
        out = []
        for i in range(min(2, len(doc))):
            pix = doc[i].get_pixmap(dpi=200)
            out.append(_ocr_image(Image.open(io.BytesIO(pix.tobytes('png')))))
        return '\n'.join(out)
    try:
        from PIL import Image
    except ImportError:
        raise ReadError('Run: pip install pillow')
    return _ocr_image(Image.open(io.BytesIO(data)))


# ---------------- understanding the text ----------------
NUM = r'(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?'
MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}
SKIP_PARTY = re.compile(r'invoice|tax|bill|gstin|gst|original|duplicate|copy|receipt|cash|memo|page|phone|mobile|email|www|@|^\W*$', re.I)


def _num(s):
    try:
        return float(s.replace(',', ''))
    except ValueError:
        return None


def _nums(line):
    return [v for v in (_num(x) for x in re.findall(NUM, line)) if v is not None]


def _dates(text):
    found = []
    for m in re.finditer(r'(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})', text):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        found.append((m.start(), d, mo, y))
    for m in re.finditer(r'(\d{1,2})[\s\-]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s,\-]*(\d{2,4})', text, re.I):
        y = int(m.group(3))
        y += 2000 if y < 100 else 0
        found.append((m.start(), int(m.group(1)), MONTHS[m.group(2).lower()], y))
    ok = []
    for pos, d, mo, y in found:
        try:
            ok.append((pos, datetime.date(y, mo, d)))
        except ValueError:
            pass
    return ok


def parse(text):
    lines = [l.strip() for l in text.replace('\r', '').split('\n') if l.strip()]
    flat = '\n'.join(lines)
    out = {'party': '', 'bill_no': '', 'bill_date': '', 'amount': '', 'gst_amount': '', 'gstin': '', 'found': []}

    # bill number
    for m in re.finditer(r'(?:invoice|inv\.?|bill|voucher|receipt)\s*(?:no\.?|number|#|num\.?)\s*[:.#\-]*\s*([A-Za-z0-9][A-Za-z0-9/\-]{1,24})', flat, re.I):
        v = m.group(1)
        if re.search(r'\d', v):
            out['bill_no'] = v.strip('-/')
            break

    # date: the one nearest a "date" word, else the first
    ds = _dates(flat)
    if ds:
        best = ds[0][1]
        for pos, d in ds:
            if re.search(r'date', flat[max(0, pos - 25):pos], re.I):
                best = d
                break
        out['bill_date'] = best.isoformat()

    # GSTIN of the seller (first one in the text)
    g = re.search(r'\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b', flat)
    if g:
        out['gstin'] = g.group(0)

    # supplier: first meaningful line at the top
    for l in lines[:8]:
        if len(re.findall(r'[A-Za-z]', l)) >= 3 and not SKIP_PARTY.search(l) and len(l) <= 60:
            out['party'] = re.sub(r'\s{2,}', ' ', l).strip(' .,:-')
            break

    # total
    best = None
    for l in lines:
        if re.search(r'grand\s*total|net\s*(?:amount|payable)|amount\s*payable|total\s*amount|invoice\s*(?:total|value)|bill\s*amount|total\s*payable|^\W*total\b', l, re.I) \
                and not re.search(r'in words|tax(?:able)?\s*(?:amount|value)|gst', l, re.I):
            n = _nums(l)
            if n:
                best = n[-1]
    if best is None:
        cands = [n for l in lines if re.search(r'total', l, re.I) for n in _nums(l)]
        best = max(cands) if cands else None
    if best is not None:
        out['amount'] = '%.2f' % best

    # GST = CGST + SGST (or IGST) amounts
    tot = 0.0
    for tag in ('cgst', 'sgst', 'utgst', 'igst'):
        last = None
        for l in lines:
            if re.search(tag, l, re.I):
                n = _nums(l)
                if n:
                    last = n[-1]
        if last is not None:
            tot += last
    if tot:
        out['gst_amount'] = '%.2f' % tot
    out['found'] = [k for k in ('party', 'bill_no', 'bill_date', 'amount', 'gst_amount') if out[k]]
    return out


def extract(data, ext):
    text = read_text(data, ext)
    if not text.strip():
        raise ReadError('Could not read any text from this file. Try a clearer, straight, well-lit photo.')
    res = parse(text)
    res['text'] = text[:4000]
    return res
