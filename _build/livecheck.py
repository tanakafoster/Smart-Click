# -*- coding: utf-8 -*-
"""Check the live website against the files committed in this repository.

Usage:  python3 _build/livecheck.py                 (checks SITE_URL from _build/content.py)
        python3 _build/livecheck.py --json out.json (also saves every result)

Run it a minute or two after a push to main, once Vercel shows the deployment as ready. It asks the live site for
every page in its sitemap and every CSS, JS, font and image file the pages use, without following redirects, and
reports anything that is not exactly the committed file. It also checks the redirects (/index.html, missing trailing
slashes, http:// and the other host names), that missing pages answer 404 with 404.html, the caching and security
headers set in vercel.json, and that nothing sends a noindex header. Exits with status 1 if it finds a problem.
Python 3 standard library plus the curl command (built into macOS, Windows 10 and later, and most Linux systems).
"""
import atexit
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import content as C  # noqa: E402

BASE = C.SITE_URL.rstrip("/")
HOST = urlparse(BASE).netloc
TMP = tempfile.mkdtemp(prefix="livecheck-")
atexit.register(shutil.rmtree, TMP, True)  # remove the downloaded copies when done
PROXY = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
problems = []
notes = []


def fetch(url, head=False):
    """One request, no redirects followed. Returns status, headers (lower case) and body."""
    if not url.startswith("http"):
        url = BASE + url
    key = hashlib.md5((url + str(head)).encode()).hexdigest()
    bodyf, headf = os.path.join(TMP, key + ".b"), os.path.join(TMP, key + ".h")
    cmd = ["curl", "-sS", "--max-time", "40", "--compressed", "-o", bodyf, "-D", headf, "-w", "%{http_code} %{http_version}"]
    if head:
        cmd.append("-I")
    if url.startswith("http://") and PROXY:
        cmd += ["--proxytunnel", "-x", PROXY]  # behind an HTTPS-only proxy, reach port 80 through a tunnel
    cmd.append(url)
    for _ in range(3):
        p = subprocess.run(cmd, capture_output=True, text=True)
        # try again only after a dropped connection or a timeout, never after a refusal (403 or 407 from a proxy)
        if p.returncode == 0 or p.returncode not in (7, 28, 52, 55, 56) or re.search(r"\b40[37]\b", p.stderr or ""):
            break
    if p.returncode != 0:
        return {"url": url, "error": (p.stderr or "").strip()[:200] or "curl exit %d" % p.returncode}
    code, version = p.stdout.split()
    blocks = [b for b in re.split(r"\r?\n\r?\n", open(headf, encoding="latin-1").read()) if b.strip()]
    headers = {}
    for line in (blocks[-1].splitlines()[1:] if blocks else []):
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    body = open(bodyf, "rb").read() if os.path.exists(bodyf) else b""
    return {"url": url, "status": int(code), "version": version, "headers": headers, "body": body}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def repo_file(path):
    path = urlparse(path).path
    return os.path.join(ROOT, (path + "index.html" if path.endswith("/") else path).lstrip("/"))


def same_as_repo(path, body):
    f = repo_file(path)
    return os.path.isfile(f) and digest(open(f, "rb").read()) == digest(body)


# Pages: every address in the live sitemap must answer 200 with the committed file
sitemap = fetch("/sitemap.xml")
if sitemap.get("status") != 200:
    print("Could not read %s/sitemap.xml: %s" % (BASE, sitemap.get("error") or sitemap.get("status")))
    sys.exit(1)
if not same_as_repo("/sitemap.xml", sitemap["body"]):
    problems.append("sitemap.xml on the live site is not the committed file (is the latest deployment live?)")
locs = re.findall(r"<loc>(.*?)</loc>", sitemap["body"].decode("utf-8", "replace"))
for loc in locs:
    if urlparse(loc).netloc != HOST:
        problems.append("sitemap lists an address on another host: " + loc)


def check_page(loc):
    path = urlparse(loc).path
    r = fetch(path)
    if "error" in r:
        return path, ["%s: %s" % (path, r["error"])]
    out = []
    text = r["body"].decode("utf-8", "replace")
    if r["status"] != 200:
        out.append("%s answers %s" % (path, r["status"]))
    elif not same_as_repo(path, r["body"]):
        out.append("%s is not the committed file" % path)
    canonical = re.findall(r'<link rel="canonical" href="([^"]+)"', text)
    if canonical != [BASE + path]:
        out.append("%s canonical is %s" % (path, canonical))
    if "noindex" in r["headers"].get("x-robots-tag", ""):
        out.append("%s sends X-Robots-Tag: %s" % (path, r["headers"]["x-robots-tag"]))
    for k in ("x-content-type-options", "referrer-policy", "x-frame-options", "permissions-policy", "strict-transport-security"):
        if k not in r["headers"]:
            out.append("%s has no %s header" % (path, k))
    if not fetch(path, head=True).get("headers", {}).get("content-encoding"):
        out.append("%s is sent uncompressed" % path)
    return path, out


with ThreadPoolExecutor(4) as pool:
    for path, found in pool.map(check_page, locs):
        problems.extend(found)

