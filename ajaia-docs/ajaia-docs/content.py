"""HTML sanitising and file-to-HTML conversion for imports."""
import io
import re
from html import escape
from html.parser import HTMLParser

ALLOWED = {"p", "br", "h1", "h2", "h3", "strong", "em", "u", "ul", "ol", "li", "blockquote", "div"}
ALIASES = {"b": "strong", "i": "em", "h4": "h3", "h5": "h3", "h6": "h3"}
DROP = {"script", "style", "iframe", "object", "embed", "template", "noscript"}


class _Sanitizer(HTMLParser):
    """Allowlist sanitiser: keeps a handful of formatting tags, drops every attribute."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP:
            self.skip += 1
            return
        if self.skip:
            return
        tag = ALIASES.get(tag, tag)
        if tag in ALLOWED:
            self.out.append("<br>" if tag == "br" else f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in DROP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        tag = ALIASES.get(tag, tag)
        if tag in ALLOWED and tag != "br":
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data, quote=False))


def sanitize_html(html: str) -> str:
    parser = _Sanitizer()
    parser.feed(html)
    parser.close()
    return "".join(parser.out)


# ---------------------------------------------------------------- markdown / text
_INLINE = [
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\*\*(.+?)\*\*"), r"<strong>\1</strong>"),
    (re.compile(r"__(.+?)__"), r"<strong>\1</strong>"),
    (re.compile(r"(?<![\*\w])\*(?!\s)(.+?)(?<!\s)\*(?![\*\w])"), r"<em>\1</em>"),
    (re.compile(r"(?<![_\w])_(?!\s)(.+?)(?<!\s)_(?![_\w])"), r"<em>\1</em>"),
]
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_UL = re.compile(r"^\s*[-*+]\s+(.*)$")
_OL = re.compile(r"^\s*\d+[.)]\s+(.*)$")


def _inline(text: str) -> str:
    text = escape(text, quote=False)
    for rx, repl in _INLINE:
        text = rx.sub(repl, text)
    return text


def md_to_html(text: str) -> str:
    """Small Markdown subset: headings, bold, italic, bullet/numbered lists, paragraphs."""
    out, para, lst = [], [], None

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(_inline(line) for line in para) + "</p>")
            para.clear()

    def close_list():
        nonlocal lst
        if lst:
            out.append(f"</{lst}>")
            lst = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush_para()
            close_list()
            continue
        m = _HEADING.match(line)
        if m:
            flush_para()
            close_list()
            level = min(len(m.group(1)), 3)
            out.append(f"<h{level}>{_inline(m.group(2).strip())}</h{level}>")
            continue
        kind, m = "ul", _UL.match(line)
        if not m:
            kind, m = "ol", _OL.match(line)
        if m:
            flush_para()
            if lst != kind:
                close_list()
                out.append(f"<{kind}>")
                lst = kind
            out.append(f"<li>{_inline(m.group(1))}</li>")
            continue
        close_list()
        para.append(line.strip())
    flush_para()
    close_list()
    return "".join(out)


def txt_to_html(text: str) -> str:
    blocks = re.split(r"\n\s*\n", text.strip())
    return "".join(
        "<p>" + "<br>".join(escape(line, quote=False) for line in b.splitlines()) + "</p>"
        for b in blocks if b.strip()
    )


# ---------------------------------------------------------------- docx
def _run_html(run) -> str:
    text = escape(run.text, quote=False).replace("\t", " ").replace("\n", "<br>")
    if not text:
        return ""
    if run.underline:
        text = f"<u>{text}</u>"
    if run.italic:
        text = f"<em>{text}</em>"
    if run.bold:
        text = f"<strong>{text}</strong>"
    return text


def docx_to_html(data: bytes) -> str:
    """Convert paragraphs, headings, lists and bold/italic/underline. Tables and images are skipped."""
    from docx import Document
    from docx.text.run import Run

    doc = Document(io.BytesIO(data))
    out, lst = [], None

    def close_list():
        nonlocal lst
        if lst:
            out.append(f"</{lst}>")
            lst = None

    for p in doc.paragraphs:
        inner = ""
        for item in p.iter_inner_content():
            runs = [item] if isinstance(item, Run) else item.runs
            inner += "".join(_run_html(r) for r in runs)
        if not inner.strip():
            close_list()
            continue
        style = (p.style.name if p.style is not None else "") or ""
        heading = re.match(r"Heading (\d)", style)
        if heading or style == "Title":
            close_list()
            level = min(int(heading.group(1)), 3) if heading else 1
            out.append(f"<h{level}>{inner}</h{level}>")
        elif style.startswith("List"):
            kind = "ol" if "Number" in style else "ul"
            if lst != kind:
                close_list()
                out.append(f"<{kind}>")
                lst = kind
            out.append(f"<li>{inner}</li>")
        else:
            close_list()
            out.append(f"<p>{inner}</p>")
    close_list()
    return "".join(out)


def decode_text(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="replace")
