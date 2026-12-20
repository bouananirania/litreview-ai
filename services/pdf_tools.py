import fitz, re

def extract_pdf(data):
    doc=fitz.open(stream=data,filetype="pdf")
    pages=[p.get_text("text") for p in doc]
    text="\n".join(pages)
    # Optional OCR fallback for image-only scans. PyMuPDF delegates to a local
    # Tesseract installation; if it is absent, keep the normal extraction path.
    ocr_used=False
    if len(text.strip()) < 120:
        try:
            for language in ("eng+fra", "eng", "fra"):
                try:
                    ocr_pages=[]
                    for page in doc:
                        textpage=page.get_textpage_ocr(language=language, dpi=220, full=True)
                        ocr_pages.append(page.get_text("text", textpage=textpage))
                    ocr_text="\n".join(ocr_pages)
                    if len(ocr_text.strip()) > len(text.strip()):
                        text=ocr_text
                        ocr_used=True
                    break
                except Exception:
                    continue
        except Exception:
            pass
    doi_match=re.search(r'10\.\d{4,9}/[-._;()/:A-Z0-9]+',text,re.I)
    year_match=re.search(r'\b(19[5-9]\d|20[0-2]\d)\b',text[:5000])
    lines=[x.strip() for x in text.splitlines() if x.strip()]
    title=next((x for x in lines[:18] if len(x)>18 and not x.lower().startswith(("abstract","arxiv","doi:"))), "")
    abstract=""
    m=re.search(r'(?is)\babstract\b[:\s]*(.*?)(?:\n\s*(?:1\.?\s*)?introduction\b|\n\s*keywords\b)',text)
    if m: abstract=m.group(1).strip()[:5000]
    authors=""
    for line in lines[1:12]:
        if "@" in line or re.search(r'\b(university|université|institute|laboratory)\b',line,re.I): continue
        if 10<len(line)<220 and not re.search(r'\b(abstract|introduction|keywords)\b',line,re.I):
            authors=line; break
    sections=[]
    for line in lines:
        if re.match(r'^(?:\d+(?:\.\d+)*\.?\s+)?[A-Z][A-Za-z \-]{3,70}$',line) and len(line)<85:
            sections.append(line)
    return {"title":title,"authors":authors,"year":year_match.group(1) if year_match else "","doi":doi_match.group(0).rstrip(".,;") if doi_match else "","abstract":abstract,"text":text,"pages":len(doc),"sections":sections[:80],"ocr_used":ocr_used}
