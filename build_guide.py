"""Render the headings, lists, tables and screenshots in docs/guide.md offline."""
from base64 import b64encode
from html import escape
import re
from struct import unpack

from build_panel import ROOT

DOCS = ROOT / "docs"
PICTURE = re.compile(r"!\[([^\]]+)\]\((images/[\w./-]+\.png)\)")
LINK = re.compile(r"\[([^\]]+)\]\(#([\w-]+)\)")


def plain_text(data):
    # The existing Guide.txt / 使用说明.txt may have a launcher-specific preface.
    text = data.decode("utf-8-sig")
    text = PICTURE.sub(r"（图见 Guide.html · \1）", text)
    return LINK.sub(r"\1", text).replace("**", "").replace("`", "").encode("utf-8-sig")


def inline(text):
    text = escape(text)
    text = LINK.sub(r'<a href="#\2">\1</a>', text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)


def guide_html():
    lines = (DOCS / "guide.md").read_text("utf-8").splitlines()
    nav, body, ids = [], [], set()
    group = ""
    for line in lines:
        tag = ("table" if line.startswith("| ") else "ul" if line.startswith("- ")
               else "ol" if re.match(r"^\d+\. ", line) else "")
        if tag != group:
            if group:
                body.append(f"</{group}>")
            if tag:
                body.append(f"<{tag}>")
        first = tag != group
        group = tag
        if not line:
            continue
        if tag == "table":
            if not line.startswith("| ---"):
                cell = "th" if first else "td"
                row = "".join(f"<{cell}>{inline(c.strip())}</{cell}>" for c in line.strip("|").split("|"))
                body.append("<tr>" + row + "</tr>")
        elif tag:
            body.append(f"<li>{inline(line.split(' ', 1)[1])}</li>")
        elif line.startswith("#"):
            marks, title = line.split(" ", 1)
            slug = re.sub(r"[^\w -]", "", title).lower().replace(" ", "-")
            if slug in ids:
                raise ValueError(f"Repeated guide heading: {title}")
            ids.add(slug)
            h = "h" + str(len(marks))
            body.append(f'<{h} id="{slug}">{escape(title)}</{h}>')
            if marks == "##":
                nav.append(f'<a href="#{slug}">{escape(title)}</a>')
        elif line.startswith("!["):
            alt, path = PICTURE.fullmatch(line).groups()
            image = (DOCS / path).resolve()
            image.relative_to((DOCS / "images").resolve())
            raw = image.read_bytes()
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError(f"Expected a PNG screenshot: {image}")
            width, height = unpack(">II", raw[16:24])
            data = b64encode(raw).decode("ascii")
            body.append(f'<figure><div tabindex="0"><img width="{width}" height="{height}" '
                        f'alt="{escape(alt)}" src="data:image/png;base64,{data}"></div>'
                        f'<figcaption>{escape(alt)}</figcaption></figure>')
        else:
            body.append(f"<p>{inline(line)}</p>")
    if group:
        body.append(f"</{group}>")
    missing = {slug for _, slug in LINK.findall("\n".join(lines))} - ids
    if missing:
        raise ValueError(f"Broken guide links: {missing}")
    template = (DOCS / "guide-template.html").read_text("utf-8")
    return template.replace("<!--toc-->", "\n".join(nav)).replace("<!--guide-->", "\n".join(body)).encode()


if __name__ == "__main__":
    dest = ROOT / "build" / "Guide.html"
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(guide_html())
    print(dest)
