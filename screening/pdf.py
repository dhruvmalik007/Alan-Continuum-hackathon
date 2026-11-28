"""A small PDF writer, standard library only.

Enough to lay out a legible report: three standard Helvetica faces, text,
lines, filled rectangles, word wrapping and simple tables with automatic page
breaks. Output is deterministic (fixed creation date, no random IDs), so two
runs over the same records give byte-identical files.

`extract_text` reads back the strings of a PDF written here. The tests use it
to compare what the PDF says with what the JSON says.
"""

from __future__ import annotations

import re
import unicodedata
import zlib

A4 = (595.28, 841.89)
BOTTOM = 34  # content stops here; the footer sits below
REGULAR, BOLD, ITALIC = "F1", "F2", "F3"

BLACK = (0.1, 0.1, 0.12)
GREY = (0.42, 0.44, 0.48)
RULE = (0.82, 0.83, 0.85)
SHADE = (0.95, 0.96, 0.97)
GREEN = (0.10, 0.48, 0.28)
RED = (0.72, 0.16, 0.14)
AMBER = (0.70, 0.45, 0.05)
WHITE = (1, 1, 1)

# Helvetica advance widths for ASCII 32-126, in 1/1000 em.
_WIDTHS = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]
_SUBSTITUTE = {
    "→": "->", "≥": ">=", "≤": "<=", "✓": "yes", "✗": "no",
    "‑": "-", "‐": "-", " ": " ", " ": " ",
}


def _plain(text: str) -> str:
    for src, dst in _SUBSTITUTE.items():
        text = text.replace(src, dst)
    return text


def text_width(text: str, size: float, bold: bool = False) -> float:
    total = 0
    for ch in _plain(text):
        base = unicodedata.normalize("NFD", ch)[0]
        code = ord(base)
        total += _WIDTHS[code - 32] if 32 <= code <= 126 else 556
    return total * size / 1000 * (1.08 if bold else 1.0)


def wrap(text: str, max_width: float, size: float, bold: bool = False) -> list[str]:
    """Greedy word wrap. A single word wider than the line is split."""
    lines = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split():
            while text_width(word, size, bold) > max_width and len(word) > 1:
                cut = len(word)
                while cut > 1 and text_width(word[:cut], size, bold) > max_width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            trial = f"{line} {word}".strip()
            if line and text_width(trial, size, bold) > max_width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
    return lines or [""]


def _encode(text: str) -> str:
    out = []
    for byte in _plain(text).encode("cp1252", "replace"):
        ch = chr(byte)
        if ch in "\\()":
            out.append("\\" + ch)
        elif 32 <= byte < 127:
            out.append(ch)
        else:
            out.append("\\%03o" % byte)
    return "".join(out)


def _rgb(color) -> str:
    return " ".join(f"{c:.3f}" for c in color)


class Page:
    def __init__(self):
        self.ops: list[str] = []

    def text(self, x, y, text, size=9, font=REGULAR, color=BLACK):
        self.ops.append(
            f"BT {_rgb(color)} rg /{font} {size} Tf 1 0 0 1 {x:.2f} {y:.2f} Tm ({_encode(text)}) Tj ET"
        )

    def rect(self, x, y, w, h, fill=None, stroke=None, width=0.5):
        if fill is not None:
            self.ops.append(f"{_rgb(fill)} rg {x:.2f} {y:.2f} {w:.2f} {h:.2f} re f")
        if stroke is not None:
            self.ops.append(f"{width} w {_rgb(stroke)} RG {x:.2f} {y:.2f} {w:.2f} {h:.2f} re S")

    def line(self, x1, y1, x2, y2, color=RULE, width=0.5):
        self.ops.append(f"{width} w {_rgb(color)} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")


