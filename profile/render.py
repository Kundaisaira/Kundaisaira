#!/usr/bin/env python3
"""
profile/render.py - builds every animated SVG card of the GitHub profile README.

    python profile/render.py              # animated cards  -> profile/cards/*.svg
    STATIC=1 python profile/render.py     # final frame only (no CSS animation, no SMIL)

Every card is a single self-contained SVG that works inside GitHub's image sandbox:
no JavaScript, one inline <style> block (CSS keyframes) plus SMIL, fonts subset to the exact
characters each card uses and embedded as base64 WOFF, text measured from the font's hmtx.
Edit CONFIG below to change anything personal.
"""
import base64, datetime as dt, io, json, math, os, random, re, sys, urllib.request
from collections import defaultdict
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "cards"
CACHE = ROOT / ".cache"
STATIC = os.environ.get("STATIC") == "1"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
TODAY = dt.date.today()

# ----------------------------------------------------------------------------- CONFIG
CONFIG = dict(
    login="Kundaisaira",
    name="Kundai Saira",
    roles=["Student", "Front-end Developer", "UI/UX Designer", "Problem Solver"],
    college="Lovely Professional University",
    years="2026\u20132029",
    location="India",
    learning=["C", "Java", "JavaScript", "React", "Node.js"],
    skills=["HTML", "CSS", "Figma"],
    status="learning React & Node.js",
    leetcode="kundaisaira",
    # About-me chat. Edit freely: (question, answer) pairs.
    chat=[
        ("Hey! Who are you?", "I'm Kundai Saira, a student at Lovely Professional University (2026\u20132029)."),
        ("What are you learning right now?", "C, Java, JavaScript, React and Node.js. One small project at a time."),
        ("What are you already good at?", "HTML, CSS and Figma. I like turning a rough sketch into a clean screen."),
        ("What's next?", "Shipping projects, learning in public and finding good people to build with."),
    ],
    # Link buttons: (label, url, icon slug). Add a 7th here (e.g. a portfolio) and it appears automatically.
    links=[
        ("Email", "mailto:kundaisaira0@gmail.com", "gmail"),
        ("LinkedIn", "https://www.linkedin.com/in/kundai-saira/", "linkedin"),
        ("GitHub", "https://github.com/Kundaisaira", "github"),
        ("LeetCode", "https://leetcode.com/u/kundaisaira/", "leetcode"),
        ("Figma", "https://www.figma.com/@kundai", "figma"),
        ("GeeksforGeeks", "https://www.geeksforgeeks.org/user/kundaisaira/", "geeksforgeeks"),  # TODO: check this URL
    ],
    # Competitive / practice platforms. 'goal' draws a progress bar when a number is available.
    platforms=[
        dict(key="leetcode", name="LeetCode", icon="leetcode", color="tang", url="https://leetcode.com/u/kundaisaira/",
             handle="@kundaisaira", unit="problems solved", goal=None, tag="DSA practice"),
        dict(key="figma", name="Figma", icon="figma", color="blush", url="https://www.figma.com/@kundai",
             handle="@kundai", unit=None, value=None, tag="UI & product design"),
        dict(key="gfg", name="GeeksforGeeks", icon="geeksforgeeks", color="sage",
             url="https://www.geeksforgeeks.org/user/kundaisaira/", handle="@kundaisaira", unit=None, value=None,
             tag="C, Java & core CS practice"),
    ],
    sample_projects=[
        ("portfolio-website", "Personal site built with HTML, CSS and JavaScript. Fast, responsive, no frameworks.", "JavaScript", ["html5", "css", "javascript"]),
        ("task-board-react", "A small kanban board in React with drag-and-drop and local persistence.", "JavaScript", ["react", "javascript", "css"]),
        ("figma-ui-kit", "A reusable UI kit and design tokens exported from Figma to CSS variables.", "CSS", ["figma", "css", "html5"]),
        ("dsa-in-c-and-java", "Data-structure and algorithm practice in C and Java, with notes per topic.", "C", ["c", "openjdk", "git"]),
    ],
)
LOGIN = CONFIG["login"]

# ----------------------------------------------------------------------------- palette
BG, BORDER, TEXT, MUTED = "#0F1012", "#26292E", "#F3EEE6", "#A29C94"
TANG, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
INK = "#1A1410"  # dark text on solid accent fills
ACC = {"tang": TANG, "butter": BUTTER, "sage": SAGE, "blush": BLUSH}
PANEL = "#17191C"

BRAND = dict(
    html5="#E34F26", css="#1572B6", javascript="#F7DF1E", typescript="#3178C6", react="#61DAFB", nextdotjs="#000000",
    tailwindcss="#06B6D4", vite="#FFC517", sass="#CC6699", jquery="#0769AD", figma="#F24E1E", framer="#0055FF",
    c="#3A6EA5", cplusplus="#00599C", openjdk="#ED8B00", python="#3776AB", nodedotjs="#5FA04E", express="#000000",
    mongodb="#47A248", mysql="#4479A1", postgresql="#4169E1", firebase="#F57C00", supabase="#3FCF8E", sqlite="#003B57",
    git="#F05032", github="#181717", githubactions="#2088FF", docker="#2496ED", postman="#FF6C37", npm="#CB3837",
    vercel="#000000", netlify="#00AD9F", linux="#FCC624", notion="#000000", leetcode="#FFA116", geeksforgeeks="#2F8D46",
    gmail="#EA4335", linkedin="#0A66C2",
)
LANG_ICON = {"JavaScript": "javascript", "HTML": "html5", "CSS": "css", "Java": "openjdk", "C": "c", "C++": "cplusplus",
             "Python": "python", "TypeScript": "typescript", "SCSS": "sass"}


# ----------------------------------------------------------------------------- tiny helpers
def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def hx(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def rgb(t):
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(v))) for v in t)


def mix(a, b, t):
    A, B = hx(a), hx(b)
    return rgb([A[i] + (B[i] - A[i]) * t for i in range(3)])


def lighten(c, t):
    return mix(c, "#FFFFFF", t)


def darken(c, t):
    return mix(c, "#000000", t)


def lum(c):
    r, g, b = [v / 255 for v in hx(c)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def fit_color(c):
    """brand colour that stays readable on a cream ball"""
    return darken(c, 0.35) if lum(c) > 0.55 else c


def fmt_n(n):
    return f"{int(n):,}"


def fmt_d(d):
    return d.strftime("%b ") + str(d.day) + d.strftime(", %Y")


def warn(*a):
    print("[render]", *a, file=sys.stderr)


def http(url, data=None, headers=None, timeout=30):
    h = {"User-Agent": "Mozilla/5.0 (profile-cards)"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ----------------------------------------------------------------------------- fonts
FONT_SPEC = {("b", 500): ("bricolage-grotesque", 500), ("b", 700): ("bricolage-grotesque", 700),
             ("b", 800): ("bricolage-grotesque", 800), ("m", 400): ("fragment-mono", 400)}
FALLBACK_FONTS = {"b": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
                  "m": ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]}
FONT_FALLBACK_USED = []


class Font:
    def __init__(self, path):
        self.path = path
        t = TTFont(path)
        self.cmap, self.hmtx, self.upem = t.getBestCmap(), t["hmtx"], t["head"].unitsPerEm

    def adv(self, ch):
        g = self.cmap.get(ord(ch))
        return self.hmtx[g][0] / self.upem if g else 0.5

    def width(self, text, size, ls=0):
        return sum(self.adv(c) for c in text) * size + ls * len(text)

    def woff_b64(self, chars):
        o = subset.Options()
        o.flavor, o.hinting, o.layout_features, o.name_IDs, o.notdef_outline = "woff", False, ["kern"], [], True
        o.drop_tables = list(o.drop_tables) + ["FFTM"]
        f = TTFont(self.path)
        s = subset.Subsetter(o)
        s.populate(text="".join(sorted(set(chars) | {" "})))
        s.subset(f)
        buf = io.BytesIO()
        f.flavor = "woff"
        f.save(buf)
        return base64.b64encode(buf.getvalue()).decode()


_FONTS = {}


def get_font(fam, wt):
    key = (fam, wt)
    if key in _FONTS:
        return _FONTS[key]
    pkg, w = FONT_SPEC[key]
    p = CACHE / f"{pkg}-{w}.woff"
    if not p.exists():
        try:
            CACHE.mkdir(exist_ok=True)
            p.write_bytes(http(f"https://cdn.jsdelivr.net/npm/@fontsource/{pkg}/files/{pkg}-latin-{w}-normal.woff"))
        except Exception as e:  # offline: use a local stand-in so the layout can still be checked
            fb = FALLBACK_FONTS[fam]
            p = Path(fb[1] if (wt >= 700 and len(fb) > 1) else fb[0])
            FONT_FALLBACK_USED.append(f"{pkg}-{w}")
            warn(f"FONT FALLBACK for {pkg}-{w} ({e}); run online for the real fonts")
    _FONTS[key] = Font(str(p))
    return _FONTS[key]


def tw(text, size, fam="b", wt=500, ls=0):
    return get_font(fam, wt).width(text, size, ls)


def wrap(text, size, maxw, fam="b", wt=500):
    lines, cur = [], ""
    for w in text.split(" "):
        t = (cur + " " + w).strip()
        if tw(t, size, fam, wt) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + [cur]


# ----------------------------------------------------------------------------- icons
ICONS = {}


def load_icons():
    global ICONS
    p = ROOT / "icons.json"
    if p.exists():
        ICONS = json.loads(p.read_text())


def ensure_icons(slugs):
    """fill gaps in icons.json from simple-icons on jsDelivr (only needed for brand-new slugs)"""
    changed = False
    for s in slugs:
        if s in ICONS:
            continue
        try:
            svg = http(f"https://cdn.jsdelivr.net/npm/simple-icons@13.21.0/icons/{s}.svg", timeout=15).decode()
            ICONS[s] = dict(d=re.search(r'<path d="([^"]+)"', svg).group(1), w=24, h=24)
            changed = True
        except Exception:
            warn(f"icon '{s}' unavailable, using a monogram")
    if changed:
        (ROOT / "icons.json").write_text(json.dumps(ICONS, separators=(",", ":")))


# ----------------------------------------------------------------------------- card
class Card:
    def __init__(self, name, w, h, label=""):
        self.name, self.w, self.h, self.label = name, w, h, label or name
        self.defs, self.body, self.base_css, self.anim_css = [], [], [], []
        self.chars = defaultdict(set)
        self.n = 0
        self.fill, self.stroke = BG, BORDER

    def uid(self, p="i"):
        self.n += 1
        return f"{p}{self.n}"

    def add(self, *x):
        self.body.extend(x)

    def d(self, *x):
        self.defs.extend(x)

    def css(self, x):
        self.base_css.append(x)

    def anim(self, x):
        if not STATIC:
            self.anim_css.append(x)

    def mo(self, animated, static=""):
        """SMIL-bearing markup that must be replaced by a static twin under prefers-reduced-motion"""
        if STATIC:
            return static
        return f'<g class="mo">{animated}</g><g class="rm">{static}</g>'

    def t(self, x, y, text, size=18, fam="b", wt=500, fill=TEXT, anchor="start", ls=0, extra=""):
        if fam == "b" and wt not in (500, 700, 800):
            wt = 700
        self.chars[(fam, wt)].update(text)
        ff = "BG" if fam == "b" else "FM"
        generic = "sans-serif" if fam == "b" else "monospace"
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{ff},{generic}" font-weight="{wt}" font-size="{size}" '
                f'fill="{fill}"{a}{l}{(" " + extra) if extra else ""}>{esc(text)}</text>')

    def logo(self, slug, cx, cy, size, color=None, extra=""):
        ic = ICONS.get(slug)
        color = color or BRAND.get(slug, TEXT)
        if ic:
            k = size / max(ic["w"], ic["h"])
            ox, oy = cx - ic["w"] * k / 2, cy - ic["h"] * k / 2
            return f'<path transform="translate({ox:.2f} {oy:.2f}) scale({k:.4f})" d="{ic["d"]}" fill="{color}" {extra}/>'
        return (f'<rect x="{cx - size / 2:.1f}" y="{cy - size / 2:.1f}" width="{size}" height="{size}" rx="{size * .22:.1f}" fill="{color}" {extra}/>'
                + self.t(cx, cy + size * .22, slug[:1].upper(), size * .6, "b", 800, BG, "middle"))

    def tag(self, flag, D, color=MUTED):
        if flag in D["sample"]:
            self.add(self.t(self.w - 28, 34, "sample data", 12, "m", 400, color, "end"))

    def svg(self):
        faces = "".join(
            f"@font-face{{font-family:{'BG' if fam == 'b' else 'FM'};font-weight:{wt};"
            f"src:url(data:font/woff;base64,{get_font(fam, wt).woff_b64(ch)}) format('woff')}}"
            for (fam, wt), ch in sorted(self.chars.items()))
        rm = "" if STATIC else "@media (prefers-reduced-motion:reduce){*{animation:none!important}.mo{display:none}.rm{display:inline}}"
        style = faces + ".rm{display:none}" + "".join(self.base_css) + "".join(self.anim_css) + rm
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{esc(self.label)}">'
                f'<style>{style}</style><defs>{"".join(self.defs)}'
                f'<clipPath id="frame"><rect width="{self.w}" height="{self.h}" rx="18"/></clipPath></defs>'
                f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="18" fill="{self.fill}" stroke="{self.stroke}"/>'
                f'<g clip-path="url(#frame)">{"".join(self.body)}</g></svg>')

    def save(self):
        OUT.mkdir(parents=True, exist_ok=True)
        s = self.svg()
        (OUT / f"{self.name}.svg").write_text(s, encoding="utf-8")
        print(f"  {self.name}.svg  {len(s) / 1024:.0f} KB")


