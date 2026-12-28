"""A small, single-column Word template. Render the same file locally to PDF."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006"
CONTENT = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def _style(key, label, size, *, before=0, after=120, bold=False, color="000000"):
    default = ' w:default="1"' if key == "Normal" else ""
    keep = "<w:keepNext/>" if key != "Normal" else ""
    level = '<w:outlineLvl w:val="0"/>' if key == "Heading1" else ""
    return f"""<w:style w:type="paragraph" w:styleId="{key}"{default}>
      <w:name w:val="{label}"/><w:qFormat/>
      <w:pPr>{keep}<w:widowControl/>
        <w:spacing w:before="{before}" w:after="{after}" w:line="264" w:lineRule="auto"/>
        {level}</w:pPr>
      <w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"
        w:cs="Times New Roman"/>{'<w:b/><w:bCs/>' if bold else ''}
        <w:color w:val="{color}"/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/>
      </w:rPr></w:style>"""


def _relationship(kind, target):
    return f"""<Relationships xmlns="{PKG}/relationships">
      <Relationship Id="rId1" Type="{REL}/{kind}" Target="{target}"/>
    </Relationships>"""


def _word(path, paragraphs):
    styles = [
        _style("Normal", "Normal", 24),
        _style("Title", "Title", 38, after=50, bold=True),
        _style("Subtitle", "Subtitle", 26, after=60, color="244859"),
        _style("Contact", "Contact", 21, color="394B55"),
        _style("Heading1", "heading 1", 30, before=240, bold=True),
    ]
    body = []
    for style, text in paragraphs:
        # All user values are text nodes. No links, fields or embedded objects.
        runs = '</w:t><w:br/><w:t xml:space="preserve">'.join(
            escape(line) for line in text.split("\n")
        )
        body.append(f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                    f'<w:r><w:t xml:space="preserve">{runs}</w:t></w:r></w:p>')
    with ZipFile(path, "x", ZIP_DEFLATED) as doc:
        doc.writestr("[Content_Types].xml", f"""<Types xmlns="{PKG}/content-types">
          <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
          <Default Extension="xml" ContentType="application/xml"/>
          <Override PartName="/word/document.xml" ContentType="{CONTENT}.document.main+xml"/>
          <Override PartName="/word/styles.xml" ContentType="{CONTENT}.styles+xml"/>
        </Types>""")
        doc.writestr("_rels/.rels", _relationship("officeDocument", "word/document.xml"))
        doc.writestr("word/_rels/document.xml.rels", _relationship("styles", "styles.xml"))
        doc.writestr("word/styles.xml", f'<w:styles xmlns:w="{W}">{"".join(styles)}</w:styles>')
        doc.writestr("word/document.xml", f"""<w:document xmlns:w="{W}"><w:body>
          {''.join(body)}
          <w:sectPr><w:pgSz w:w="12240" w:h="15840"/>
            <w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"
              w:header="720" w:footer="720" w:gutter="0"/>
          </w:sectPr></w:body></w:document>""")
    with ZipFile(path) as doc:
        parts = {key: ET.fromstring(doc.read(key)) for key in doc.namelist()}
        saved = ["\n".join(t.text or "" for t in p.iter(f"{{{W}}}t"))
                 for p in parts["word/document.xml"].iter(f"{{{W}}}p")]
        if saved != [text for _, text in paragraphs]:
            raise ValueError("The saved Word text differs from the selected claims.")


def office():
    # Invoke Writer directly on macOS so a timeout stops the actual converter
    # instead of only its package manager's shell wrapper.
    mac = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    if mac.is_file():
        return str(mac)
    for name in ("soffice", "libreoffice"):
        if found := shutil.which(name):
            return found
    if os.name == "nt":
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            if location := os.getenv(env):
                for name in ("soffice.com", "soffice.exe"):
                    path = Path(location) / "LibreOffice/program" / name
                    if path.is_file():
                        return str(path)
    return None


def render(folder: Path, paragraphs: list[tuple[str, str]]) -> None:
    executable = office()
    if not executable:
        raise ValueError("Install LibreOffice (including Writer) or put soffice on PATH to build CVs.")
    word = folder / "CV.docx"
    pdf = folder / "CV.pdf"
    _word(word, paragraphs)
    with tempfile.TemporaryDirectory(dir=folder) as profile:
        try:
            subprocess.run([
                executable, "--headless", "--norestore", "--nologo",
                "-env:UserInstallation=" + Path(profile).as_uri(),
                "--convert-to", "pdf:writer_pdf_Export", "--outdir", str(folder), str(word),
            ], capture_output=True, check=True, timeout=90)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("LibreOffice could not convert the CV. Check your Writer installation.") from exc
    data = pdf.read_bytes() if pdf.is_file() else b""
    if not (data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")
            and re.search(rb"/Type\s*/Page\b", data)):
        raise ValueError("LibreOffice did not produce a readable PDF page.")
