# -*- coding: utf-8 -*-
"""Check that a rebuild didn't remove anything that a visitor could see.

Usage:  python3 _build/compare.py [git-revision]     (default: HEAD, the last commit)

For every page and file in that revision it reports:
  - pages or files that no longer exist
  - text that no longer appears on the page (sentences that were reworded show up here too). Short pieces of text
    (headings, labels, list items of up to three words) must still exist as a piece of their own, and every copy counts,
    so deleting one of two identical cards is caught
  - links that are no longer on the page, counted by copy (removing a footer link is caught even when the menu has
    the same link)
  - pictures that are no longer on the page, and alt text that was removed or emptied
  - questions that are no longer in the page's FAQ structured data
  - a <title> or meta description that was emptied
Reworded titles and meta descriptions are listed as "changed" for review but don't count as missing.
Links are compared by where they lead, so "../seo/index.html" and "/services/seo/" count as the same link.
Exit code 1 if anything is missing. Python 3 standard library only.
"""
import json
import os
import re
import subprocess
import sys
from collections import Counter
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
        self.segments, self.links, self.imgs = [], [], {}
        self.title, self.description, self.in_title, self.in_ld, self.ld, self.faq_qs = None, None, False, False, [], []

    def flush(self):
        t = norm_text("".join(self.buf))
        if t:
            self.segments.append(t)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and a.get("type") == "application/ld+json":
            self.in_ld = True
        if tag == "title":
            self.in_title, self.title = True, ""
            return
        if tag == "meta" and a.get("name") == "description":
            self.description = norm_text(a.get("content") or "")
        if tag in SKIP:
            self.skip += 1
            return
        if tag in BLOCK:
            self.flush()
        if tag == "a" and a.get("href"):
            self.links.append(norm_url(self.path, a["href"]))
        if tag in ("img", "source") and a.get("src"):
            self.imgs[norm_url(self.path, a["src"])] = norm_text(a.get("alt") or "") if tag == "img" else None
        if tag in ("input", "textarea") and a.get("placeholder"):
            self.segments.append(norm_text(a["placeholder"]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in SKIP:
            self.skip -= 1

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            self.title = norm_text(self.title)
            return
        if tag == "script" and self.in_ld:
            self.in_ld = False
            self.read_ld("".join(self.ld))
            self.ld = []
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag in BLOCK:
            self.flush()

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif self.in_ld:
            self.ld.append(data)
        elif not self.skip:
            self.buf.append(data)

    def read_ld(self, text):
        try:
            data = json.loads(text)
        except ValueError:
            return
        for block in data if isinstance(data, list) else [data]:
            if isinstance(block, dict) and block.get("@type") == "FAQPage":
                self.faq_qs += [norm_text(q.get("name", "")) for q in block.get("mainEntity", []) if isinstance(q, dict)]


def parse(path, html):
    head, _, body = html.partition("<body")
    p = Extract(path)
    p.feed(head)  # the head gives the title, meta description and structured data; its text isn't page text
    p.buf, p.segments = [], []
    p.feed("<body" + body if body else head)
    p.flush()
    p.close()
    return p


def gone_segments(old, new):
    """Text from the old page that the new page lacks. Every copy counts. Pieces of up to three words must still be a
    piece of their own; longer pieces may have been merged with neighbouring text or split by new markup."""
    whole = "\n".join(new.segments)
    have = Counter(new.segments)
    gone = []
    for t, n in Counter(old.segments).items():
        found = have[t] if len(t.split()) <= 3 else max(have[t], whole.count(t))
        gone += [t] * max(0, n - found)
    return gone


def git(*args):
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, check=True).stdout


def main():
    rev = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    files = git("ls-tree", "-r", "--name-only", rev).decode("utf-8").splitlines()
    problems, changes = 0, []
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
        gone_text = gone_segments(old, new)
        gone_links = sorted((Counter(old.links) - Counter(new.links)).elements())
        gone_imgs = sorted(set(old.imgs) - set(new.imgs))
        gone_alts = sorted(i for i, alt in old.imgs.items() if alt and i in new.imgs and not new.imgs[i])
        gone_qs = sorted((Counter(old.faq_qs) - Counter(new.faq_qs)).elements())
        gone_head = [n for n, o, w in (("title", old.title, new.title), ("meta description", old.description, new.description)) if o and not w]
        changed = [(n, o, w) for n, o, w in (("title", old.title, new.title), ("description", old.description, new.description)) if o and w and o != w]
        if gone_text or gone_links or gone_imgs or gone_alts or gone_qs or gone_head:
            print("\n== %s" % f)
            for t in gone_text:
                print("  text   %s" % t)
            for l in gone_links:
                print("  link   %s" % l)
            for i in gone_imgs:
                print("  image  %s" % i)
            for i in gone_alts:
                print("  alt    %s (alt text was removed)" % i)
            for q in gone_qs:
                print("  faq    %s (no longer in the FAQ structured data)" % q)
            for n in gone_head:
                print("  head   the %s is empty" % n)
            problems += len(gone_text) + len(gone_links) + len(gone_imgs) + len(gone_alts) + len(gone_qs) + len(gone_head)
        for n, o, w in changed:
            changes.append("%s  %s\n    was  %s\n    now  %s" % (f, n, o, w))
    if changes:
        print("\nChanged titles and descriptions (reworded, not missing; check they still say everything they need to):")
        print("\n".join(changes))
    print("\n%d item(s) from %s are missing from the current build" % (problems, rev))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