def typewriter(c, lines, x, y, size, fam, wt, fill, total, hold=0.62, type_dt=0.07, del_dt=0.035, prefix="", cur_color=TANG):
    """CSS-only typewriter that cycles `lines` over `total` seconds. Returns svg markup (text + cursor).
    Each character is a tspan with its own opacity keyframes; the cursor steps through the measured x positions."""
    n = len(lines)
    slot = total / n
    out, cur_steps = [], []
    font = get_font(fam, wt)
    ci = 0
    c.chars[(fam, wt)].update("".join(lines) + prefix)
    ff = "BG" if fam == "b" else "FM"
    generic = "sans-serif" if fam == "b" else "monospace"
    x0 = x + (font.width(prefix, size) if prefix else 0)
    for li, line in enumerate(lines):
        start = li * slot + 0.3
        end_type = start + len(line) * type_dt
        del_start = start + slot * hold
        for k, ch in enumerate(line):
            appear = start + k * type_dt
            vanish = del_start + (len(line) - 1 - k) * del_dt
            pc = lambda s_: max(0, min(100, s_ / total * 100))
            a, b = pc(appear), pc(vanish)
            first = li == 0
            kn = f"k{ci}"
            c.anim(f"@keyframes {kn}{{0%,{a:.2f}%{{opacity:{0 if True else 1}}}{min(100, a + .01):.2f}%,{b:.2f}%{{opacity:1}}"
                   f"{min(100, b + .01):.2f}%,100%{{opacity:0}}}}.{kn}{{animation:{kn} {total}s infinite}}")
            cx = x0 + font.width(line[:k], size)
            out.append(f'<text x="{cx:.2f}" y="{y}" font-family="{ff},{generic}" font-weight="{wt}" font-size="{size}" '
                       f'fill="{fill}" class="{kn}" style="opacity:{1 if first else 0}">{esc(ch)}</text>')
            ci += 1
        # cursor positions: typing then deleting
        for k in range(len(line) + 1):
            cur_steps.append((start + k * type_dt, x0 + font.width(line[:k], size)))
        for k in range(len(line), -1, -1):
            cur_steps.append((del_start + (len(line) - k) * del_dt, x0 + font.width(line[:k], size)))
    cur_steps.sort()
    cw = size * 0.55
    kf = "".join(f"{s_ / total * 100:.2f}%{{transform:translateX({px - x0:.1f}px)}}" for s_, px in cur_steps)
    c.anim(f"@keyframes cur{{0%{{transform:translateX(0)}}{kf}100%{{transform:translateX(0)}}}}"
           f".cur{{animation:cur {total}s step-end infinite}}"
           "@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}.blink{animation:blink 1s step-end infinite}")
    last = len(lines[0])
    static_x = font.width(lines[0], size)
    pre = c.t(x, y, prefix, size, fam, wt, MUTED) if prefix else ""
    cursor = (f'<g class="cur" style="transform:translateX({static_x:.1f}px)"><rect class="blink" x="{x0:.1f}" y="{y - size * .84:.1f}" '
              f'width="{cw:.1f}" height="{size * 1.02:.1f}" fill="{cur_color}"/></g>')
    return pre + "".join(out) + cursor


