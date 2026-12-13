#!/usr/bin/env python3
"""Check local Markdown images before delivery (markdown-it-py and Pillow)."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

from markdown_it import MarkdownIt
from PIL import Image


class HtmlImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "img":
            self.sources.append(dict(attrs).get("src", ""))


def image_sources(text):
    """Parse Markdown/reference images and HTML img tags; skip code blocks."""
    def walk(tokens, line=1):
        for token in tokens:
            current = token.map[0] + 1 if token.map else line
            if token.type == "image":
                yield current, token.attrGet("src") or ""
            elif token.type in ("html_inline", "html_block"):
                parser = HtmlImages()
                parser.feed(token.content)
                for src in parser.sources:
                    yield current, src
            if token.children:
                yield from walk(token.children, current)
    yield from walk(MarkdownIt("commonmark", {"html": True}).parse(text))


def check_images(document, text=None):
    """Return (number of image references, errors), resolving from document."""
    document = Path(document).resolve()
    text = document.read_text(encoding="utf-8") if text is None else text
    errors = []
    count = 0
    for line, source in image_sources(text):
        count += 1
        label = f"{document.name}:{line}: {source}"
        url = urlsplit(source)
        path_text = unquote(url.path)
        if not path_text or url.scheme or url.netloc or path_text.startswith(("/", "\\")):
            errors.append(f"{label}: 请使用随文档交付的相对图片路径")
            continue
        path = (document.parent / path_text).resolve()
        if not path.is_file():
            errors.append(f"{label}: 图片不存在 ({path})")
            continue
        try:
            if path.suffix.lower() == ".svg":
                if ET.parse(path).getroot().tag.split("}")[-1] != "svg":
                    raise ValueError("根元素不是 svg")
            else:
                with Image.open(path) as img:
                    img.verify()
                with Image.open(path) as img:
                    img.load()
        except Exception as exc:
            errors.append(f"{label}: 无法解码图片 ({exc})")
    return count, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args()
    failures = 0
    for document in args.documents:
        count, errors = check_images(document)
        failures += len(errors)
        print(f"{'FAIL' if errors else 'PASS'} {document.name}: {count} 张图片")
        for error in errors:
            print(f"  {error}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
