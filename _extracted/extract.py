import os, sys, glob, traceback

SRC = r"C:\Users\FORTUNE W.MARVELLOUS\Documents\Personal\Past questions\Adventist_Heritage"
OUT = os.path.join(SRC, "_extracted")

def clean(t):
    if not t:
        return ""
    t = t.replace("\x0b", "\n").replace("\x0c", "\n")
    lines = [ln.rstrip() for ln in t.splitlines()]
    res = []
    blank = 0
    for ln in lines:
        if ln.strip() == "":
            blank += 1
            if blank <= 1:
                res.append("")
        else:
            blank = 0
            res.append(ln)
    return "\n".join(res)

def extract_pdf(path):
    from pypdf import PdfReader
    r = PdfReader(path)
    parts = []
    for i, p in enumerate(r.pages, 1):
        try:
            txt = p.extract_text() or ""
        except Exception as e:
            txt = f"[PAGE {i} EXTRACTION ERROR: {e}]"
        parts.append(f"\n===== PAGE {i} =====\n" + txt)
    return "\n".join(parts), len(r.pages)

def extract_docx(path):
    import docx
    d = docx.Document(path)
    parts = []
    for p in d.paragraphs:
        parts.append(p.text)
    for ti, table in enumerate(d.tables, 1):
        parts.append(f"\n[TABLE {ti}]")
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts), len(d.paragraphs)

def extract_pptx(path):
    from pptx import Presentation
    prs = Presentation(path)
    parts = []
    for i, slide in enumerate(prs.slides, 1):
        parts.append(f"\n===== SLIDE {i} =====")
        for shape in slide.shapes:
            try:
                if shape.has_text_frame:
                    txt = shape.text_frame.text
                    if txt.strip():
                        parts.append(txt)
                if getattr(shape, "has_table", False) and shape.has_table:
                    for row in shape.table.rows:
                        parts.append(" | ".join(c.text.strip() for c in row.cells))
                if shape.shape_type == 13:
                    parts.append("[IMAGE]")
            except Exception as e:
                parts.append(f"[SHAPE ERROR: {e}]")
        if slide.has_notes_slide:
            nt = slide.notes_slide.notes_text_frame.text
            if nt.strip():
                parts.append("[NOTES] " + nt)
    return "\n".join(parts), len(prs.slides)

def main():
    files = sorted(glob.glob(os.path.join(SRC, "*")))
    report = []
    for f in files:
        if os.path.isdir(f):
            continue
        name = os.path.basename(f)
        ext = os.path.splitext(f)[1].lower()
        outname = os.path.join(OUT, "TXT_" + os.path.splitext(name)[0][:80].replace(" ", "_") + ".txt")
        try:
            if ext == ".pdf":
                txt, n = extract_pdf(f)
                unit = "pages"
            elif ext == ".docx":
                txt, n = extract_docx(f)
                unit = "paragraphs"
            elif ext == ".pptx":
                txt, n = extract_pptx(f)
                unit = "slides"
            else:
                report.append(f"SKIP {name} (not supported here)")
                continue
            with open(outname, "w", encoding="utf-8") as fh:
                fh.write(txt)
            report.append(f"OK {name} -> {os.path.basename(outname)} ({n} {unit}, {len(txt)} chars)")
        except Exception as e:
            report.append(f"FAIL {name}: {e}")
            traceback.print_exc()
    print("\n".join(report))

if __name__ == "__main__":
    main()