class PDF:
    def __init__(self, title: str, created: str = "20261128000000Z"):
        self.title = title
        self.created = created
        self.pages: list[Page] = []

    def add_page(self) -> Page:
        page = Page()
        self.pages.append(page)
        return page

    def to_bytes(self) -> bytes:
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        add(b"<< /Type /Catalog /Pages 2 0 R >>")
        add(b"")  # the page tree, filled in below
        for face in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"):
            add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{face} /Encoding /WinAnsiEncoding >>".encode())
        add(
            f"<< /Title ({_encode(self.title)}) /Producer (ALF screening module) "
            f"/CreationDate (D:{self.created}) >>".encode()
        )
        kids = []
        for page in self.pages:
            stream = zlib.compress("\n".join(page.ops).encode("latin-1"), 9)
            content = add(
                f"<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n".encode()
                + stream + b"\nendstream"
            )
            kids.append(add(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {A4[0]} {A4[1]}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content} 0 R >>".encode()
            ))
        objects[1] = (
            f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
        )

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
        for offset in offsets:
            out += f"{offset:010d} 00000 n \n".encode()
        out += (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode()
        return bytes(out)

    def save(self, path) -> None:
        with open(path, "wb") as handle:
            handle.write(self.to_bytes())


class Flow:
    """A cursor that lays content down the page and breaks to a new one."""

    def __init__(self, pdf: PDF, footer: str = "", margin: float = 40):
        self.pdf = pdf
        self.footer = footer
        self.margin = margin
        self.width = A4[0] - 2 * margin
        self.page: Page | None = None
        self.y = 0.0
        self.on_new_page = None
        self.new_page()

    def new_page(self) -> None:
        self.page = self.pdf.add_page()
        self.y = A4[1] - self.margin
        number = len(self.pdf.pages)
        self.page.text(self.margin, 20, self.footer, 7, REGULAR, GREY)
        label = f"Page {number}"
        self.page.text(A4[0] - self.margin - text_width(label, 7), 20, label, 7, REGULAR, GREY)
        if self.on_new_page:
            self.on_new_page(self)

    def need(self, height: float) -> None:
        if self.y - height < BOTTOM:
            self.new_page()

    def space(self, height: float = 6) -> None:
        self.y -= height

    def title(self, text: str, size: float = 16) -> None:
        self.need(size + 8)
        self.y -= size
        self.page.text(self.margin, self.y, text, size, BOLD)
        self.y -= 6

    def heading(self, text: str) -> None:
        self.need(30)
        self.y -= 13.5
        self.page.text(self.margin, self.y, text.upper(), 8, BOLD, GREY)
        self.y -= 4
        self.page.line(self.margin, self.y, self.margin + self.width, self.y)
        self.y -= 3

    def para(self, text: str, size: float = 9, font: str = REGULAR, color=BLACK, indent: float = 0) -> None:
        leading = size + 2.3
        for line in wrap(text, self.width - indent, size, font == BOLD):
            self.need(leading)
            self.y -= leading
            self.page.text(self.margin + indent, self.y, line, size, font, color)

    def pairs(self, items, label_width: float = 96, size: float = 8.5, columns: int = 2) -> None:
        """Label/value pairs in one or two columns."""
        leading = size + 2.6
        col_width = self.width / columns
        rows = [items[i:i + columns] for i in range(0, len(items), columns)]
        for row in rows:
            wrapped = [wrap(str(value), col_width - label_width - 8, size) for _, value in row]
            height = max(len(w) for w in wrapped) * leading
            self.need(height)
            top = self.y
            for i, ((label, _), lines) in enumerate(zip(row, wrapped)):
                x = self.margin + i * col_width
                self.page.text(x, top - leading, label, size, REGULAR, GREY)
                for n, line in enumerate(lines):
                    self.page.text(x + label_width, top - leading * (n + 1), line, size)
            self.y = top - height

    def badge(self, text: str, color, x: float | None = None, y: float | None = None) -> None:
        size = 10
        w = text_width(text, size, True) + 14
        x = A4[0] - self.margin - w if x is None else x
        y = self.y if y is None else y
        self.page.rect(x, y - 4, w, size + 8, fill=color)
        self.page.text(x + 7, y, text, size, BOLD, WHITE)

    def table(self, headers, rows, widths, size: float = 8) -> None:
        """A table with wrapped cells. `widths` are fractions of the page width."""
        leading = size + 2.2
        pad = 2.2
        cols = [w * self.width for w in widths]

        def draw_header():
            self.need(leading + 2 * pad + leading)
            self.y -= leading + 2 * pad
            self.page.rect(self.margin, self.y, self.width, leading + 2 * pad, fill=SHADE)
            x = self.margin
            for header, w in zip(headers, cols):
                self.page.text(x + pad, self.y + pad + 1.5, header, size, BOLD)
                x += w

        draw_header()
        for row in rows:
            cells = [wrap(str(cell), w - 2 * pad, size) for cell, w in zip(row, cols)]
            height = max(len(c) for c in cells) * leading + 2 * pad
            if self.y - height < BOTTOM:
                self.new_page()
                draw_header()
            top = self.y
            x = self.margin
            for lines, w in zip(cells, cols):
                for n, line in enumerate(lines):
                    self.page.text(x + pad, top - pad - leading * (n + 1) + 2, line, size)
                x += w
            self.y = top - height
            self.page.line(self.margin, self.y, self.margin + self.width, self.y)


_STRING = re.compile(rb"\(((?:\\.|[^\\()])*)\)\s*Tj")
_ESCAPE = re.compile(rb"\\([0-7]{3}|.)", re.S)


def _unescape(raw: bytes) -> str:
    def repl(match):
        token = match.group(1)
        return bytes([int(token, 8)]) if len(token) == 3 else token

    return _ESCAPE.sub(repl, raw).decode("cp1252")


def extract_text(data: bytes) -> list[str]:
    """The text of each page of a PDF written by this module."""
    pages = []
    for match in re.finditer(rb"/Length (\d+) /Filter /FlateDecode >>\nstream\n", data):
        start = match.end()
        stream = zlib.decompress(data[start:start + int(match.group(1))])
        pages.append(" ".join(_unescape(s) for s in _STRING.findall(stream)))
    return pages