# ----------------------------------------------------------------------------- data
def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    r = json.loads(http("https://api.github.com/graphql", body,
                        {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"}))
    if r.get("errors") and not r.get("data"):
        raise RuntimeError(r["errors"][0]["message"])
    return r["data"]


Q_MAIN = """query($login:String!){ user(login:$login){
 name createdAt avatarUrl followers{totalCount}
 repositories(ownerAffiliations:OWNER,isFork:false,first:100,privacy:PUBLIC,orderBy:{field:STARGAZERS,direction:DESC}){
   totalCount nodes{stargazerCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}
 contributedTo: repositoriesContributedTo(first:1,contributionTypes:[COMMIT,ISSUE,PULL_REQUEST,REPOSITORY]){totalCount}
 pullRequests{totalCount} issues{totalCount}
 contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}
 pinned: pinnedItems(first:6,types:REPOSITORY){nodes{... on Repository{name description url primaryLanguage{name}
   repositoryTopics(first:4){nodes{topic{name}}}}}}
 recent: repositories(first:6,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,orderBy:{field:PUSHED_AT,direction:DESC}){
   nodes{name description url primaryLanguage{name} repositoryTopics(first:4){nodes{topic{name}}}}}
}}"""


def year_query(years):
    parts = []
    for y in years:
        parts.append(f'y{y}: contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")'
                     "{totalCommitContributions restrictedContributionsCount "
                     "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}")
    return "query($login:String!){ user(login:$login){ " + " ".join(parts) + " }}"


def sample_days(seed=7):
    rnd = random.Random(seed)
    days = {}
    start = TODAY - dt.timedelta(days=400)
    for i in range(401):
        d = start + dt.timedelta(days=i)
        busy = 0.5 + 0.5 * math.sin(i / 38.0)
        v = 0 if rnd.random() > 0.2 + 0.5 * busy else int(rnd.expovariate(1 / (2 + 5 * busy))) + 1
        if d.weekday() >= 5 and rnd.random() < .5:
            v = 0
        days[d] = v
    return days


def sample_data():
    days = sample_days()
    langs = [("JavaScript", 41000), ("HTML", 26000), ("CSS", 19000), ("Java", 9000), ("C", 6500)]
    return dict(created=TODAY - dt.timedelta(days=400), followers=12, stars=9, repos=14, contributed=5, prs=7, issues=3,
                commits=sum(days.values()) // 1, days=days, langs=langs,
                pinned=[], avatar_url=None)


def parse_days(weeks):
    out = {}
    for w in weeks:
        for d in w["contributionDays"]:
            out[dt.date.fromisoformat(d["date"])] = d["contributionCount"]
    return out


def load_github():
    sample = set()
    try:
        if not TOKEN:
            raise RuntimeError("GITHUB_TOKEN not set")
        u = gql(Q_MAIN, {"login": LOGIN})["user"]
        created = dt.date.fromisoformat(u["createdAt"][:10])
        years = list(range(created.year, TODAY.year + 1))
        ys = gql(year_query(years), {"login": LOGIN})["user"]
        days, commits = {}, 0
        for y in years:
            c = ys[f"y{y}"]
            commits += c["totalCommitContributions"] + c["restrictedContributionsCount"]
            days.update(parse_days(c["contributionCalendar"]["weeks"]))
        days.update(parse_days(u["contributionsCollection"]["contributionCalendar"]["weeks"]))
        langs = defaultdict(int)
        for r in u["repositories"]["nodes"]:
            for e in r["languages"]["edges"]:
                langs[e["node"]["name"]] += e["size"]
        pins = u["pinned"]["nodes"] or []
        have = {p["name"] for p in pins}
        pins = pins + [r for r in u["recent"]["nodes"] if r["name"] not in have]
        D = dict(created=created, followers=u["followers"]["totalCount"],
                 stars=sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
                 repos=u["repositories"]["totalCount"], contributed=u["contributedTo"]["totalCount"],
                 prs=u["pullRequests"]["totalCount"], issues=u["issues"]["totalCount"], commits=commits, days=days,
                 langs=sorted(langs.items(), key=lambda kv: -kv[1]), pinned=pins[:4], avatar_url=u["avatarUrl"])
    except Exception as e:
        warn("GitHub API unavailable -> SAMPLE DATA:", e)
        sample.add("graphql")
        D = sample_data()
    D["sample"] = sample
    return D


def load_avatar(D):
    try:
        img = Image.open(io.BytesIO(http(f"https://avatars.githubusercontent.com/{LOGIN}?s=460"))).convert("RGB")
    except Exception as e:
        warn("avatar unavailable -> placeholder:", e)
        D["sample"].add("avatar")
        img = Image.new("RGB", (460, 460), "#2A2D33")
        dr = ImageDraw.Draw(img)
        for i in range(460):
            dr.line([(0, i), (460, i)], fill=tuple(int(a + (b - a) * i / 460) for a, b in zip(hx("#FF8A3D"), hx("#FFD45C"))))
        dr.ellipse((150, 80, 310, 240), fill="#0F1012")
        dr.ellipse((70, 270, 390, 600), fill="#0F1012")
    sq = min(img.size)
    img = img.crop(((img.width - sq) // 2, (img.height - sq) // 2, (img.width + sq) // 2, (img.height + sq) // 2))
    D["avatar_img"] = img.resize((460, 460), Image.LANCZOS)


def jpeg_b64(img, size, q=82):
    b = io.BytesIO()
    img.resize((size, size), Image.LANCZOS).save(b, "JPEG", quality=q, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


SAMPLE_ACH = [("Pull Shark", 2), ("Quickdraw", 1), ("YOLO", 1), ("Starstruck", 1), ("Galaxy Brain", 1), ("Pair Extraordinaire", 1)]


def load_achievements(D):
    try:
        h = http(f"https://github.com/{LOGIN}?tab=achievements", timeout=30).decode("utf-8", "ignore")
        items, seen = [], set()
        for m in re.finditer(r'alt="Achievement:\s*([^"]+)"', h):
            name = html_unescape(m.group(1)).strip()
            if name in seen:
                continue
            seen.add(name)
            tier = re.search(r">\s*x(\d+)\s*<", h[m.end():m.end() + 1500])
            items.append((name, int(tier.group(1)) if tier else 1))
        if not items:
            raise RuntimeError("no achievements found on the page")
        D["ach"] = items
    except Exception as e:
        warn("achievements unavailable -> SAMPLE:", e)
        D["sample"].add("ach")
        D["ach"] = SAMPLE_ACH


def html_unescape(s):
    import html
    return html.unescape(s)


def load_leetcode(D):
    D["lc"] = None
    try:
        q = "query($u:String!){matchedUser(username:$u){submitStatsGlobal{acSubmissionNum{difficulty count}}}}"
        r = json.loads(http("https://leetcode.com/graphql", json.dumps({"query": q, "variables": {"u": CONFIG["leetcode"]}}).encode(),
                            {"Content-Type": "application/json", "Referer": "https://leetcode.com"}, 20))
        rows = {x["difficulty"]: x["count"] for x in r["data"]["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]}
        D["lc"] = rows.get("All", 0)
    except Exception as e:
        warn("LeetCode API unavailable -> no solved count:", e)
        D["sample"].add("lc")


# ----------------------------------------------------------------------------- derived
def calendar(D):
    """rolling 53-week window, Sunday first. -> (cells[(col,row,date,count)], start_sunday)"""
    end = TODAY
    start = end - dt.timedelta(days=(end.weekday() + 1) % 7 + 52 * 7)  # sunday 52 weeks before this week's sunday
    cells = []
    d = start
    while d <= end:
        col, row = (d - start).days // 7, (d.weekday() + 1) % 7
        cells.append((col, row, d, D["days"].get(d, 0)))
        d += dt.timedelta(days=1)
    return cells, start


def levels(cells):
    nz = sorted(c[3] for c in cells if c[3] > 0)
    if not nz:
        return lambda v: 0
    q = [nz[int(len(nz) * p)] for p in (0.2, 0.45, 0.7, 0.9)]

    def lv(v):
        if v <= 0:
            return 0
        return 1 + sum(v > t for t in q) if v > q[0] else 1
    return lv


def streaks(D):
    days = D["days"]
    d, longest, cur_len, cur_start, best = D["created"], 0, 0, None, (None, None)
    run, run_start = 0, None
    while d <= TODAY:
        if days.get(d, 0) > 0:
            if run == 0:
                run_start = d
            run += 1
            if run > longest:
                longest, best = run, (run_start, d)
        else:
            run = 0
        d += dt.timedelta(days=1)
    # current streak: ends today, or yesterday if today has nothing yet
    e = TODAY if days.get(TODAY, 0) > 0 else TODAY - dt.timedelta(days=1)
    n, s = 0, None
    while days.get(e, 0) > 0:
        n, s, e = n + 1, e, e - dt.timedelta(days=1)
    return dict(current=n, current_start=s, longest=longest, longest_range=best)


def rank(D):
    score = D["commits"] + 3 * D["prs"] + 2 * D["issues"] + 4 * D["stars"] + 3 * D["followers"] + D["repos"] + 2 * D["contributed"]
    for letter, th in (("S", 2500), ("A+", 1200), ("A", 600), ("A-", 300), ("B+", 120)):
        if score >= th:
            return letter, score
    return "B", score


def trophies(D):
    years = max(0, (TODAY - D["created"]).days // 365)
    spec = [("Commits", D["commits"], (50, 250, 1000)), ("Stars", D["stars"], (5, 25, 100)),
            ("Pull requests", D["prs"], (5, 25, 100)), ("Repositories", D["repos"], (5, 15, 40)),
            ("Followers", D["followers"], (5, 25, 100)), ("Issues", D["issues"], (3, 15, 50)),
            ("Years", years, (1, 3, 5))]
    out = []
    for name, v, (b, s, g) in spec:
        tier = "gold" if v >= g else "silver" if v >= s else "bronze"
        nxt = {"bronze": s, "silver": g, "gold": None}[tier]
        prev = {"bronze": 0, "silver": s, "gold": g}[tier]
        prog = 1.0 if nxt is None else max(0.03, min(1, (v - prev) / (nxt - prev)))
        out.append(dict(name=name, value=v, tier=tier, next=nxt, progress=prog))
    return out


# ============================================================================= CARD 1: header
ICON_PATHS = dict(
    pin='<path d="M12 21C7 15 5 11.5 5 9a7 7 0 0 1 14 0c0 2.500-2 6-7 12z"/><circle cx="12" cy="9" r="2.500"/>',
    cap='<path d="M2 9l10-5 10 5-10 5zM6 11.500V16c2 2 10 2 12 0v-4.500M22 9v6"/>',
    book='<path d="M4 5c4-1 6 0 8 2 2-2 4-3 8-2v14c-4-1-6 0-8 2-2-2-4-3-8-2zM12 7v14"/>',
    code='<path d="M8 8l-5 4 5 4M16 8l5 4-5 4M14 5l-4 14"/>',
)


def stroke_icon(name, x, y, color, size=24):
    k = size / 24
    return (f'<g transform="translate({x} {y}) scale({k})" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICON_PATHS[name]}</g>')


def card_header(D):
    W, H = 1280, 540
    c = Card("header", W, H, f"{CONFIG['name']} - GitHub profile header")
    cx, cy, R = 250, 262, 105
    img = D["avatar_img"]
    rnd = random.Random(11)

    # --- avatar tiles sampled from the photo
    s = 8.75
    N = round(2 * R / s)
    small = img.resize((N, N), Image.BOX)
    tiles = []
    for j in range(N):
        for i in range(N):
            tx, ty = cx - R + (i + .5) * s, cy - R + (j + .5) * s
            if math.hypot(tx - cx, ty - cy) <= R - s * .35:
                col = rgb(small.getpixel((i, j)))
                ang, dist = rnd.uniform(0, 2 * math.pi), rnd.uniform(150, 330)
                tiles.append(f'<rect class="tile" x="{tx - s / 2 - .3:.1f}" y="{ty - s / 2 - .3:.1f}" width="{s + .6}" height="{s + .6}" rx="1.5" '
                             f'fill="{col}" style="--dx:{dist * math.cos(ang):.0f}px;--dy:{dist * math.sin(ang):.0f}px;--r:{rnd.randint(-200, 200)}deg;'
                             f'animation-delay:{rnd.uniform(0, .9):.2f}s"/>')
    c.d(f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>',
        '<linearGradient id="ring" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF8A3D"/><stop offset=".5" stop-color="#FFD45C"/>'
        '<stop offset="1" stop-color="#8FD694"/></linearGradient>',
        '<linearGradient id="scan" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.css(".tile{opacity:0;transform-box:fill-box;transform-origin:center}.scan{opacity:0}"
          f".spin{{transform-origin:{cx}px {cy}px}}.orbit{{transform-origin:{cx}px {cy}px}}.cor{{transform-box:fill-box;transform-origin:center}}")
    c.anim("@keyframes build{0%{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3)}3%{opacity:1}"
           "26%{opacity:1;transform:none}33%{opacity:1;transform:none}34%{opacity:0}84%{opacity:0;transform:none}85%{opacity:1;transform:none}"
           "97%,100%{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3)}}"
           ".tile{animation:build 14s infinite backwards}"
           "@keyframes photo{0%,22%{opacity:0}30%,82%{opacity:1}88%,100%{opacity:0}}.photo{animation:photo 14s infinite}"
           "@keyframes scan{0%,33%{opacity:0;transform:translateY(-130px)}35%{opacity:1}45%{opacity:1;transform:translateY(120px)}47%,100%{opacity:0;transform:translateY(120px)}}"
           ".scan{animation:scan 14s infinite}"
           "@keyframes spin{to{transform:rotate(360deg)}}@keyframes rspin{to{transform:rotate(-360deg)}}"
           ".spin{animation:spin 9s linear infinite}.orbit{animation:spin 48s linear infinite}.cor{animation:rspin 48s linear infinite}"
           "@keyframes grow{from{transform:scaleY(0)}}@keyframes pulse{0%,100%{transform:scaleY(1)}50%{transform:scaleY(.72)}}"
           "@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}.float{animation:float 5s ease-in-out infinite}"
           "@keyframes dot{0%,100%{opacity:1}50%{opacity:.35}}.live{animation:dot 2s infinite}")

    # --- halo: 52 weekly bars
    cells, start = calendar(D)
    wk = [0] * 53
    for col, row, d, n in cells:
        wk[col] += n
    wk = wk[-52:]
    lv = levels([(0, 0, 0, v) for v in wk])
    bars = []
    base = 128
    mx = max(wk) or 1
    for i, v in enumerate(wk):
        a = i * 360 / 52
        ln = 7 + 36 * v / mx
        col = HEAT[lv(v)] if v else "#2A2D33"
        bars.append(f'<g transform="rotate({a:.2f} {cx} {cy})"><rect class="bar" x="{cx - 2.5}" y="{cy - base - ln:.1f}" width="5" height="{ln:.1f}" rx="2.5" '
                    f'fill="{col}" style="transform-origin:{cx}px {cy - base}px;animation:grow 1.1s cubic-bezier(.2,.8,.2,1) {i * .035:.2f}s backwards,'
                    f'pulse 4.5s ease-in-out {1.6 + i * .09:.2f}s infinite"/></g>')
    # --- orbit
    orb_icons = ["html5", "css", "javascript", "react", "figma", "openjdk", "c", "nodedotjs"]
    orb = []
    for k, slug in enumerate(orb_icons):
        a = math.radians(k * 45 - 67.5)
        x, y = cx + 206 * math.cos(a), cy + 206 * math.sin(a)
        orb.append(f'<g class="cor"><circle cx="{x:.1f}" cy="{y:.1f}" r="19" fill="{PANEL}" stroke="{BORDER}" stroke-width="1.5"/>'
                   + c.logo(slug, x, y, 20, lighten(BRAND[slug], .12) if lum(BRAND[slug]) < .12 else BRAND[slug]) + "</g>")
    # --- status bubble
    st = CONFIG["status"]
    bw = tw(st, 13, "m", 400) + 46
    bx, by = 468 - bw, 20
    bubble = (f'<g class="float"><rect x="{bx:.1f}" y="{by}" width="{bw:.1f}" height="34" rx="17" fill="#1E2024" stroke="{BORDER}"/>'
              f'<path d="M{bx + 26:.1f} {by + 33}l-6 9 14-8z" fill="#1E2024"/>'
              f'<circle class="live" cx="{bx + 20:.1f}" cy="{by + 17}" r="4.500" fill="{SAGE}"/>'
              + c.t(bx + 32, by + 22, st, 13, "m", 400, TEXT) + "</g>")

    c.add("".join(bars), f'<circle cx="{cx}" cy="{cy}" r="206" fill="none" stroke="#3A3E45" stroke-width="1.500" stroke-dasharray="3 9" stroke-linecap="round"/>',
          f'<g class="orbit">{"".join(orb)}</g>',
          f'<circle class="spin" cx="{cx}" cy="{cy}" r="116" fill="none" stroke="url(#ring)" stroke-width="5" stroke-linecap="round" stroke-dasharray="560 170"/>',
          f'<circle cx="{cx}" cy="{cy}" r="{R + 3}" fill="{BG}"/>',
          '<g clip-path="url(#av)">' + "".join(tiles) +
          f'<image class="photo" href="{jpeg_b64(img, 330)}" x="{cx - R}" y="{cy - R}" width="{2 * R}" height="{2 * R}" preserveAspectRatio="xMidYMid slice"/>'
          f'<rect class="scan" x="{cx - R}" y="{cy - R}" width="{2 * R}" height="38" fill="url(#scan)"/></g>', bubble)

    # --- right column
    X = 548
    x = X
    c.add(c.t(x, 86, "~/github", 20, "m", 400, MUTED))
    x += tw("~/github ", 20, "m", 400)
    c.add(c.t(x, 86, "$", 20, "m", 400, TANG))
    x += tw("$ ", 20, "m", 400)
    c.add(c.t(x, 86, "whoami", 20, "m", 400, TEXT))
    name_size = 70
    while tw(CONFIG["name"], name_size, "b", 800) > 680:
        name_size -= 2
    c.add(c.t(X - 3, 172, CONFIG["name"], name_size, "b", 800, TEXT, ls=-1))
    c.add(typewriter(c, CONFIG["roles"], X, 236, 28, "m", 400, BUTTER, 24, prefix="// "))
    rows = [("pin", BLUSH, CONFIG["location"]),
            ("cap", BUTTER, f"{CONFIG['college']}  \u00b7  {CONFIG['years']}"),
            ("book", SAGE, "Learning " + ", ".join(CONFIG["learning"])),
            ("code", TANG, "Top skills: " + ", ".join(CONFIG["skills"]))]
    for i, (ic, col, txt) in enumerate(rows):
        y = 300 + i * 40
        c.add(stroke_icon(ic, X, y - 18, col, 24), c.t(X + 40, y, txt, 21, "b", 500, TEXT))
    year_total = sum(n for _, _, _, n in cells)
    stats = [(D["followers"], "followers", TANG), (D["stars"], "stars", BUTTER), (D["repos"], "repositories", SAGE),
             (year_total, "contributions this year", BLUSH)]
    c.add(f'<line x1="{X}" y1="446" x2="{W - 48}" y2="446" stroke="{BORDER}"/>')
    xs = X
    for v, lab, col in stats:
        c.add(c.t(xs, 494, fmt_n(v), 40, "b", 800, col), c.t(xs, 518, lab, 14, "m", 400, MUTED))
        xs += max(tw(fmt_n(v), 40, "b", 800), tw(lab, 14, "m", 400)) + 44
    c.tag("graphql", D)
    c.tag("avatar", D) if "graphql" not in D["sample"] else None
    return c


# ============================================================================= CARD 2: about (chat)
def card_about(D):
    W = 1280
    c = Card("about", W, 100, "About me as a chat conversation")
    img = D["avatar_img"]
    chat = []
    for q, a in CONFIG["chat"]:
        chat += [("L", q), ("R", a)]
    n = len(chat)
    LOOP, size, maxw, lh = 22.0, 19, 600, 26
    y = 120
    c.d('<clipPath id="mini"><circle cx="64" cy="48" r="22"/></clipPath>')
    c.css(".bub{transform-box:fill-box}.tp{opacity:0}")
    c.add(f'<image href="{jpeg_b64(img, 96)}" x="42" y="26" width="44" height="44" clip-path="url(#mini)"/>',
          f'<circle cx="64" cy="48" r="23.500" fill="none" stroke="{BORDER}" stroke-width="1.500"/>',
          f'<circle class="live" cx="82" cy="66" r="6.500" fill="{SAGE}" stroke="{BG}" stroke-width="3"/>',
          c.t(104, 44, CONFIG["name"], 20, "b", 700, TEXT),
          c.t(104, 66, "online", 13, "m", 400, SAGE), c.t(104 + tw("online", 13, "m", 400) + 12, 66, "\u00b7  usually replies in a commit", 13, "m", 400, MUTED),
          f'<line x1="0" y1="92" x2="{W}" y2="92" stroke="{BORDER}"/>')
    c.anim("@keyframes dot{0%,100%{opacity:1}50%{opacity:.35}}.live{animation:dot 2s infinite}"
           "@keyframes bn{0%,60%,100%{transform:translateY(0)}30%{transform:translateY(-5px)}}"
           ".b1{animation:bn 1s infinite}.b2{animation:bn 1s .15s infinite}.b3{animation:bn 1s .3s infinite}")
    for i, (side, text) in enumerate(chat):
        lines = wrap(text, size, maxw)
        tw_ = max(tw(l, size) for l in lines)
        bw, bh = tw_ + 44, len(lines) * lh + 24
        bx = 40 if side == "L" else W - 40 - bw
        fill, tc = ("#202328", TEXT) if side == "L" else (TANG, INK)
        t0 = 1.3 + i * 2.4
        pc = lambda s_: s_ / LOOP * 100
        a, e = pc(t0), pc(20.4)
        c.anim(f"@keyframes bu{i}{{0%,{a:.2f}%{{opacity:0;transform:translateY(12px) scale(.94)}}{a + 1.5:.2f}%{{opacity:1;transform:none}}"
               f"{e:.2f}%{{opacity:1}}{e + 4:.2f}%,100%{{opacity:0}}}}.bu{i}{{animation:bu{i} {LOOP}s infinite;transform-origin:{'0% 100%' if side == 'L' else '100% 100%'}}}"
               f"@keyframes ti{i}{{0%,{pc(t0 - .95):.2f}%{{opacity:0}}{pc(t0 - .9):.2f}%,{a:.2f}%{{opacity:1}}{a + .01:.2f}%,100%{{opacity:0}}}}.ti{i}{{animation:ti{i} {LOOP}s infinite}}")
        body = (f'<rect x="{bx:.1f}" y="{y}" width="{bw:.1f}" height="{bh}" rx="22" fill="{fill}"/>'
                f'<rect x="{bx + (0 if side == "L" else bw - 22):.1f}" y="{y + bh - 22}" width="22" height="22" rx="6" fill="{fill}"/>'
                + "".join(c.t(bx + 22, y + 12 + lh * (k + .78), l, size, "b", 500, tc) for k, l in enumerate(lines)))
        c.add(f'<g class="bu{i}" style="transform-box:fill-box">{body}</g>')
        ix = bx if side == "L" else bx + bw - 64
        iy = y + bh - 38
        c.add(f'<g class="tp ti{i}"><rect x="{ix}" y="{iy}" width="64" height="38" rx="19" fill="{"#202328" if side == "L" else TANG}"/>'
              + "".join(f'<circle class="b{k + 1}" cx="{ix + 19 + k * 13}" cy="{iy + 19}" r="4" fill="{MUTED if side == "L" else INK}"/>' for k in range(3)) + "</g>")
        y += bh + 18
    c.h = y + 22
    return c


# ============================================================================= CARD 3: tech stack
RINGS = [
    ("// frontend & design", TANG, ["html5", "css", "javascript", "typescript", "react", "nextdotjs", "tailwindcss", "vite", "sass", "jquery", "figma", "framer"]),
    ("// languages & backend", BUTTER, ["c", "cplusplus", "openjdk", "python", "nodedotjs", "express", "mongodb", "mysql", "postgresql", "firebase", "supabase", "sqlite"]),
    ("// tools & practice", SAGE, ["git", "github", "githubactions", "docker", "postman", "npm", "vercel", "netlify", "linux", "notion", "leetcode", "geeksforgeeks"]),
]


def card_tech(D):
    W, H = 1280, 730
    c = Card("tech-stack", W, H, "Tech stack: 36 tools on three rotating 3D rings")
    cx, rx, ry, br = 640, 480, 62, 27
    cys, tilts, durs, dirs = [178, 390, 602], [-3, 2.5, -2.5], [52, 60, 52], [1, -1, 1]
    ensure_icons([s for _, _, r in RINGS for s in r])
    c.d('<radialGradient id="cream" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#FFFFFF"/><stop offset=".5" stop-color="#E9DFCE"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>',
        '<radialGradient id="rim" cx=".5" cy=".5" r=".5"><stop offset=".72" stop-color="#3C2C1A" stop-opacity="0"/><stop offset="1" stop-color="#3C2C1A" stop-opacity=".42"/></radialGradient>',
        '<radialGradient id="spec" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>',
        '<filter id="bl" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>')
    n = 0
    for ri, (title, col, slugs) in enumerate(RINGS):
        cy = cys[ri]
        c.d(f'<clipPath id="bk{ri}"><rect x="{cx - rx - 80}" y="{cy - ry - 80}" width="{2 * rx + 160}" height="{ry + 80}"/></clipPath>'
            f'<clipPath id="fr{ri}"><rect x="{cx - rx - 80}" y="{cy}" width="{2 * rx + 160}" height="{ry + 80}"/></clipPath>')
        for k, slug in enumerate(slugs):
            col_logo = fit_color(BRAND.get(slug, "#555555"))
            c.d(f'<g id="ball{n + k}"><ellipse cx="3" cy="{br * .98:.1f}" rx="{br * .78:.1f}" ry="{br * .2:.1f}" fill="#000" opacity=".5" filter="url(#bl)"/>'
                f'<circle r="{br}" fill="url(#cream)"/>' + c.logo(slug, 0, 1, br * 1.06, col_logo) +
                f'<circle r="{br}" fill="url(#rim)"/><ellipse cx="{-br * .3:.1f}" cy="{-br * .42:.1f}" rx="{br * .34:.1f}" ry="{br * .2:.1f}" transform="rotate(-32 {-br * .3:.1f} {-br * .42:.1f})" fill="url(#spec)"/></g>')
        STEPS = 30
        pts = []
        for j in range(STEPS + 1):
            th = dirs[ri] * 2 * math.pi * j / STEPS
            pts.append((cx + rx * math.cos(th), cy + ry * math.sin(th), (math.sin(th) + 1) / 2))
        v_t = ";".join(f"{x:.1f} {y:.1f}" for x, y, _ in pts)
        v_s = ";".join(f"{.74 + .38 * d:.3f}" for _, _, d in pts)
        v_o = ";".join(f"{.42 + .58 * d:.3f}" for _, _, d in pts)
        anim_back, anim_front, st_back, st_front = [], [], [], []
        for k in range(len(slugs)):
            ph = 2 * math.pi * k / len(slugs)
            beg = f"-{durs[ri] * k / len(slugs):.2f}s"
            # animated twin
            smil = (f'<animateTransform attributeName="transform" type="translate" values="{v_t}" dur="{durs[ri]}s" begin="{beg}" repeatCount="indefinite"/>'
                    f'<animateTransform attributeName="transform" type="scale" additive="sum" values="{v_s}" dur="{durs[ri]}s" begin="{beg}" repeatCount="indefinite"/>'
                    f'<animate attributeName="opacity" values="{v_o}" dur="{durs[ri]}s" begin="{beg}" repeatCount="indefinite"/>')
            g = f'<g>{smil}<use href="#ball{n + k}"/></g>'
            anim_back.append(g)
            anim_front.append(g)
            # static twin: position at angle `ph`
            x, y = cx + rx * math.cos(ph), cy + ry * math.sin(ph)
            d_ = (math.sin(ph) + 1) / 2
            sg = f'<g transform="translate({x:.1f} {y:.1f}) scale({.74 + .38 * d_:.3f})" opacity="{.42 + .58 * d_:.3f}"><use href="#ball{n + k}"/></g>'
            (st_front if math.sin(ph) > 0 else st_back).append(sg)
        ring = (f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="none" stroke="#3A3E45" stroke-width="2"/>'
                f'<ellipse cx="{cx}" cy="{cy + 5}" rx="{rx}" ry="{ry}" fill="none" stroke="{col}" stroke-opacity=".22" stroke-width="1" stroke-dasharray="2 8"/>')
        back = c.mo(f'<g clip-path="url(#bk{ri})">{"".join(anim_back)}</g>', "".join(st_back))
        front = c.mo(f'<g clip-path="url(#fr{ri})">{"".join(anim_front)}</g>', "".join(st_front))
        c.add(f'<g transform="rotate({tilts[ri]} {cx} {cy})">{back}{ring}{front}</g>',
              c.t(48, cy - ry - 52, title, 14, "m", 400, col))
        n += len(slugs)
    return c


# ============================================================================= CARD 4a: GitHub stats (isometric bars + rank coin)
def card_stats(D):
    W, H = 630, 440
    c = Card("github-stats", W, H, "GitHub stats as isometric 3D bars with a rank coin")
    letter, score = rank(D)
    items = [("Commits", D["commits"], TANG), ("PRs", D["prs"], BUTTER), ("Issues", D["issues"], SAGE),
             ("Stars", D["stars"], BLUSH), ("Followers", D["followers"], TANG), ("Repos", D["repos"], BUTTER)]
    x0, y0, step, hmax = 82, 352, (60, -14), 188
    hw, hd = 26, 15
    vmax = max(v for _, v, _ in items) or 1
    c.add(c.t(36, 58, "GitHub Stats", 26, "b", 800, TEXT), c.t(36, 82, f"@{LOGIN}  \u00b7  log-scaled", 13, "m", 400, MUTED))
    P = lambda t, dx=0, dy=0: (x0 + step[0] * t + dx, y0 + step[1] * t + dy)
    pts = [P(-.62, 0, -hd - 6), P(5.62, 0, -hd - 6), P(5.62, 0, hd + 6), P(-.62, 0, hd + 6)]
    c.add(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="{PANEL}" stroke="{BORDER}"/>'
          f'<polygon points="{pts[3][0]:.1f},{pts[3][1]:.1f} {pts[2][0]:.1f},{pts[2][1]:.1f} {pts[2][0]:.1f},{pts[2][1] + 7:.1f} {pts[3][0]:.1f},{pts[3][1] + 7:.1f}" fill="#101113" stroke="{BORDER}"/>')
    c.css(".sd,.tp3{transform-origin:0 0}.tp3{transform:translateY(calc(var(--h)*-1))}.val{transform-box:fill-box;transform-origin:center bottom}")
    c.anim("@keyframes sd{0%{transform:scaleY(0)}12%{transform:scaleY(1.05)}16%,88%{transform:scaleY(1)}95%,100%{transform:scaleY(0)}}"
           "@keyframes tp3{0%{transform:translateY(0)}12%{transform:translateY(calc(var(--h)*-1.05))}16%,88%{transform:translateY(calc(var(--h)*-1))}95%,100%{transform:translateY(0)}}"
           "@keyframes vl{0%,10%{opacity:0;transform:scale(0)}17%{opacity:1;transform:scale(1.35)}22%,88%{opacity:1;transform:scale(1)}94%,100%{opacity:0;transform:scale(0)}}"
           ".sd{animation:sd 12s cubic-bezier(.3,1.2,.4,1) infinite backwards}.tp3{animation:tp3 12s cubic-bezier(.3,1.2,.4,1) infinite backwards}"
           ".val{animation:vl 12s infinite backwards}")
    for i in reversed(range(len(items))):
        name, v, col = items[i]
        h = 18 + (hmax - 18) * math.log1p(v) / math.log1p(vmax)
        bx, by = P(i)
        dly = f"animation-delay:{i * .14:.2f}s"
        top, left, right = lighten(col, .28), col, darken(col, .3)
        sides = (f'<polygon points="{-hw},0 0,{hd} 0,{hd - h:.1f} {-hw},{-h:.1f}" fill="{left}"/>'
                 f'<polygon points="0,{hd} {hw},0 {hw},{-h:.1f} 0,{hd - h:.1f}" fill="{right}"/>')
        topf = f'<polygon points="{-hw},{-h:.1f} 0,{hd - h:.1f} {hw},{-h:.1f} 0,{-hd - h:.1f}" fill="{top}"/>'
        c.add(f'<g transform="translate({bx:.1f} {by:.1f})"><g class="sd" style="{dly}">{sides}</g>'
              f'<g style="--h:{h:.1f}px"><g class="tp3" style="{dly}">'
              f'<g transform="translate(0 0)"><polygon points="{-hw},0 0,{hd} {hw},0 0,{-hd}" fill="{top}"/></g></g></g>'
              f'<g class="val" style="{dly}">{c.t(0, -h - hd - 10, fmt_n(v), 16, "b", 800, TEXT, "middle")}</g>'
              f'{c.t(0, hd + 28, name, 11, "m", 400, MUTED, "middle")}</g>')
    # --- rank coin
    kx, ky, kr = 526, 232, 60
    c.d('<radialGradient id="gold" cx=".35" cy=".3" r=".85"><stop offset="0" stop-color="#FFF3B8"/><stop offset=".45" stop-color="#FFD45C"/><stop offset="1" stop-color="#C48F22"/></radialGradient>',
        '<filter id="cb" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter>')
    c.css(".cf,.cbk{transform-origin:%dpx %dpx}.cbk{transform:scaleX(0)}" % (kx, ky))
    c.anim("@keyframes cf{0%,44%{transform:scaleX(1)}47.5%{transform:scaleX(0)}47.6%,94.5%{transform:scaleX(0)}100%{transform:scaleX(1)}}"
           "@keyframes cbk{0%,47.5%{transform:scaleX(0)}50%,94.5%{transform:scaleX(1)}97.5%,100%{transform:scaleX(0)}}"
           "@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}"
           ".cf{animation:cf 12s ease-in-out infinite}.cbk{animation:cbk 12s ease-in-out infinite}.coin{animation:bob 6s ease-in-out infinite}")

    def face(inner):
        return (f'<circle cx="{kx}" cy="{ky}" r="{kr}" fill="url(#gold)" stroke="#A8741A" stroke-width="3"/>'
                f'<circle cx="{kx}" cy="{ky}" r="{kr - 11}" fill="none" stroke="#A8741A" stroke-opacity=".55" stroke-width="2"/>'
                f'<circle cx="{kx}" cy="{ky}" r="{kr - 14}" fill="none" stroke="#FFF3B8" stroke-opacity=".5" stroke-width="1"/>' + inner)
    fs = 52 if len(letter) == 1 else 44
    front = (c.t(kx + 1.5, ky + 17.5, letter, fs, "b", 800, "#FFF3B8", "middle") + c.t(kx, ky + 16, letter, fs, "b", 800, "#7A5410", "middle")
             + c.t(kx, ky - 34, "RANK", 11, "m", 400, "#7A5410", "middle", 2))
    back = (c.t(kx + 1, ky + 13, fmt_n(score), 30, "b", 800, "#FFF3B8", "middle") + c.t(kx, ky + 12, fmt_n(score), 30, "b", 800, "#7A5410", "middle")
            + c.t(kx, ky - 22, "SCORE", 11, "m", 400, "#7A5410", "middle", 2) + c.t(kx, ky + 34, "points", 12, "m", 400, "#7A5410", "middle"))
    c.add(f'<ellipse cx="{kx}" cy="{ky + kr + 26}" rx="{kr * .8}" ry="9" fill="#000" opacity=".5" filter="url(#cb)"/>',
          f'<g class="coin"><ellipse cx="{kx}" cy="{ky}" rx="7" ry="{kr}" fill="#B98A22"/><g class="cf">{face(front)}</g><g class="cbk">{face(back)}</g></g>',
          c.t(kx, ky + kr + 52, "your GitHub rank", 12, "m", 400, MUTED, "middle"))
    c.tag("graphql", D)
    return c


# ============================================================================= CARD 4b: most used languages (3D donut)
def card_langs(D):
    W, H = 630, 440
    c = Card("top-languages", W, H, "Most used languages as a tilted 3D donut")
    langs = D["langs"][:5]
    other = sum(b for _, b in D["langs"][5:])
    if other:
        langs = langs + [("Other", other)]
    tot = sum(b for _, b in langs) or 1
    cols = [TANG, BUTTER, SAGE, BLUSH, "#C97B4A", "#5A5F66"]
    cx, cy, Rx, Ry, ri, dep = 315, 196, 132, 56, .56, 26
    c.add(c.t(36, 58, "Most Used Languages", 26, "b", 800, TEXT), c.t(36, 82, "by bytes  \u00b7  public repos", 13, "m", 400, MUTED))
    P = lambda a, k=1.0, dy=0: (cx + Rx * k * math.cos(a), cy + Ry * k * math.sin(a) + dy)
    arc = lambda p, k, sweep, large, dy=0: f"A {Rx * k:.1f} {Ry * k:.1f} 0 {large} {sweep} {p[0]:.1f} {p[1] + dy:.1f}"
    a, drops = -math.pi / 2, []
    for i, (name, b) in enumerate(langs):
        a0, a1 = a, a + 2 * math.pi * b / tot
        a = a1
        col = cols[i]
        lg = 1 if a1 - a0 > math.pi else 0
        o0, o1, i0, i1 = P(a0), P(a1), P(a0, ri), P(a1, ri)
        top = (f'<path d="M{o0[0]:.1f} {o0[1]:.1f} {arc(o1, 1, 1, lg)} L{i1[0]:.1f} {i1[1]:.1f} {arc(i0, ri, 0, lg)} Z" fill="{col}" stroke="{BG}" stroke-width="1.5" stroke-linejoin="round"/>')
        walls = ""
        lo, hi = max(a0, 0), min(a1, math.pi)
        if lo < hi:  # front outer wall
            p0, p1 = P(lo), P(hi)
            walls += (f'<path d="M{p0[0]:.1f} {p0[1]:.1f} {arc(p1, 1, 1, 0)} L{p1[0]:.1f} {p1[1] + dep:.1f} {arc(p0, 1, 0, 0, dep)} Z" fill="{darken(col, .38)}"/>')
        for lo, hi in ((max(a0, -math.pi), min(a1, 0)), (max(a0, math.pi), min(a1, 2 * math.pi))):
            if lo < hi:  # inner back wall (seen through the hole)
                p0, p1 = P(lo, ri), P(hi, ri)
                walls = (f'<path d="M{p0[0]:.1f} {p0[1]:.1f} {arc(p1, ri, 1, 0)} L{p1[0]:.1f} {p1[1] + dep:.1f} {arc(p0, ri, 0, 0, dep)} Z" fill="{darken(col, .58)}"/>') + walls
        g = f'<g class="sl s{i}">{walls}{top}</g>'
        drops.append(f'<g class="lift">{g}</g>' if i == 0 else g)
        st = i * 4.0
        c.anim(f"@keyframes sl{i}{{0%,{st}%{{opacity:0;transform:translateY(-80px)}}{st + 6}%{{opacity:1;transform:translateY(4px)}}{st + 8}%,92%{{opacity:1;transform:none}}"
               f"97%,100%{{opacity:0;transform:translateY(-16px)}}}}.s{i}{{animation:sl{i} 10s ease-out infinite}}")
    c.anim("@keyframes lift{0%,48%{transform:translateY(0)}56%,74%{transform:translateY(-15px)}82%,100%{transform:translateY(0)}}.lift{animation:lift 10s ease-in-out infinite}")
    c.add("".join(drops))
    for i, (name, b) in enumerate(langs):
        x = 48 + (i % 2) * 292
        y = 330 + (i // 2) * 32
        c.add(f'<rect x="{x}" y="{y - 12}" width="14" height="14" rx="4" fill="{cols[i]}"/>', c.t(x + 24, y, name, 16, "b", 500, TEXT),
              c.t(x + 246, y, f"{100 * b / tot:.1f}%", 14, "m", 400, MUTED, "end"))
    c.tag("graphql", D)
    return c


# ============================================================================= CARD 5: streak
def card_streak(D):
    W, H = 1280, 318
    c = Card("streak", W, H, "Contribution streak summary")
    S = streaks(D)
    total = sum(D["days"].values())
    cs = [213, 640, 1067]
    c.add(*[f'<line x1="{x}" y1="52" x2="{x}" y2="266" stroke="{BORDER}"/>' for x in (426, 853)])
    c.d('<linearGradient id="rg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFD45C"/><stop offset="1" stop-color="#FF8A3D"/></linearGradient>',
        '<linearGradient id="fl" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFD45C"/><stop offset="1" stop-color="#FF8A3D"/></linearGradient>')
    # total
    c.add(c.t(cs[0], 176, fmt_n(total), 74, "b", 800, TEXT, "middle", -1), c.t(cs[0], 254, "Total contributions", 19, "b", 700, TANG, "middle"),
          c.t(cs[0], 278, f"{fmt_d(D['created'])} \u2013 Present", 13, "m", 400, MUTED, "middle"))
    # current streak with ring + flame
    r = 80
    circ = 2 * math.pi * r
    prog = min(1, S["current"] / max(S["longest"], 1)) if S["current"] else 0
    off = circ * (1 - prog)
    c.css(f".fire{{transform-box:fill-box;transform-origin:50% 100%}}")
    c.anim(f"@keyframes draw{{0%{{stroke-dashoffset:{circ:.1f}}}18%,100%{{stroke-dashoffset:{off:.1f}}}}}.arc{{animation:draw 9s ease-out infinite}}"
           "@keyframes fire{0%,100%{transform:scale(1,1) rotate(-2deg)}30%{transform:scale(1.07,.94) rotate(2deg)}60%{transform:scale(.95,1.08) rotate(-1deg)}}"
           ".fire{animation:fire 1.3s ease-in-out infinite}")
    c.add(f'<circle cx="{cs[1]}" cy="150" r="{r}" fill="none" stroke="{BORDER}" stroke-width="10"/>',
          f'<circle class="arc" cx="{cs[1]}" cy="150" r="{r}" fill="none" stroke="url(#rg)" stroke-width="10" stroke-linecap="round" '
          f'stroke-dasharray="{circ:.1f}" stroke-dashoffset="{off:.1f}" transform="rotate(-90 {cs[1]} 150)"/>',
          f'<circle cx="{cs[1]}" cy="72" r="36" fill="{BG}"/>',
          f'<g class="fire" transform="translate({cs[1] - 31} 36) scale(2.6)" opacity="{1 if S["current"] else .35}"><path d="M12 1c1 4 6 6.500 6 12a6 6 0 0 1-12 0c0-2.500 1-4 2.500-5 .2 1.800 1 2.800 2 3C11 7 10 4 12 1z" fill="url(#fl)"/>'
          f'<path d="M12 22a3.200 3.200 0 0 1-3.200-3.200c0-1.800 1.600-2.800 2.200-4.300 1.600 1 4.200 2.300 4.200 4.300A3.200 3.200 0 0 1 12 22z" fill="#FFF3B8" opacity=".9"/></g>',
          c.t(cs[1], 176, str(S["current"]), 64, "b", 800, TEXT, "middle", -1), c.t(cs[1], 254, "Current streak", 19, "b", 700, BUTTER, "middle"),
          c.t(cs[1], 278, (f"{fmt_d(S['current_start'])} \u2013 Today" if S["current"] else "Start one today"), 13, "m", 400, MUTED, "middle"))
    a, b = S["longest_range"]
    rng = f"{a.strftime('%b')} {a.day}{'' if a.year == b.year else ', ' + str(a.year)} \u2013 {fmt_d(b)}" if a else "No streak yet"
    c.add(c.t(cs[2], 176, str(S["longest"]), 74, "b", 800, TEXT, "middle", -1), c.t(cs[2], 254, "Longest streak", 19, "b", 700, SAGE, "middle"),
          c.t(cs[2], 278, rng, 13, "m", 400, MUTED, "middle"))
    c.tag("graphql", D)
    return c


# ============================================================================= CARD 6: contribution tetris
def card_tetris(D):
    W, H = 1280, 424
    c = Card("contribution-tetris", W, H, "Contribution Tetris: the last year of contributions dropping in like blocks")
    cells, start = calendar(D)
    lv = levels(cells)
    X0, Y0, P, S, LOOP = 74, 192, 22, 18, 16.0
    ncol = max(k[0] for k in cells) + 1
    c.add(c.t(36, 56, "Contribution Tetris", 26, "b", 800, TEXT),
          c.t(W - 36, 56, f"{fmt_n(sum(k[3] for k in cells))} contributions in the last year", 13, "m", 400, MUTED, "end"))
    # ghost grid + mask path
    ghost = "".join(f"M{X0 + col * P} {Y0 + row * P}h{S}v{S}h-{S}z" for col, row, d, n in cells)
    c.d(f'<mask id="sw"><path d="{ghost}" fill="#fff"/></mask>',
        '<linearGradient id="sg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".55"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.add(f'<path d="{ghost}" fill="#15171A"/>')
    # rail + crane
    ry = 108
    c.add(f'<rect x="40" y="{ry - 3}" width="{W - 80}" height="6" rx="3" fill="#2B2E34"/>'
          f'<line x1="44" y1="{ry + 6}" x2="{W - 44}" y2="{ry + 6}" stroke="#3A3E45" stroke-dasharray="2 8"/>'
          f'<rect x="30" y="{ry - 16}" width="10" height="{Y0 - ry + 140}" rx="3" fill="#202328"/><rect x="{W - 40}" y="{ry - 16}" width="10" height="{Y0 - ry + 140}" rx="3" fill="#202328"/>')
    cx0 = X0 + S / 2
    top_cell = max(cells, key=lambda k: (k[3], k[2]))
    held = HEAT[max(1, lv(top_cell[3]))]
    crane = (f'<rect x="-24" y="{ry - 13}" width="48" height="20" rx="5" fill="{BUTTER}"/><rect x="-24" y="{ry - 13}" width="48" height="6" rx="3" fill="#FFF3B8" opacity=".7"/>'
             f'<circle cx="-13" cy="{ry + 8}" r="4" fill="#7A5C10"/><circle cx="13" cy="{ry + 8}" r="4" fill="#7A5C10"/>'
             f'<line x1="0" y1="{ry + 7}" x2="0" y2="{ry + 32}" stroke="#9AA0A8" stroke-width="2"/>'
             f'<rect x="-8" y="{ry + 30}" width="16" height="8" rx="2" fill="{BUTTER}"/>'
             f'<path d="M-6 {ry + 36} L-15 {ry + 48} L-12 {ry + 54} M6 {ry + 36} L15 {ry + 48} L12 {ry + 54}" fill="none" stroke="{BUTTER}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
             f'<rect x="-9" y="{ry + 42}" width="18" height="18" rx="4" fill="{held}"/>')
    c.add(f'<g transform="translate({cx0} 0)"><g class="crane">{crane}</g></g>')
    t_start, dt_col = 0.6, 0.14
    pc = lambda s_: s_ / LOOP * 100
    p0, p1 = pc(t_start), pc(t_start + (ncol - 1) * dt_col)
    end = (ncol - 1) * P
    c.css(".cell{transform-box:fill-box;transform-origin:center}.sweep{opacity:0}.tip{opacity:1}")
    c.anim(f"@keyframes crane{{0%,{p0:.2f}%{{transform:translateX(0);animation-timing-function:linear}}{p1:.2f}%{{transform:translateX({end}px)}}"
           f"{p1 + 2:.2f}%{{transform:translateX({end}px);animation-timing-function:ease-in-out}}{p1 + 12:.2f}%,100%{{transform:translateX(0)}}}}"
           f".crane{{animation:crane {LOOP}s infinite}}")
    for col in range(ncol):
        p = pc(t_start + col * dt_col)
        c.anim(f"@keyframes tc{col}{{0%,{p:.2f}%{{opacity:0;transform:translateY(calc(var(--dh)*-1)) scale(1)}}{p + .6:.2f}%{{opacity:1}}"
               f"{p + 2.8:.2f}%{{transform:translateY(0) scale(1)}}{p + 3.7:.2f}%{{transform:translateY(-7px)}}{p + 4.5:.2f}%{{transform:translateY(0)}}"
               f"72%{{opacity:1;transform:scale(1)}}80%{{opacity:1;transform:scale(1.35)}}85%{{opacity:0;transform:scale(1.7)}}"
               f"100%{{opacity:0;transform:translateY(calc(var(--dh)*-1))}}}}.cc{col}{{animation:tc{col} {LOOP}s infinite backwards}}")
    rects = []
    for col, row, d, n in cells:
        dh = Y0 + row * P - (ry + 60)
        rects.append(f'<rect class="cell cc{col}" x="{X0 + col * P}" y="{Y0 + row * P}" width="{S}" height="{S}" rx="4" fill="{HEAT[lv(n)]}" '
                     f'style="--dh:{dh}px;animation-delay:{(6 - row) * .045:.3f}s"><title>{esc(fmt_d(d))}: {n}</title></rect>')
    c.add("".join(rects))
    # sweep, tooltip, today
    c.anim(f"@keyframes sw{{0%,52%{{opacity:0;transform:translateX(0) skewX(-18deg)}}53%{{opacity:1}}66%{{opacity:1;transform:translateX({W}px) skewX(-18deg)}}67%,100%{{opacity:0;transform:translateX({W}px)}}}}"
           ".sweep{animation:sw 16s linear infinite}")
    c.add(f'<g mask="url(#sw)"><rect class="sweep" x="{X0 - 120}" y="{Y0}" width="110" height="{7 * P}" fill="url(#sg)"/></g>')
    tcol, trow, tdate, tn = top_cell
    label = f"busiest day: {tn} on {tdate.strftime('%b')} {tdate.day}"
    bw = tw(label, 13, "m", 400) + 26
    tx = min(max(X0 + tcol * P + S / 2 - bw / 2, 20), W - 20 - bw)
    ty = Y0 + trow * P - 46
    c.anim("@keyframes tip{0%,53%{opacity:0;transform:translateY(8px)}56%,70%{opacity:1;transform:none}73%,100%{opacity:0}}.tip{animation:tip 16s infinite}")
    c.add(f'<g class="tip"><rect x="{tx:.1f}" y="{ty}" width="{bw:.1f}" height="30" rx="8" fill="{TEXT}"/>'
          f'<path d="M{X0 + tcol * P + S / 2 - 6:.1f} {ty + 29}l6 8 6-8z" fill="{TEXT}"/>' + c.t(tx + 13, ty + 20, label, 13, "m", 400, INK) + "</g>")
    lc, lr, _, _ = cells[-1]
    c.anim("@keyframes tdg{0%,50%{opacity:0}53%,72%{opacity:1}75%,100%{opacity:0}}@keyframes tdp{0%{transform:scale(1);opacity:.9}100%{transform:scale(1.9);opacity:0}}"
           ".tdg{animation:tdg 16s infinite}.tdp{transform-box:fill-box;transform-origin:center;animation:tdp 1.4s ease-out infinite}")
    c.add(f'<g class="tdg"><rect class="tdp" x="{X0 + lc * P - 1}" y="{Y0 + lr * P - 1}" width="{S + 2}" height="{S + 2}" rx="5" fill="none" stroke="{TANG}" stroke-width="2"/></g>')
    # labels + legend
    last_m = None
    for col in range(ncol):
        d = start + dt.timedelta(days=col * 7)
        if d.month != last_m and col < ncol - 2:
            c.add(c.t(X0 + col * P, Y0 + 7 * P + 20, d.strftime("%b"), 12, "m", 400, MUTED))
        last_m = d.month
    for r_, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.add(c.t(X0 - 12, Y0 + r_ * P + 14, lab, 12, "m", 400, MUTED, "end"))
    lx = W - 36 - (tw("Less", 12, "m", 400) + tw("More", 12, "m", 400) + 6 * 22 + 24)
    ly = Y0 + 7 * P + 52
    c.add(c.t(lx, ly + 11, "Less", 12, "m", 400, MUTED))
    x = lx + tw("Less", 12, "m", 400) + 10
    for k in range(6):
        c.add(f'<rect x="{x}" y="{ly}" width="14" height="14" rx="4" fill="{HEAT[k]}"/>')
        x += 22
    c.add(c.t(x + 2, ly + 11, "More", 12, "m", 400, MUTED))
    c.tag("graphql", D)
    return c


# ============================================================================= CARD 7: activity ribbon (last 60 days)
def card_activity(D):
    W, H = 1280, 470
    c = Card("contribution-activity", W, H, "Contribution activity for the last 60 days as a 3D ribbon")
    days = [TODAY - dt.timedelta(days=59 - i) for i in range(60)]
    vals = [D["days"].get(d, 0) for d in days]
    vmax = max(vals) or 1
    x0, dx, Y0, hmax = 96, 17.6, 384, 196
    ddx, ddy = 40, -20
    hs = [8 + (hmax - 8) * v / vmax for v in vals]
    F = [(x0 + i * dx, Y0 - h) for i, h in enumerate(hs)]
    B = [(x + ddx, y + ddy) for x, y in F]
    n = len(F)
    c.add(c.t(36, 56, "Contribution Activity", 26, "b", 800, TEXT), c.t(36, 80, "last 60 days", 13, "m", 400, MUTED),
          c.t(W - 36, 56, f"{fmt_n(sum(vals))} contributions  \u00b7  best day {vmax}", 13, "m", 400, MUTED, "end"))
    # floor grid
    fx1, fx2 = x0, x0 + (n - 1) * dx
    floor = [(fx1, Y0), (fx2, Y0), (fx2 + ddx, Y0 + ddy), (fx1 + ddx, Y0 + ddy)]
    pts = lambda L: " ".join(f"{x:.1f},{y:.1f}" for x, y in L)
    g = [f'<polygon points="{pts(floor)}" fill="{PANEL}" stroke="#2F3237"/>']
    for i in range(0, n, 5):
        g.append(f'<line x1="{x0 + i * dx:.1f}" y1="{Y0}" x2="{x0 + i * dx + ddx:.1f}" y2="{Y0 + ddy}" stroke="#2A2D33"/>')
    for f in (.25, .5, .75):
        g.append(f'<line x1="{fx1 + ddx * f:.1f}" y1="{Y0 + ddy * f:.1f}" x2="{fx2 + ddx * f:.1f}" y2="{Y0 + ddy * f:.1f}" stroke="#2A2D33"/>')
    c.add("".join(g))
    c.d(f'<linearGradient id="ff" gradientUnits="userSpaceOnUse" x1="0" y1="{Y0 - hmax}" x2="0" y2="{Y0}"><stop offset="0" stop-color="#FF8A3D"/><stop offset=".55" stop-color="#B2531F"/><stop offset="1" stop-color="#3A1F10"/></linearGradient>')
    front = f'<polygon points="{pts(F + [(F[-1][0], Y0), (F[0][0], Y0)])}" fill="url(#ff)"/>'
    end = f'<polygon points="{pts([F[-1], B[-1], (B[-1][0], Y0 + ddy), (F[-1][0], Y0)])}" fill="#7A3B16"/>'
    roofs = []
    for i in range(n - 1):
        t = ((hs[i] + hs[i + 1]) / 2 - 8) / (hmax - 8)
        col = mix(BUTTER, TANG, min(1, t * 1.15))
        roofs.append(f'<polygon points="{pts([F[i], F[i + 1], B[i + 1], B[i]])}" fill="{col}" stroke="{darken(col, .22)}" stroke-width=".6" stroke-linejoin="round"/>')
    c.css(f".rise{{transform-origin:0px {Y0}px}}")
    c.anim("@keyframes rise{from{transform:scaleY(0)}}@keyframes fi{from{opacity:0}}.rise{animation:rise 1.9s cubic-bezier(.2,.9,.25,1) backwards}"
           ".late{animation:fi .5s 1.9s backwards}")
    c.add(f'<g class="rise">{front}{end}{"".join(roofs)}</g>')
    # ridge dot + peak tag
    ridge = [(x + ddx / 2, y + ddy / 2) for x, y in F]
    pk = max(range(n), key=lambda i: (vals[i], i))
    path = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in ridge)
    dot = lambda x, y: (f'<circle cx="{x}" cy="{y}" r="9" fill="{BUTTER}" opacity=".25"/><circle cx="{x}" cy="{y}" r="5" fill="{BUTTER}" stroke="{BG}" stroke-width="2"/>')
    moving = (f'<g class="late"><g><circle r="9" fill="{BUTTER}" opacity=".25"/><circle r="5" fill="{BUTTER}" stroke="{BG}" stroke-width="2"/>'
              f'<animateMotion path="{path}" dur="10s" repeatCount="indefinite" calcMode="linear"/></g></g>')
    c.add(c.mo(moving, dot(*ridge[pk])))
    lab = f"peak: {vals[pk]} on {days[pk].strftime('%b')} {days[pk].day}"
    bw = tw(lab, 13, "m", 400) + 26
    px, py = ridge[pk]
    tx = min(max(px - bw / 2, 20), W - 20 - bw)
    c.add(f'<g class="late"><line x1="{px:.1f}" y1="{py - 8:.1f}" x2="{px:.1f}" y2="{py - 26:.1f}" stroke="{BUTTER}" stroke-dasharray="2 3"/>'
          f'<rect x="{tx:.1f}" y="{py - 56:.1f}" width="{bw:.1f}" height="30" rx="8" fill="{BUTTER}"/>' + c.t(tx + 13, py - 36, lab, 13, "m", 400, INK) + "</g>")
    for i in (0, n // 2, n - 1):
        c.add(c.t(x0 + i * dx + (ddx / 2 if i else 0), Y0 + 30, f"{days[i].strftime('%b')} {days[i].day}", 12, "m", 400, MUTED, "start" if i == 0 else "middle"))
    c.tag("graphql", D)
    return c


# ============================================================================= CARD 8: trophy cabinet
METALS = dict(
    gold=["#8A5E10", "#E3A93B", "#FFF1B5", "#F2C14E", "#A8741A"],
    silver=["#5C6168", "#B9BEC6", "#F5F7FA", "#C9CED6", "#7A7F87"],
    bronze=["#6B3A1A", "#B8733D", "#F0B27E", "#C47F48", "#8B5126"],
)
TIER_COL = dict(gold=BUTTER, silver="#D5D9DF", bronze="#E08A4D")


def card_trophies(D):
    W, H = 1280, 492
    c = Card("trophy-cabinet", W, H, "Trophy cabinet: seven auto-ranked 3D trophies")
    T = trophies(D)
    c.add(c.t(36, 56, "Trophy Cabinet", 26, "b", 800, TEXT), c.t(36, 80, "ranked automatically from live stats", 13, "m", 400, MUTED))
    for tier, st in METALS.items():
        off = [0, .22, .38, .55, .8]
        stops = "".join(f'<stop offset="{o}" stop-color="{s}"/>' for o, s in zip(off, st)) + f'<stop offset="1" stop-color="{st[0]}"/>'
        c.d(f'<linearGradient id="mg-{tier}" x1="0" y1="0" x2=".5" y2="0" spreadMethod="repeat">{stops}</linearGradient>')
        c.d(f'<linearGradient id="mga-{tier}" x1="0" y1="0" x2=".5" y2="0" spreadMethod="repeat">{stops}'
            f'<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="0.5 0" dur="5s" repeatCount="indefinite"/></linearGradient>')
        c.css(f".mt-{tier}{{fill:url(#mg-{tier})}}")
        c.anim(f".mt-{tier}{{fill:url(#mga-{tier})}}")
    c.anim("@media (prefers-reduced-motion:reduce){" + "".join(f".mt-{t}{{fill:url(#mg-{t})!important}}" for t in METALS) + "}"
           "@keyframes tf{0%,100%{transform:translateY(0)}50%{transform:translateY(-7px)}}.tf{animation:tf 4.5s ease-in-out infinite}"
           "@keyframes ts{0%,100%{transform:scale(1);opacity:.55}50%{transform:scale(.85);opacity:.35}}.ts{transform-box:fill-box;transform-origin:center;animation:ts 4.5s ease-in-out infinite}"
           "@keyframes lamp{0%,100%{opacity:.8}50%{opacity:1}}")
    c.d('<linearGradient id="beam" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF3D0" stop-opacity=".17"/><stop offset="1" stop-color="#FFF3D0" stop-opacity="0"/></linearGradient>',
        '<filter id="tb" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter>')
    ped = 316
    for i, t in enumerate(T):
        x = 640 + (i - 3) * 176
        tier, col = t["tier"], TIER_COL[t["tier"]]
        cls = f"mt-{tier}"
        dly = f"animation-delay:{-i * .7:.1f}s"
        trophy = (f'<path class="{cls}" d="M-37 -132H37C37 -96 22 -74 0 -68C-22 -74 -37 -96 -37 -132Z"/>'
                  f'<path d="M-37 -126C-62 -126 -62 -94 -31 -90M37 -126C62 -126 62 -94 31 -90" fill="none" stroke="{METALS[tier][1]}" stroke-width="6" stroke-linecap="round"/>'
                  f'<ellipse cx="0" cy="-132" rx="37" ry="7" fill="{METALS[tier][2]}" stroke="{METALS[tier][4]}"/><ellipse cx="0" cy="-132" rx="30" ry="4.500" fill="{darken(METALS[tier][0], .35)}"/>'
                  f'<rect class="{cls}" x="-6" y="-70" width="12" height="30"/><ellipse class="{cls}" cx="0" cy="-54" rx="11" ry="4.500"/>'
                  f'<path class="{cls}" d="M-25 -40H25L32 -24H-32Z"/><rect class="{cls}" x="-36" y="-24" width="72" height="14" rx="3"/>'
                  + c.t(0.8, -97.2, tier.upper(), 11, "m", 400, lighten(METALS[tier][2], .4), "middle", 1) + c.t(0, -98, tier.upper(), 11, "m", 400, darken(METALS[tier][0], .3), "middle", 1))
        ped_svg = (f'<polygon points="-64,0 0,16 64,0 0,-16" fill="#3A3E45"/><polygon points="-64,0 0,16 0,72 -64,56" fill="#26292E"/>'
                   f'<polygon points="0,16 64,0 64,56 0,72" fill="#1B1D20"/><polyline points="-64,0 0,16 64,0" fill="none" stroke="{col}" stroke-width="2" stroke-opacity=".8"/>')
        c.add(f'<polygon points="{x - 6},102 {x + 6},102 {x + 74},{ped - 8} {x - 74},{ped - 8}" fill="url(#beam)"/><rect x="{x - 14}" y="94" width="28" height="9" rx="4" fill="#3A3E45"/>'
              f'<rect x="{x - 8}" y="96" width="16" height="4" rx="2" fill="#FFF3D0" style="animation:lamp 3s infinite;{dly}"/>',
              f'<g transform="translate({x} {ped})">{ped_svg}<ellipse class="ts" cx="0" cy="-4" rx="30" ry="6" fill="#000" filter="url(#tb)" style="{dly}"/>'
              f'<g class="tf" style="{dly}">{trophy}</g></g>')
        by = ped + 108
        nxt = f" / {fmt_n(t['next'])}" if t["next"] else " \u00b7 max"
        c.add(c.t(x, by, t["name"], 17, "b", 700, TEXT, "middle"), c.t(x, by + 22, f"{fmt_n(t['value'])}{nxt}", 13, "m", 400, MUTED, "middle"),
              f'<rect x="{x - 55}" y="{by + 34}" width="110" height="6" rx="3" fill="{BORDER}"/><rect x="{x - 55}" y="{by + 34}" width="{110 * t["progress"]:.1f}" height="6" rx="3" fill="{col}"/>')
    c.tag("graphql", D)
    return c


# ============================================================================= CARD 9: achievements
GLYPHS = dict(
    shark='<path d="M3 19c6 0 11-4 11-15 3 3 6 7 7 12 0 3-2 3-4 3H3z"/><circle cx="16" cy="13" r=".8" fill="currentColor"/>',
    bolt='<path d="M13 2L5 14h6l-1 8 9-13h-6z"/>',
    arrow='<path d="M3 12h13M11 6l6 6-6 6M20 5v14"/>',
    star='<path d="M12 3l2.600 6 6.400.6-4.800 4.200 1.500 6.400L12 17l-5.700 3.200 1.500-6.400L3 9.600 9.400 9z"/>',
    brain='<path d="M12 5C9 3 5 5 6 9c-3 1-2 6 1 6 0 3 4 4 5 2 1 2 5 1 5-2 3 0 4-5 1-6 1-4-3-6-6-4zM12 5v12"/>',
    pair='<circle cx="9" cy="12" r="5.500"/><circle cx="15" cy="12" r="5.500"/>',
    snow='<path d="M12 3v18M4.500 7.500l15 9M4.500 16.500l15-9M9 4l3 2 3-2M9 20l3-2 3 2"/>',
    heart='<path d="M12 20C5 15 3 11 3 8c0-3 2-4.500 4.500-4.500 2 0 3.500 1 4.500 2.500 1-1.500 2.500-2.500 4.500-2.500C19 3.500 21 5 21 8c0 3-2 7-9 12z"/>',
    branch='<circle cx="6" cy="5" r="2.200"/><circle cx="6" cy="19" r="2.200"/><circle cx="18" cy="9" r="2.200"/><path d="M6 7.200v9.600M18 11.200c0 4-6 3-12 4.500"/>',
    medal='<circle cx="12" cy="9" r="5.500"/><path d="M8.500 13.500L7 21l5-2.500 5 2.500-1.500-7.500"/>',
    planet='<circle cx="12" cy="12" r="5"/><path d="M3 15c3 2 14-1 18-6M3.500 9.500C6 5 19 6 20.500 14" opacity=".7"/>',
)
GLYPH_KEYS = [("shark", "shark"), ("quickdraw", "bolt"), ("yolo", "arrow"), ("starstruck", "star"), ("galaxy", "brain"), ("pair", "pair"),
              ("arctic", "snow"), ("sponsor", "heart"), ("heart", "heart"), ("sourcerer", "branch"), ("mars", "planet"), ("open", "branch")]


def glyph_for(name):
    n = name.lower()
    for k, g in GLYPH_KEYS:
        if k in n:
            return GLYPHS[g]
    return GLYPHS["medal"]


def card_achievements(D):
    items = D["ach"]
    per_row = 8
    rows = (len(items) + per_row - 1) // per_row
    W = 1280
    H = 112 + rows * 178
    c = Card("achievements", W, H, "GitHub achievements as hexagon badges")
    c.add(c.t(36, 56, "GitHub Achievements", 26, "b", 800, TEXT), c.t(36, 80, f"{len(items)} badges earned", 13, "m", 400, MUTED))
    c.css(".fl,.sp{transform-box:fill-box;transform-origin:center}")
    c.anim("@keyframes spn{from{opacity:0;transform:rotate(-240deg) scale(0)}}@keyframes flp{0%,86%{transform:scaleX(1)}91%{transform:scaleX(.04)}96%,100%{transform:scaleX(1)}}"
           ".sp{animation:spn 1s cubic-bezier(.2,.9,.3,1.15) backwards}.fl{animation:flp 12s ease-in-out infinite}")
    accs = [TANG, BUTTER, SAGE, BLUSH]
    R = 46
    for i, (name, tier) in enumerate(items):
        r_, k = divmod(i, per_row)
        in_row = min(per_row, len(items) - r_ * per_row)
        pitch = 150
        x = W / 2 + (k - (in_row - 1) / 2) * pitch
        y = 150 + r_ * 178
        col = accs[i % 4]
        hexpts = " ".join(f"{x + R * math.cos(math.radians(60 * j - 90)):.1f},{y + R * math.sin(math.radians(60 * j - 90)):.1f}" for j in range(6))
        inner = " ".join(f"{x + (R - 7) * math.cos(math.radians(60 * j - 90)):.1f},{y + (R - 7) * math.sin(math.radians(60 * j - 90)):.1f}" for j in range(6))
        gid = f"hg{i}"
        c.d(f'<linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2C2F35"/><stop offset="1" stop-color="#17191C"/></linearGradient>')
        chip = ""
        if tier > 1:
            cw = tw(f"x{tier}", 13, "m", 400) + 16
            chip = (f'<rect x="{x + R * .45:.1f}" y="{y - R * .98:.1f}" width="{cw:.1f}" height="22" rx="11" fill="{col}" stroke="{BG}" stroke-width="3"/>'
                    + c.t(x + R * .45 + cw / 2, y - R * .98 + 15.500, f"x{tier}", 13, "m", 400, INK, "middle"))
        lines = wrap(name, 15, 140, "b", 700)[:2]
        label = "".join(c.t(x, y + R + 26 + li * 18, ln, 15, "b", 700, TEXT, "middle") for li, ln in enumerate(lines))
        gl = f'<g transform="translate({x - 20} {y - 20}) scale(1.667)" fill="none" stroke="{col}" stroke-width="1.700" stroke-linecap="round" stroke-linejoin="round" style="color:{col}">{glyph_for(name)}</g>'
        dly = f"animation-delay:{i * .13:.2f}s"
        fdly = f"animation-delay:{2 + i * 1.4:.1f}s"
        c.add(f'<g class="fl" style="{fdly}"><g class="sp" style="{dly}"><polygon points="{hexpts}" fill="url(#{gid})" stroke="{col}" stroke-width="2.500" stroke-linejoin="round"/>'
              f'<polygon points="{inner}" fill="none" stroke="{col}" stroke-opacity=".28" stroke-linejoin="round"/>{gl}</g></g>{chip}{label}')
    c.tag("ach", D)
    return c


# ============================================================================= shared: solid-colour tiles
def solid_tile(name, w, h, color, label, idx=0):
    c = Card(name, w, h, label)
    c.fill, c.stroke = color, darken(color, .1)
    c.d('<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".38"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.css(".shine{transform:translateX(0) skewX(-18deg)}")
    c.anim(f"@keyframes sh{{0%,52%{{transform:translateX(0) skewX(-18deg)}}100%{{transform:translateX({w + 320}px) skewX(-18deg)}}}}.shine{{animation:sh 7s ease-in-out infinite {idx * .8:.1f}s}}"
           f"@keyframes fl{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-4px)}}}}.flt{{animation:fl 5s ease-in-out infinite {-idx * 1.1:.1f}s}}"
           "@keyframes pg{from{transform:scaleX(0)}}.pbar{transform-box:fill-box;transform-origin:left;animation:pg 1.6s cubic-bezier(.2,.9,.3,1) .3s backwards}")
    return c


def finish_tile(c, body, watermark_slug=None, w=0, h=0):
    if watermark_slug:
        c.add(f'<g transform="rotate(-12 {w - 90} {h - 70})" opacity=".14">' + c.logo(watermark_slug, w - 90, h - 70, 190, INK) + "</g>")
    c.add(f'<g class="flt">{body}</g>', f'<rect class="shine" x="-170" y="-30" width="130" height="{h + 60}" fill="url(#shine)"/>')


# ============================================================================= CARD 10: competitive programming
def card_platform(D, p, idx):
    w, h = 420, 244
    col = ACC[p["color"]]
    c = solid_tile(f"cp-{p['key']}", w, h, col, f"{p['name']} profile card", idx)
    val = D["lc"] if p["key"] == "leetcode" else p.get("value")
    body = c.t(28, 64, p["name"], 34, "b", 800, INK) + c.t(28, 90, p["handle"], 14, "m", 400, darken(col, .55))
    if val is not None:
        goal = next((g for g in (25, 50, 100, 250, 500, 1000, 2000) if g > val), val or 1)
        body += c.t(28, 168, fmt_n(val), 64, "b", 800, INK) + c.t(28 + tw(fmt_n(val), 64, "b", 800) + 12, 168, p["unit"], 15, "m", 400, darken(col, .55))
        pct = min(1, val / goal)
        body += (f'<rect x="28" y="196" width="{w - 56}" height="9" rx="4.500" fill="{INK}" fill-opacity=".16"/>'
                 f'<rect class="pbar" x="28" y="196" width="{(w - 56) * pct:.1f}" height="9" rx="4.500" fill="{INK}"/>'
                 + c.t(w - 28, 228, f"next milestone: {goal}", 12, "m", 400, darken(col, .55), "end"))
    else:
        for k, ln in enumerate(wrap(p["tag"], 28, w - 120, "b", 700)[:2]):
            body += c.t(28, 134 + k * 33, ln, 28, "b", 700, INK)
        cw = tw("view profile", 13, "m", 400) + 28
        body += f'<rect x="28" y="196" width="{cw:.1f}" height="32" rx="16" fill="{INK}"/>' + c.t(28 + cw / 2, 217, "view profile", 13, "m", 400, col, "middle")
    finish_tile(c, body, p["icon"], w, h)
    c.tag("lc", D, darken(col, .5)) if p["key"] == "leetcode" else None
    return c


# ============================================================================= CARD 11: projects
TOPIC_ICON = {"react": "react", "javascript": "javascript", "html": "html5", "css": "css", "java": "openjdk", "nodejs": "nodedotjs", "node": "nodedotjs",
              "typescript": "typescript", "python": "python", "figma": "figma", "c": "c", "tailwindcss": "tailwindcss", "express": "express", "mongodb": "mongodb"}


def project_list(D):
    out = []
    for r in D["pinned"][:4]:
        topics = [t["topic"]["name"] for t in (r.get("repositoryTopics") or {}).get("nodes", [])]
        lang = (r.get("primaryLanguage") or {}).get("name") or "Markdown"
        slugs = [LANG_ICON[lang]] if lang in LANG_ICON else []
        slugs += [TOPIC_ICON[t] for t in topics if t in TOPIC_ICON and TOPIC_ICON[t] not in slugs]
        for extra in ("git", "github"):
            if len(slugs) < 3:
                slugs.append(extra)
        out.append(dict(name=r["name"], desc=r.get("description") or "No description yet. Open the repository to see what is inside.",
                        lang=lang, slugs=slugs[:4], url=r["url"]))
    if len(out) < 4:
        D["sample"].add("pinned")
        for n_, d_, l_, s_ in CONFIG["sample_projects"][len(out):4]:
            out.append(dict(name=n_, desc=d_, lang=l_, slugs=s_, url=f"https://github.com/{LOGIN}?tab=repositories"))
    return out


def card_project(D, pr, idx):
    w, h = 630, 250
    col = [TANG, BLUSH, SAGE, BUTTER][idx % 4]
    c = solid_tile(f"project-{idx + 1}", w, h, col, f"Project {pr['name']}", idx)
    muted = darken(col, .55)
    book = '<path d="M4 5c4-1 6 0 8 2 2-2 4-3 8-2v14c-4-1-6 0-8 2-2-2-4-3-8-2zM12 7v14" fill="none" stroke="%s" stroke-width="2" stroke-linejoin="round"/>' % INK
    name = pr["name"]
    while tw(name, 25, "b", 800) > w - 56 - 34 - 90:
        name = name[:-2]
    body = f'<g transform="translate(28 30) scale(1.05)">{book}</g>' + c.t(62, 52, name, 25, "b", 800, INK)
    cw = tw("Public", 12, "m", 400) + 20
    nx = 62 + tw(name, 25, "b", 800) + 12
    body += f'<rect x="{nx:.1f}" y="35" width="{cw:.1f}" height="24" rx="12" fill="none" stroke="{INK}" stroke-opacity=".55"/>' + c.t(nx + cw / 2, 51.500, "Public", 12, "m", 400, INK, "middle")
    lines = wrap(pr["desc"], 17, w - 56, "b", 500)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = lines[1].rstrip(" .,") + "\u2026"
        while tw(lines[1], 17, "b", 500) > w - 56:
            lines[1] = lines[1][:-2] + "\u2026"
    for k, ln in enumerate(lines):
        body += c.t(28, 104 + k * 26, ln, 17, "b", 500, INK)
    lw = tw(pr["lang"], 13, "m", 400) + 34
    body += (f'<rect x="28" y="156" width="{lw:.1f}" height="28" rx="14" fill="{INK}"/><circle cx="44" cy="170" r="5" fill="{col}"/>'
             + c.t(56, 175, pr["lang"], 13, "m", 400, TEXT))
    for k, s_ in enumerate(pr["slugs"]):
        cx = 45 + k * 44
        body += f'<circle cx="{cx}" cy="216" r="17" fill="{INK}" fill-opacity=".9"/>' + c.logo(s_, cx, 216, 18, TEXT)
    finish_tile(c, body, pr["slugs"][0] if pr["slugs"] else None, w, h)
    c.tag("pinned", D, darken(col, .5))
    return c


# ============================================================================= CARD 12: link buttons + footer
def card_link(i, label, slug):
    w, h = 172, 58
    c = Card(f"link-{label.lower().replace(' ', '')}", w, h, f"{label} link")
    col = [TANG, BUTTER, SAGE, BLUSH][i % 4]
    bc = BRAND.get(slug, TEXT)
    bc = TEXT if lum(bc) < .22 else bc
    size = 14
    while tw(label, size, "b", 700) > w - 70:
        size -= 1
    c.d(f'<linearGradient id="ul" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{col}" stop-opacity="0"/><stop offset=".5" stop-color="{col}"/><stop offset="1" stop-color="{col}" stop-opacity="0"/></linearGradient>',
        '<filter id="gl" x="-20%" y="-300%" width="140%" height="700%"><feGaussianBlur stdDeviation="3"/></filter>')
    c.anim("@keyframes gl{0%,100%{opacity:.55}50%{opacity:1}}.gl{animation:gl 2.8s ease-in-out infinite}")
    c.add(f'<circle cx="30" cy="27" r="16" fill="{PANEL}" stroke="{BORDER}"/>', c.logo(slug, 30, 27, 17, bc), c.t(55, 32, label, size, "b", 700, TEXT),
          f'<g class="gl"><rect x="20" y="{h - 12}" width="{w - 40}" height="3" rx="1.500" fill="url(#ul)" filter="url(#gl)"/><rect x="20" y="{h - 11}" width="{w - 40}" height="2" rx="1" fill="url(#ul)"/></g>')
    return c


def card_footer():
    c = Card("footer", 1280, 86, "Thanks for stopping by")
    msg = "Thanks for stopping by \u2014 let's build something that scales."
    c.add(c.t(40, 53, "$", 22, "m", 400, TANG))
    c.add(typewriter(c, [msg], 70, 53, 22, "m", 400, TEXT, 12, hold=.8, type_dt=.06, del_dt=.02))
    return c


def card_title(name, text, sub):
    c = Card(name, 1280, 72, text)
    c.add(c.t(36, 46, text, 26, "b", 800, TEXT), c.t(1244, 45, sub, 13, "m", 400, MUTED, "end"))
    return c


# ============================================================================= README
def write_readme(D, projects):
    def img(f, w, alt):
        return f'<img src="profile/cards/{f}.svg" width="{w}" alt="{esc(alt)}"/>'
    centre = lambda inner: f'<p align="center">{inner}</p>\n'
    r = [f"<!-- generated by profile/render.py - edit CONFIG there, not this file -->\n"]
    r.append(centre(img("header", "100%", f"{CONFIG['name']}: GitHub profile header")))
    r.append(centre(f'<img src="https://komarev.com/ghpvc/?username={LOGIN}&label=Profile+views&color=FF8A3D&style=flat" alt="Profile views"/>'))
    for f, a in (("about", "About me as a chat"), ("tech-stack", "Tech stack")):
        r.append(centre(img(f, "100%", a)))
    r.append(centre(img("github-stats", "49%", "GitHub stats") + "\n  " + img("top-languages", "49%", "Most used languages")))
    for f, a in (("streak", "Contribution streak"), ("contribution-tetris", "Contribution Tetris"), ("contribution-activity", "Contribution activity, last 60 days"),
                 ("trophy-cabinet", "Trophy cabinet"), ("achievements", "GitHub achievements"), ("title-competitive", "Competitive programming")):
        r.append(centre(img(f, "100%", a)))
    r.append(centre("\n  ".join(f'<a href="{p["url"]}">{img("cp-" + p["key"], "32.4%", p["name"])}</a>' for p in CONFIG["platforms"])))
    r.append(centre(img("title-projects", "100%", "Projects")))
    for k in range(0, len(projects), 2):
        r.append(centre("\n  ".join(f'<a href="{p["url"]}">{img(f"project-{k + j + 1}", "49%", p["name"])}</a>' for j, p in enumerate(projects[k:k + 2]))))
    r.append(centre("\n  ".join(f'<a href="{u}">{img("link-" + l.lower().replace(" ", ""), "13.4%", l)}</a>' for l, u, _ in CONFIG["links"])))
    r.append(centre(img("footer", "100%", "Thanks for stopping by")))
    (ROOT.parent / "README.md").write_text("\n".join(r), encoding="utf-8")


# ============================================================================= main
def main():
    load_icons()
    D = load_github()
    load_avatar(D)
    load_achievements(D)
    load_leetcode(D)
    slugs = set(BRAND) | {s for _, _, rr in RINGS for s in rr} | set(LANG_ICON.values())
    ensure_icons(sorted(slugs))
    for f in OUT.glob("*.svg"):
        f.unlink()
    projects = project_list(D)
    cards = [card_header(D), card_about(D), card_tech(D), card_stats(D), card_langs(D), card_streak(D), card_tetris(D),
             card_activity(D), card_trophies(D), card_achievements(D),
             card_title("title-competitive", "Competitive Programming", "practice & design platforms"),
             *[card_platform(D, p, i) for i, p in enumerate(CONFIG["platforms"])],
             card_title("title-projects", "Projects", "pinned repositories"),
             *[card_project(D, p, i) for i, p in enumerate(projects)],
             *[card_link(i, l, s) for i, (l, u, s) in enumerate(CONFIG["links"])], card_footer()]
    print(f"rendering {len(cards)} cards ({'STATIC' if STATIC else 'animated'}) -> {OUT}")
    for c in cards:
        c.save()
    write_readme(D, projects)
    if D["sample"] or FONT_FALLBACK_USED:
        warn("sample data used for:", sorted(D["sample"]), "| fallback fonts:", FONT_FALLBACK_USED)


if __name__ == "__main__":
    main()
