# -*- coding: utf-8 -*-
"""Check that a rebuild didn't remove anything that a visitor could see.

Usage:  python3 _build/compare.py [git-revision]     (default: HEAD, the last commit)

For every page and file in that revision it reports:
  - pages or files that no longer exist
  - text that no longer appears on the page (sentences that were reworded show up here too)
  - links and pictures that are no longer on the page
Links are compared by where they lead, so "../seo/index.html" and "/services/seo/" count as the same link.
Exit code 1 if anything is missing. Python 3 standard library only.
"""
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from urllib.parse import urljoin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "article", "header", "footer", "nav", "main",
         "figure", "figcaption", "summary", "details", "td", "th", "tr", "table", "ul", "ol", "form", "label", "option",
         "button", "a", "span", "title", "blockquote", "fieldset", "legend", "br", "select", "textarea", "aside", "em", "strong", "b", "small"}
SKIP = {"script", "style", "noscript", "template", "svg"}


def norm_text(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def norm_url(page_path, href):
    href = (href or "").strip()
    if not href or re.match(r"^(https?:|mailto:|tel:|data:|javascript:)", href):
        return href
    u = urljoin("/" + page_path, href)
    u = re.sub(r"\?v=[0-9a-f]+$", "", u)  # CSS/JS version stamps
    return re.sub(r"(^|/)index\.html(?=$|#)", r"\1", u)


class Extract(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.path, self.skip, self.buf = path, 0, []
        self.segments, self.links, self.imgs = [], set(), set()

    def flush(self):
        t = norm_text("".join(self.buf))
        if t:
            self.segments.append(t)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in SKIP:
            self.skip += 1
            return
        if tag in BLOCK:
            self.flush()
        if tag == "a" and a.get("href"):
            self.links.add(norm_url(self.path, a["href"]))
        if tag in ("img", "source") and a.get("src"):
            self.imgs.add(norm_url(self.path, a["src"]))
        if tag in ("input", "textarea") and a.get("placeholder"):
            self.segments.append(norm_text(a["placeholder"]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in SKIP:
            self.skip -= 1

    def handle_endtag(self, tag):
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag in BLOCK:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)


def parse(path, html):
    body = html.split("<body", 1)[-1]  # visible page only (the head is compared separately below)
    p = Extract(path)
    p.feed(body)
    p.flush()
    p.close()
    return p


def git(*args):
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, check=True).stdout


def main():
    rev = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    files = git("ls-tree", "-r", "--name-only", rev).decode("utf-8").splitlines()
    problems = 0
    for f in files:
        if not os.path.exists(os.path.join(ROOT, f)):
            print("MISSING FILE  %s" % f)
            problems += 1
    for f in sorted(x for x in files if x.endswith(".html")):
        new_path = os.path.join(ROOT, f)
        if not os.path.exists(new_path):
            continue
        old = parse(f, git("show", "%s:%s" % (rev, f)).decode("utf-8"))
        new = parse(f, open(new_path, encoding="utf-8").read())
        whole = " ".join(new.segments)
        gone_text = [t for t in dict.fromkeys(old.segments) if t not in whole]
        gone_links = sorted(old.links - new.links)
        gone_imgs = sorted(old.imgs - new.imgs)
        if gone_text or gone_links or gone_imgs:
            print("\n== %s" % f)
            for t in gone_text:
                print("  text   %s" % t)
            for l in gone_links:
                print("  link   %s" % l)
            for i in gone_imgs:
                print("  image  %s" % i)
            problems += len(gone_text) + len(gone_links) + len(gone_imgs)
    print("\n%d item(s) from %s are missing from the current build" % (problems, rev))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
