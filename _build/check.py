# -*- coding: utf-8 -*-
"""SEO and link checks for the generated Smart Click Media website.

Usage:  python3 _build/check.py            (run after python3 _build/build.py)
        python3 _build/check.py --report   (also print a per-page table)

Checks every generated HTML page for the basics that search engines and AI tools rely on:
titles, meta descriptions, canonical URLs, one H1, heading order, Open Graph and Twitter tags,
image alt text, structured data (JSON-LD), broken internal links, orphan pages, click depth
and sitemap coverage. Exits with status 1 if it finds an error. Warnings don't fail the run.
Python 3 standard library only.
"""
import json
import os
import re
import sys
from collections import deque
from html.parser import HTMLParser
from urllib.parse import urlparse, unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import content as C  # noqa: E402

SITE = C.SITE_URL.rstrip("/")
SKIP_DIRS = {".git", "_build", "node_modules", "assets"}
TITLE_RANGE = (50, 60)       # characters; Google shows roughly 50 to 60
DESC_RANGE = (140, 160)      # characters; Google shows roughly 140 to 160
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = None
        self._in_title = False
        self.metas = {}
        self.links = []          # (rel, href)
        self.anchors = []        # (href, text)
        self.imgs = []           # attrs dicts
        self.headings = []       # (level, text)
        self.ld = []             # raw JSON-LD strings
        self.lang = None
        self._ld_buf = None
        self._h = None
        self._a = None
        self._main_depth = 0
        self.main_text = []
        self.in_main = False
        self.tags = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.add(tag)
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title":
            self._in_title = True
            self.title = ""
        elif tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.metas.setdefault(key.lower(), []).append(a.get("content", ""))
        elif tag == "link":
            self.links.append(((a.get("rel") or "").lower(), a.get("href", ""), a))
        elif tag == "a":
            self._a = [a.get("href"), "", a]
        elif tag == "img":
            self.imgs.append(a)
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._h = [int(tag[1]), ""]
        elif tag == "script" and a.get("type") == "application/ld+json":
            self._ld_buf = ""
        elif tag == "main":
            self.in_main = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._a is not None:
            self.anchors.append((self._a[0], self._a[1].strip(), self._a[2]))
            self._a = None
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self._h is not None:
            self.headings.append((self._h[0], re.sub(r"\s+", " ", self._h[1]).strip()))
            self._h = None
        elif tag == "script" and self._ld_buf is not None:
            self.ld.append(self._ld_buf)
            self._ld_buf = None
        elif tag == "main":
            self.in_main = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._ld_buf is not None:
            self._ld_buf += data
            return
        if self._a is not None:
            self._a[1] += data
        if self._h is not None:
            self._h[1] += data
        if self.in_main:
            self.main_text.append(data)


def url_for(path):
    """Public URL path for a generated file path (relative to ROOT)."""
    path = path.replace(os.sep, "/")
    if path == "index.html":
        return "/"
    if path.endswith("/index.html"):
        return "/" + path[:-len("index.html")]
    return "/" + path


def file_for(url_path):
    """Generated file that serves a URL path, or None."""
    p = unquote(url_path)
    if p.endswith("/"):
        p += "index.html"
    p = p.lstrip("/")
    full = os.path.join(ROOT, p)
    if os.path.isfile(full):
        return p
    if os.path.isfile(os.path.join(full, "index.html")):
        return p.rstrip("/") + "/index.html"
    return None


def resolve(page_url, href):
    """Absolute URL path for an internal href on page_url, or None for external/special links."""
    if not href or href.startswith(("mailto:", "tel:", "javascript:", "data:", "#", "sms:")):
        return None
    u = urlparse(href)
    if u.scheme in ("http", "https"):
        if href.startswith(SITE + "/") or href == SITE:
            return u.path or "/"
        return None
    if u.scheme:
        return None
    base = page_url if page_url.endswith("/") else page_url.rsplit("/", 1)[0] + "/"
    if u.path.startswith("/"):
        path = u.path
    else:
        parts = (base + u.path).split("/")
        out = []
        for seg in parts:
            if seg == "..":
                if len(out) > 1:
                    out.pop()
            elif seg != ".":
                out.append(seg)
        path = "/".join(out)
    return path or "/"


