"""A form that inherits its page's resources keeps its images through a redaction (0.14.2).

Measured on a 2026 French housing-tax notice: its page draws a form XObject
with no ``/Resources`` of its own, and the form draws the page's images. One
redaction of one title line made MuPDF report « cannot find XObject resource
'I2' » and drop every image — the République française logo and three
pictograms.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

from pdf_engine import editing
from pdf_engine.documents import Documents
from pdf_engine.protocol import redact_order, save_order

TITLE = (56.0, 40.0, 300.0, 70.0)


def _inheriting_form(path: Path) -> Path:
    """A page whose only content is a form drawing a page-level image, plus a title."""
    with pymupdf.open() as document:
        page = document.new_page(width=595, height=842)
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
        pixmap.set_rect(pixmap.irect, (200, 30, 30))
        page.insert_image(pymupdf.Rect(100, 200, 200, 300), pixmap=pixmap)
        page.insert_text((60, 60), "Taxe d'habitation pour 2026", fontname="helv", fontsize=14)
        image_name = page.get_images(full=True)[0][7]
        form = document.get_new_xref()
        document.update_object(
            form, "<< /Type /XObject /Subtype /Form /BBox [ 0 0 595 842 ] >>"
        )
        document.update_stream(form, f"q 100 0 0 100 300 400 cm /{image_name} Do Q".encode())
        resources = document.xref_get_key(page.xref, "Resources")
        assert resources[0] == "xref"
        resources_xref = int(resources[1].split()[0])
        document.xref_set_key(resources_xref, "XObject/Fm9", f"{form} 0 R")
        page_content = page.get_contents()[0]
        stream = document.xref_stream(page_content) + b"\nq /Fm9 Do Q\n"
        document.update_stream(page_content, stream)
        document.save(path)
    return path


def _images(path: Path) -> int:
    with pymupdf.open(path) as document:
        return len(document[0].get_image_info())


def test_mupdf_alone_drops_the_inherited_images(tmp_path: Path) -> None:
    """The defect this guards against, reproduced in process."""
    pdf = _inheriting_form(tmp_path / "form.pdf")
    assert _images(pdf) == 2
    with pymupdf.open(pdf) as document:
        document[0].add_redact_annot(pymupdf.Rect(*TITLE))
        document[0].apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
        assert len(document[0].get_image_info()) < 2


def test_the_engine_s_redaction_keeps_them(tmp_path: Path) -> None:
    pdf = _inheriting_form(tmp_path / "form.pdf")
    documents = Documents()
    handle, _ = documents.open(str(pdf))
    editing.redact(documents, redact_order(
        {"document": {"handle": handle}, "page": 0, "rects": [list(TITLE)], "images": "none"}))
    editing.save(documents, save_order({"document": {"handle": handle},
                                        "path": str(tmp_path / "engine.pdf")}))
    assert _images(tmp_path / "engine.pdf") == 2
    with pymupdf.open(tmp_path / "engine.pdf") as document:
        assert "habitation" not in document[0].get_text()


def test_owned_resources_draw_the_same_page(tmp_path: Path) -> None:
    pdf = _inheriting_form(tmp_path / "form.pdf")
    with pymupdf.open(pdf) as document:
        before = document[0].get_pixmap(dpi=72).samples
        assert editing.own_form_resources(document, document[0]) == 1
        assert document[0].get_pixmap(dpi=72).samples == before
        assert editing.own_form_resources(document, document[0]) == 0
