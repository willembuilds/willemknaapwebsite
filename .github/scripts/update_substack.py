"""Refresh the three article cards on the homepage and the newest one on the speaker page from the Substack RSS feed.

Any problem with the feed stops the script with an error and leaves the page as it is.
intros.json holds hand-picked intro lines per article; other articles use their opening paragraph.
"""
import html, json, pathlib, re, sys, urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

SITE = "https://willemknaap.substack.com"
HERE = pathlib.Path(__file__).parent
PAGE = HERE.parents[1] / "index.html"
SPEAKER = HERE.parents[1] / "ai-spreker" / "index.html"
START, END = "<!-- SUBSTACK:START -->", "<!-- SUBSTACK:END -->"
NL = "januari februari maart april mei juni juli augustus september oktober november december".split()
EN = "January February March April May June July August September October November December".split()
NO_SUBTITLE = re.compile(r"originally published|co-?(written|authored)", re.I)


class Text(HTMLParser):
    """Collects paragraph text and a word count."""
    def __init__(self):
        super().__init__()
        self.paras, self.buf, self.words = [], None, 0

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.buf = []

    def handle_endtag(self, tag):
        if tag == "p" and self.buf is not None:
            self.paras.append(" ".join("".join(self.buf).split()))
            self.buf = None

    def handle_data(self, data):
        self.words += len(data.split())
        if self.buf is not None:
            self.buf.append(data)


def shorten(text, limit=200):
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", text[:limit + 1])]
    return text[:ends[-1]] if ends and ends[-1] > 50 else text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def read(source):
    if source:
        return pathlib.Path(source).read_bytes()
    req = urllib.request.Request(SITE + "/feed", headers={"User-Agent": "willemknaap.com feed reader"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def cards(xml):
    intros = json.loads((HERE / "intros.json").read_text("utf-8"))
    out, slugs = [], []
    for item in ET.fromstring(xml).findall("./channel/item")[:3]:
        get = lambda k: (item.findtext(k) or "").strip()
        title, link, sub = get("title"), get("link"), get("description")
        if not title or not link.startswith(SITE + "/p/"):
            sys.exit(f"Unexpected item in feed: {title!r} {link!r}")
        slug = link.rsplit("/", 1)[1]
        body = Text()
        body.feed(get("{http://purl.org/rss/1.0/modules/content/}encoded"))
        intro = intros.get(slug) or shorten(next((p for p in body.paras if len(p) >= 60), ""))
        if NO_SUBTITLE.search(sub) or sub == intro:
            sub = ""
        d = parsedate_to_datetime(get("pubDate")).astimezone(ZoneInfo("Europe/Amsterdam"))
        nl, en = f"{d.day} {NL[d.month-1]} {d.year}", f"{EN[d.month-1]} {d.day}, {d.year}"
        first = not out
        e = html.escape
        out.append(
            f'<a class="pub-card{" feat" if first else ""} rv" href="{e(link)}" target="_blank" rel="noopener"><div class="pub-meta">'
            + ('<span class="pub-new" data-i18n="pub_new">Nieuwste</span>' if first else "")
            + f'<span data-date-nl="{nl}" data-date-en="{en}">{nl}</span>'
            + (f"<span>{max(1, round(body.words / 225))} min</span>" if body.words else "")
            + f'</div><h3 lang="en">{e(title, quote=False)}</h3>'
            + (f'<p class="pub-sub" lang="en">{e(sub, quote=False)}</p>' if sub else "")
            + (f'<p lang="en">{e(intro, quote=False)}</p>' if intro else "")
            + '<span class="pub-read" data-i18n="pub_read">Lees op Substack →</span></a>')
        slugs.append(slug)
    if len(out) < 3:
        sys.exit("Fewer than three articles in the feed; page left unchanged.")
    return f"<!-- feed: {', '.join(slugs)} -->\n" + "\n".join(out)


def speaker_card(block):
    """The newest card, with the texts in the data-en form the speaker page uses."""
    card = re.search(r'<a class="pub-card feat.*?</a>', block, re.S).group(0)
    card = re.sub(r' data-date-nl="[^"]*" data-date-en="([^"]*)"', r' data-en="\1"', card)
    return (card.replace('data-i18n="pub_new"', 'data-en="Latest"')
                .replace('data-i18n="pub_read"', 'data-en="Read on Substack →"'))


def put(path, block):
    page = path.read_text("utf-8")
    if page.count(START) != 1 or page.count(END) != 1:
        sys.exit(f"Substack markers not found in {path.name}.")
    return page, page.split(START)[0] + START + "\n" + block + "\n" + END + page.split(END)[1]


block = cards(read(sys.argv[1] if len(sys.argv) > 1 else None))
pages = [(PAGE, *put(PAGE, block)), (SPEAKER, *put(SPEAKER, speaker_card(block)))]
changed = [path for path, old, new in pages if new != old]
for path, old, new in pages:
    if new != old:
        path.write_text(new, "utf-8")
print("Updated: " + ", ".join(str(c.relative_to(HERE.parents[1])) for c in changed) if changed else "No new articles.")