def norm(url_path):
    """Canonical form of a page URL path: /x/index.html -> /x/."""
    if url_path.endswith("/index.html"):
        return url_path[:-len("index.html")]
    if url_path == "/index.html":
        return "/"
    return url_path


def main():
    report = "--report" in sys.argv
    errors, warns = [], []
    pages = {}
    for dp, dns, fns in os.walk(ROOT):
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in fns:
            if fn.endswith(".html"):
                rel = os.path.relpath(os.path.join(dp, fn), ROOT)
                p = Page()
                with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                    p.feed(f.read())
                pages[url_for(rel)] = p

    # sitemap
    sm_urls = []
    sm_path = os.path.join(ROOT, "sitemap.xml")
    if os.path.exists(sm_path):
        with open(sm_path, encoding="utf-8") as f:
            sm = f.read()
        sm_urls = re.findall(r"<loc>([^<]+)</loc>", sm)
        if len(re.findall(r"<lastmod>\d{4}-\d{2}-\d{2}</lastmod>", sm)) != len(sm_urls):
            errors.append("sitemap.xml: every <url> needs a <lastmod> date")
    else:
        errors.append("sitemap.xml is missing")
    sm_paths = {urlparse(u).path for u in sm_urls}

    robots = ""
    if os.path.exists(os.path.join(ROOT, "robots.txt")):
        with open(os.path.join(ROOT, "robots.txt"), encoding="utf-8") as f:
            robots = f.read()
        if "Sitemap: %s/sitemap.xml" % SITE not in robots:
            errors.append("robots.txt doesn't reference the sitemap")
        if re.search(r"(?im)^disallow:\s*/\s*$", robots):
            errors.append("robots.txt blocks the whole site for at least one crawler")
    else:
        errors.append("robots.txt is missing")

    titles, descs = {}, {}
    inbound = {u: set() for u in pages}
    graph = {u: set() for u in pages}
    indexable = set()
    rows = []
    for u, p in sorted(pages.items()):
        noindex = any("noindex" in c for c in p.metas.get("robots", []))
        is404 = u == "/404.html"
        if not noindex:
            indexable.add(u)
        where = u
        if p.lang is None:
            errors.append("%s: <html> has no lang attribute" % where)
        if not p.metas.get("viewport"):
            errors.append("%s: no viewport meta tag" % where)
        t = (p.title or "").strip()
        d = (p.metas.get("description") or [""])[0].strip()
        if not t:
            errors.append("%s: missing <title>" % where)
        if not d:
            errors.append("%s: missing meta description" % where)
        if not is404 and not noindex:
            titles.setdefault(t, []).append(u)
            descs.setdefault(d, []).append(u)
            if not TITLE_RANGE[0] <= len(t) <= TITLE_RANGE[1]:
                warns.append("%s: title is %d characters: %s" % (where, len(t), t))
            if not DESC_RANGE[0] <= len(d) <= DESC_RANGE[1]:
                warns.append("%s: description is %d characters" % (where, len(d)))
        canon = [h for rel, h, _ in p.links if rel == "canonical"]
        if not is404:
            if len(canon) != 1:
                errors.append("%s: expected one canonical link, found %d" % (where, len(canon)))
            elif canon[0] != SITE + u:
                errors.append("%s: canonical %s doesn't match the page URL %s" % (where, canon[0], SITE + u))
            for key in ("og:title", "og:description", "og:url", "og:image", "og:type", "twitter:card", "twitter:title",
                        "twitter:description", "twitter:image"):
                if not p.metas.get(key):
                    errors.append("%s: missing %s" % (where, key))
            img = (p.metas.get("og:image") or [""])[0]
            if img.lower().endswith(".svg"):
                errors.append("%s: og:image is an SVG, which social networks don't show" % where)
        h1s = [h for h in p.headings if h[0] == 1]
        if len(h1s) != 1:
            errors.append("%s: %d <h1> elements (expected exactly 1)" % (where, len(h1s)))
        prev = 0
        for lvl, txt in p.headings:
            if prev and lvl > prev + 1:
                warns.append("%s: heading jumps from h%d to h%d at \"%s\"" % (where, prev, lvl, txt[:50]))
            prev = lvl
        for im in p.imgs:
            if "alt" not in im:
                errors.append("%s: <img src=%s> has no alt attribute" % (where, im.get("src")))
            if not (im.get("width") and im.get("height")):
                warns.append("%s: <img src=%s> has no width/height" % (where, im.get("src")))
        for tag in ("header", "nav", "main", "footer"):
            if tag not in p.tags:
                warns.append("%s: no <%s> element" % (where, tag))
        # structured data
        for raw in p.ld:
            try:
                data = json.loads(raw)
            except ValueError as e:
                errors.append("%s: JSON-LD doesn't parse: %s" % (where, e))
                continue
            for item in (data if isinstance(data, list) else [data]):
                if "@type" not in item:
                    errors.append("%s: JSON-LD block without @type" % where)
                if item.get("@type") == "FAQPage" and not item.get("mainEntity"):
                    errors.append("%s: FAQPage without questions" % where)
                if item.get("@type") == "BreadcrumbList":
                    for li in item.get("itemListElement", []):
                        if not str(li.get("item", "")).startswith(SITE):
                            errors.append("%s: breadcrumb item without a full URL" % where)
        # links
        for href, text, attrs in p.anchors:
            target = resolve(u, href)
            if target is None:
                continue
            if file_for(target) is None:
                errors.append("%s: broken internal link %s" % (where, href))
                continue
            if target.endswith("/index.html") or target == "/index.html":
                warns.append("%s: link %s points at index.html instead of the clean URL" % (where, href))
            t2 = norm(target)
            if t2 in pages and t2 != u:
                inbound[t2].add(u)
                graph[u].add(t2)
            if not text.strip() and not attrs.get("aria-label"):
                warns.append("%s: link %s has no text" % (where, href))
        for rel, href, attrs in p.links:
            if rel in ("stylesheet", "icon", "manifest", "apple-touch-icon", "preload"):
                target = resolve(u, href)
                if target and file_for(target.split("?")[0]) is None:
                    errors.append("%s: missing file for <link rel=%s href=%s>" % (where, rel, href))
        for im in p.imgs:
            target = resolve(u, im.get("src", ""))
            if target and file_for(target) is None:
                errors.append("%s: missing image %s" % (where, im.get("src")))
        words = len(re.findall(r"[A-Za-z0-9’']+", " ".join(p.main_text)))
        rows.append((u, len(t), len(d), len(h1s), words))

    for t, us in titles.items():
        if len(us) > 1:
            errors.append("Duplicate title \"%s\" on %s" % (t, ", ".join(us)))
    for d, us in descs.items():
        if len(us) > 1:
            errors.append("Duplicate description on %s" % ", ".join(us))
    for u in sorted(indexable):
        if u not in sm_paths and u != "/404.html":
            errors.append("%s is indexable but missing from sitemap.xml" % u)
    for path in sorted(sm_paths):
        if path not in pages:
            errors.append("sitemap.xml lists %s, which doesn't exist" % path)
        elif path not in indexable:
            errors.append("sitemap.xml lists %s, which is noindex" % path)
    # orphans and click depth from the home page
    depth = {"/": 0}
    q = deque(["/"])
    while q:
        cur = q.popleft()
        for nxt in graph.get(cur, ()):
            if nxt not in depth:
                depth[nxt] = depth[cur] + 1
                q.append(nxt)
    for u in sorted(indexable):
        if u == "/":
            continue
        if not inbound.get(u):
            errors.append("%s is an orphan page (no internal links point to it)" % u)
        elif u not in depth:
            errors.append("%s can't be reached from the home page" % u)
        elif depth[u] > 3:
            warns.append("%s is %d clicks from the home page" % (u, depth[u]))

    if report:
        print("%-62s %5s %5s %3s %6s %5s %3s" % ("page", "title", "desc", "h1", "words", "links", "dep"))
        for u, tl, dl, h1, w in rows:
            print("%-62s %5d %5d %3d %6d %5d %3s" % (u, tl, dl, h1, w, len(inbound.get(u, ())), depth.get(u, "-")))
        print()
    for w in warns:
        print("WARN  " + w)
    for e in errors:
        print("ERROR " + e)
    print("%d pages checked, %d indexable, %d in sitemap: %d errors, %d warnings"
          % (len(pages), len(indexable), len(sm_urls), len(errors), len(warns)))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