# Files: every local CSS, JS, font, image and icon the pages use
refs = {"/robots.txt", "/llms.txt", "/site.webmanifest", "/favicon.ico"}
for folder, dirs, files in os.walk(ROOT):
    dirs[:] = [d for d in dirs if not d.startswith((".", "_")) and d != "node_modules"]
    for name in files:
        if not name.endswith(".html"):
            continue
        full = os.path.join(folder, name)
        page_url = BASE + "/" + os.path.relpath(full, ROOT).replace(os.sep, "/").replace("index.html", "")
        text = open(full, encoding="utf-8").read()
        found = re.findall(r'(?:href|src|content)="([^"#]+)"', text)
        for srcset in re.findall(r'srcset="([^"]+)"', text):
            found += [part.strip().split(" ")[0] for part in srcset.split(",")]
        for ref in found:
            u = urlparse(urljoin(page_url, html.unescape(ref)))
            if u.netloc == HOST and re.search(r"\.(css|js|woff2|png|jpe?g|webp|avif|gif|svg|ico|webmanifest|txt|xml)$", u.path):
                refs.add(u.path + ("?" + u.query if u.query else ""))
css = open(os.path.join(ROOT, "assets", "css", "styles.css"), encoding="utf-8").read()
for ref in re.findall(r"url\(['\"]?([^)'\"]+)['\"]?\)", css):
    if not ref.startswith("data:"):
        refs.add(urlparse(urljoin(BASE + "/assets/css/styles.css", ref)).path)
for icon in json.load(open(os.path.join(ROOT, "site.webmanifest"))).get("icons", []):
    refs.add(urlparse(urljoin(BASE + "/", icon["src"])).path)

CACHE = [(r"^/assets/(css|js)/", "public, max-age=31536000, immutable"), (r"^/assets/fonts/", "public, max-age=2592000"),
         (r"^/assets/img/", "public, max-age=604800"), (r"^/(favicon\.ico|site\.webmanifest)$", "public, max-age=86400")]


def check_file(ref):
    r = fetch(ref)
    path = urlparse(ref).path
    if "error" in r:
        return ["%s: %s" % (ref, r["error"])]
    out = []
    if r["status"] != 200:
        out.append("%s answers %s" % (ref, r["status"]))
    elif not same_as_repo(path, r["body"]):
        out.append("%s is not the committed file" % ref)
    for pattern, want in CACHE:
        if re.search(pattern, path) and r["headers"].get("cache-control") != want:
            out.append("%s Cache-Control is %r, vercel.json sets %r" % (ref, r["headers"].get("cache-control"), want))
    if path == "/llms.txt" and r["headers"].get("content-type") != "text/plain; charset=utf-8":
        out.append("/llms.txt Content-Type is %r" % r["headers"].get("content-type"))
    return out


with ThreadPoolExecutor(4) as pool:
    for found in pool.map(check_file, sorted(refs)):
        problems.extend(found)

# Redirects on the site itself: one hop each, query strings kept
deep = sorted((urlparse(l).path for l in locs if urlparse(l).path.count("/") > 2), key=len)[:1] or ["/services/"]
tests = [("/index.html", 301, "/"), ("/?utm_source=livecheck", 200, None)]
for path in sorted({urlparse(l).path for l in locs if urlparse(l).path != "/"})[:3] + deep:
    tests += [(path + "index.html", 301, path), (path.rstrip("/"), 308, path), (path + "index.html?utm_source=livecheck", 301, path + "?utm_source=livecheck")]
for path, want, location in tests:
    r = fetch(path)
    got = r.get("headers", {}).get("location")
    if r.get("status") != want or (location and got not in (location, BASE + location)):
        problems.append("%s answers %s %s, expected %s %s" % (path, r.get("status"), got or "", want, location or ""))
    elif want == 200 and not same_as_repo(path, r["body"]):
        problems.append("%s is not the committed file" % path)

# Missing pages: 404 with the site's own 404 page
for path in ("/livecheck-missing-page/", "/assets/img/livecheck-missing.webp"):
    r = fetch(path)
    if r.get("status") != 404 or not same_as_repo("/404.html", r.get("body", b"")):
        problems.append("%s answers %s, expected 404 with 404.html" % (path, r.get("status")))

# Other addresses for the same site must redirect to the same page on SITE_URL
others = ["http://" + HOST, "https://www." + HOST]
vercel = json.load(open(os.path.join(ROOT, "vercel.json")))
for rule in vercel.get("redirects", []):
    for cond in rule.get("has", []):
        if cond.get("type") == "host" and "https://" + cond["value"] not in others:
            others.append("https://" + cond["value"])
for origin in others:
    for path in ("/", "/services/"):
        r = fetch(origin + path)
        if "error" in r or (r.get("status") == 403 and not r.get("headers", {}).get("server", "").lower().startswith("vercel")):
            notes.append("could not reach %s%s from here (%s)" % (origin, path, r.get("error") or "blocked by a proxy"))
            continue
        loc = r.get("headers", {}).get("location", "")
        if r.get("status") not in (301, 308) or loc != BASE + path:
            problems.append("%s%s answers %s %s, expected a redirect to %s%s" % (origin, path, r.get("status"), loc, BASE, path))

print("%d pages, %d files and %d redirect checks on %s" % (len(locs), len(refs), len(tests) + 2 + 2 * len(others), BASE))
for n in notes:
    print("Note:", n)
for p in problems:
    print("Problem:", p)
print("No problems found." if not problems else "%d problem(s) found." % len(problems))
if "--json" in sys.argv:
    out = sys.argv[sys.argv.index("--json") + 1]
    json.dump({"base": BASE, "pages": len(locs), "files": len(refs), "problems": problems, "notes": notes}, open(out, "w"), indent=1)
sys.exit(1 if problems else 0)
