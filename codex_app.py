import base64, html, io, json, math, os, re, shutil, sys, time
from pathlib import Path
import numpy as np
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Image as RImage, Table, TableStyle, KeepTogether
from reportlab.platypus.tableofcontents import TableOfContents
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *

def home():
    p = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
    for d in p.parents:
        if d.suffix == ".app":
            return d.parent
    return p.parent

DATA, BACKUPS = home() / "codex-data.json", home() / "backups"
FIELDS = [("habitat","Habitat"),("region","Region"),("loco","Locomotion"),("diet","Diet or energy"),("group","Social structure"),("size","Height (m)"),("from","Appears (Myr)"),("to","Extinct (Myr)")]
KINDS = ["Body part","Locomotion","Feeding","Senses","Behavior","Life cycle","Other"]
RANKS = ["Domain","Kingdom","Phylum","Class","Order","Family","Genus","Species","Clade"]
x = html.escape
def tk(t): return (t.get("order", 99), t["name"].lower())
VERSION = "2.7"

def decode(url): return QImage.fromData(base64.b64decode(url.split(",", 1)[1]))
def encode(img):
    b = QBuffer(); b.open(QIODevice.WriteOnly); img.save(b, "PNG")
    return "data:image/png;base64," + bytes(b.data().toBase64()).decode()
def gray(img):
    g = img.convertToFormat(QImage.Format_Grayscale8)
    return np.array(np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()], dtype=np.float32)

def lift(img, k=3.0):
    w, h = img.width(), img.height()
    bg = img.convertToFormat(QImage.Format_Grayscale8).scaled(max(1, w//24), max(1, h//24), Qt.IgnoreAspectRatio, Qt.SmoothTransformation).scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    o = img.convertToFormat(QImage.Format_RGBA8888)
    px = np.array(np.frombuffer(o.constBits(), np.uint8).reshape(h, o.bytesPerLine())[:, :w*4]).reshape(h, w, 4)
    px[..., 3] = np.clip((.93 - gray(img) / (gray(bg) + 1)) * k * 255, 0, 255)
    return QImage(px.tobytes(), w, h, w*4, QImage.Format_RGBA8888).copy()

def framed(img, width):
    img = img.scaled(width-24, int(width*1.1), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    w, h = img.width()+24, img.height()+24
    out = QImage(w, h, QImage.Format_ARGB32); out.fill(QColor("#eadcb2")); p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode_Multiply); p.drawImage(12, 12, img); p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.setPen(QPen(QColor("#7c2a12"), 3)); p.drawRect(1, 1, w-3, h-3); p.setPen(QPen(QColor("#7c2a12"), 1)); p.drawRect(7, 7, w-15, h-15)
    p.setPen(QPen(QColor("#b08a3e"), 4))
    for X, Y, dx, dy in ((1, 1, 1, 1), (w-2, 1, -1, 1), (1, h-2, 1, -1), (w-2, h-2, -1, -1)):
        p.drawLine(X, Y, X+dx*22, Y); p.drawLine(X, Y, X, Y+dy*22)
    p.end(); return out

def form_dialog(parent, title, rows):
    d = QDialog(parent); d.setWindowTitle(title); f = QFormLayout(d)
    for l, w in rows: f.addRow(l, w)
    b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); b.accepted.connect(d.accept); b.rejected.connect(d.reject); f.addRow(b)
    d.resize(540, d.sizeHint().height()); r = d.exec(); form_dialog.keep = d; return r

def checks(parent, title, items, on):
    w = QListWidget()
    for i, label in items:
        it = QListWidgetItem(label, w); it.setData(Qt.UserRole, i); it.setCheckState(Qt.Checked if i in on else Qt.Unchecked)
    if form_dialog(parent, title, [("", w)]):
        return [w.item(n).data(Qt.UserRole) for n in range(w.count()) if w.item(n).checkState() == Qt.Checked]

def num(v):
    try: return float(v)
    except (TypeError, ValueError): return None

class Paint(QWidget):
    def __init__(s, bg, rng):
        super().__init__(); s.bg, s.erase = bg, False; s.rng = rng.scaled(600, 380).convertToFormat(QImage.Format_ARGB32) if rng else QImage(600, 380, QImage.Format_ARGB32)
        if not rng: s.rng.fill(Qt.transparent)
        s.setFixedSize(600, 380)
    def paintEvent(s, e):
        p = QPainter(s); p.fillRect(s.rect(), QColor("#b9c6b4"))
        if s.bg: p.drawImage(s.rect(), s.bg)
        p.setOpacity(.55); p.drawImage(0, 0, s.rng)
    def mousePressEvent(s, e):
        p = QPainter(s.rng); p.setCompositionMode(QPainter.CompositionMode_Clear if s.erase else QPainter.CompositionMode_Source)
        p.fillRect(QRect(e.position().toPoint() - QPoint(9, 9), QSize(18, 18)), QColor("#b3260f") if not s.erase else Qt.transparent); p.end(); s.update()
    mouseMoveEvent = mousePressEvent

class Crop(QWidget):
    def __init__(s, img):
        super().__init__(); s.img, s.pv = img, None; s.setMinimumSize(640, 420); s.whole()
    def whole(s): s.box = QRectF(s.img.rect()); s.anchor = None; s.update()
    def k(s): return min(s.width()/s.img.width(), s.height()/s.img.height())
    def pos(s, e):
        p = e.position()/s.k(); return QPointF(min(max(p.x(), 0), s.img.width()), min(max(p.y(), 0), s.img.height()))
    def mousePressEvent(s, e):
        p, b = s.pos(e), s.box; s.anchor = p
        for c, o in ((b.topLeft(), b.bottomRight()), (b.topRight(), b.bottomLeft()), (b.bottomLeft(), b.topRight()), (b.bottomRight(), b.topLeft())):
            if (p-c).manhattanLength()*s.k() < 30: s.anchor = o
    def mouseMoveEvent(s, e):
        if s.anchor is not None: s.box = QRectF(s.anchor, s.pos(e)).normalized(); s.update()
    def paintEvent(s, e):
        p = QPainter(s); k = s.k(); r = QRectF(0, 0, s.img.width()*k, s.img.height()*k)
        p.fillRect(r, QColor("#e3d3a4")); p.drawImage(r, s.pv or s.img)
        b = QRectF(s.box.topLeft()*k, s.box.size()*k); sh = QPainterPath(); sh.addRect(r); sh.addRect(b)
        p.fillPath(sh, QColor(0, 0, 0, 150)); p.setPen(QPen(QColor("#ffb52e"), 2)); p.drawRect(b)

def develop(parent, img, fresh):
    d = QDialog(parent); d.setWindowTitle("Prepare plate"); v = QVBoxLayout(d)
    c = Crop(img); ink = QCheckBox("Lift ink off the paper (live preview)"); ink.setChecked(fresh)
    k = QSlider(Qt.Horizontal); k.setRange(10, 80); k.setValue(30)
    def refresh(): c.pv = lift(c.img, k.value()/10) if ink.isChecked() else None; k.setEnabled(ink.isChecked()); c.update()
    def turn(): c.img = c.img.transformed(QTransform().rotate(90)); c.whole(); refresh()
    ink.toggled.connect(refresh); k.valueChanged.connect(refresh)
    v.addWidget(QLabel("Crop: drag a box or pull its corners. Ink strength:")); v.addWidget(c); v.addWidget(ink); v.addWidget(k)
    for t, fn in (("Turn", turn), ("Whole picture", c.whole), ("Mount plate", d.accept)):
        b = QPushButton(t); b.clicked.connect(fn); v.addWidget(b)
    refresh()
    if not d.exec(): return None
    r = c.box.toRect(); r = r if r.width() > 10 and r.height() > 10 else c.img.rect()
    return (c.pv or c.img).copy(r)

class Turn(QWidget):
    def __init__(s, parent, old, new, fwd):
        super().__init__(parent); s.old, s.new, s.f, s.t = old, new, fwd, 0; s.resize(parent.size())
        s.a = QVariantAnimation(s, startValue=0.0, endValue=1.0, duration=700); s.a.valueChanged.connect(lambda t: (setattr(s, "t", t), s.update()))
        s.a.finished.connect(s.deleteLater); s.show(); s.a.start()
    def paintEvent(s, e):
        p = QPainter(s); w, h, r = s.width()/2, s.height(), s.old.devicePixelRatio()
        half = lambda pm, i, t: p.drawPixmap(t, pm, QRectF(i*w*r, 0, w*r, h*r))
        half(s.old if s.f else s.new, 0, QRectF(0, 0, w, h)); half(s.new if s.f else s.old, 1, QRectF(w, 0, w, h))
        c = math.cos(s.t*math.pi); right = (c > 0) == s.f; lw = w*abs(c); leaf = QRectF(w if right else w-lw, 0, lw, h)
        half(s.old if c > 0 else s.new, 1 if right else 0, leaf); p.fillRect(leaf, QColor(0, 0, 0, int(110*(1-abs(c)))))

CSS = ""
def css(n): return f"h1{{color:#7c2a12;font-size:{int(n*1.8)}px}}h3{{color:#7c2a12}}a{{color:#7c2a12}}"
def qss(n): return """*{font-family:'Palatino Linotype',Palatino,serif;font-size:@Npx;border-radius:0}
QMainWindow,QDialog,QToolBar,QStatusBar,QMenuBar,QMenu{background:#454e47;color:#ffc14d}QLabel,QCheckBox{color:#ffc14d}
QMenuBar::item:selected,QMenu::item:selected{background:#ffc14d;color:#221500}
QPushButton,QToolButton{background:#2b302c;color:#ffc14d;border:3px outset #8a938b;padding:2px 8px}QPushButton:pressed,QToolButton:pressed{border-style:inset}
QLineEdit,QPlainTextEdit,QListWidget,QTreeWidget,QComboBox{background:#efe2bd;color:#241a0d;border:3px ridge #9a7a35}
#book{background:#1a1a17;border:8px inset #333}
QTextBrowser{color:#241a0d;border:4px double #9a7a35;background:qradialgradient(cx:.5,cy:.5,radius:.9,fx:.5,fy:.5,stop:0 #efe2bd,stop:.6 #eadcb2,stop:1 #cdb783)}""".replace("@N", str(n))
class Codex(QMainWindow):
    def __init__(s):
        super().__init__(); s.setWindowTitle(f"Codex Machine {VERSION}"); ag = QGuiApplication.primaryScreen().availableGeometry(); s.resize(min(1100, ag.width()), min(740, ag.height()))
        s.set = QSettings("CodexMachine", "Codex"); s.size = int(s.set.value("size", 13 if ag.width() <= 1100 else 15)); s.cur = None; s.last = 0; s.era = -1
        s.db = json.loads(DATA.read_text("utf-8")) if DATA.exists() else {}
        for k, v in (("e", {}), ("map", ""), ("taxa", {}), ("notes", {})): s.db.setdefault(k, v)
        for e in s.db["e"].values():
            for k, v in (("parts", []), ("expl", []), ("pics", []), ("custom", []), ("kin", []), ("eats", [])): e.setdefault(k, v)
        s.backup(True)
        mb = s.menuBar()
        def menu(title, items):
            m = mb.addMenu(title)
            for it in items:
                if it is None: m.addSeparator()
                else:
                    a = m.addAction(it[0], it[1])
                    if len(it) > 2: a.setShortcuts([QKeySequence(k) for k in it[2:]])
        menu("&File", [("New entry", lambda: s.edit(), "Ctrl+N"), ("Edit entry", lambda: s.edit_cur(), "Ctrl+E"), None, ("Export PDF book", s.pdf, "Ctrl+P"), ("Back up now", lambda: s.backup(True), "Ctrl+S"), None, ("Quit", s.close, "Ctrl+Q")])
        menu("&Book", [("Phylogenetic tree", s.phylo), ("Taxonomy", s.taxa), ("Explanations", s.glossary), ("Ancestry links", s.tree)])
        menu("&Views", [("Gallery", s.gallery), ("Timeline", s.timeline), ("Compare", s.compare), ("Food web", s.web), ("Sizes", s.sizes), ("Range map (this entry)", s.rangemap), ("Atlas of all ranges", s.atlas)])
        menu("&View", [("Bigger text", lambda: s.zoom(1), "Ctrl+=", "Ctrl++"), ("Smaller text", lambda: s.zoom(-1), "Ctrl+-"), ("Show or hide contents list", lambda: s.side.setVisible(not s.side.isVisible()), "F9"), ("Full screen", lambda: s.showNormal() if s.isFullScreen() else s.showFullScreen(), "F11"), ("Find", lambda: s.q.setFocus(), "Ctrl+F")])
        bar = s.addToolBar("Pages"); bar.setMovable(False)
        for t, fn in (("✚ New", lambda: s.edit()), ("Edit", lambda: s.edit_cur()), ("◄", lambda: s.step(-1)), ("►", lambda: s.step(1))): bar.addAction(t, fn)
        s.elab = QLabel("  Era: all time "); es = QSlider(Qt.Horizontal); es.setRange(-1, 500); es.setValue(-1); es.setFixedWidth(150); bar.addWidget(s.elab); bar.addWidget(es)
        es.valueChanged.connect(lambda v: (setattr(s, "era", v), s.elab.setText("  Era: all time " if v < 0 else f"  Era: +{v} Myr "), s.index()))
        s.q = QLineEdit(placeholderText="Search"); s.list = QTreeWidget(headerHidden=True); side = s.side = QWidget(); v = QVBoxLayout(side); v.addWidget(s.q); v.addWidget(s.list)
        s.q.textChanged.connect(s.index); s.list.currentItemChanged.connect(lambda i, _: i and i.data(0, Qt.UserRole) and s.go(i.data(0, Qt.UserRole)))
        s.book = QFrame(objectName="book"); h = QHBoxLayout(s.book); h.setSpacing(4)
        s.left, s.right = QTextBrowser(openLinks=False), QTextBrowser(openLinks=False)
        for pane in (s.left, s.right): pane.document().setDefaultStyleSheet(CSS); pane.anchorClicked.connect(s.link); h.addWidget(pane)
        main = QWidget(); m = QHBoxLayout(main); m.addWidget(side); m.addWidget(s.book); s.setCentralWidget(main)
        s.apply(); s.index()

    def apply(s):
        global CSS
        CSS = css(s.size); app.setStyleSheet(qss(s.size)); s.side.setFixedWidth(int(s.size*19))
        for p in (s.left, s.right): p.document().setDefaultStyleSheet(CSS)
        s.set.setValue("size", s.size); s.show_entry()
    def zoom(s, d): s.size = max(9, min(28, s.size+d)); s.apply()
    def ordered(s): return sorted(s.db["e"].values(), key=lambda e: (e.get("order", 99), e["name"].lower()))
    def backup(s, force=False):
        if DATA.exists() and (force or time.time()-s.last > 300):
            BACKUPS.mkdir(exist_ok=True); s.last = time.time(); shutil.copyfile(DATA, BACKUPS / f"codex-{time.strftime('%Y%m%d-%H%M%S')}.json")
            for f in sorted(BACKUPS.glob("codex-*.json"))[:-50]: f.unlink()
    def save(s):
        s.backup(); tmp = DATA.with_suffix(".tmp"); tmp.write_text(json.dumps(s.db), "utf-8"); os.replace(tmp, DATA); s.statusBar().showMessage(f"Saved to {DATA}")
    def seq(s):
        T = s.db["taxa"]; out = ["i:intro"]; by = lambda: sorted(T.values(), key=tk)
        def walk(tid):
            out.append("t:" + tid)
            out.extend(e["id"] for e in s.ordered() if e.get("taxon") == tid)
            for t in by():
                if (t.get("parent") or "") == tid and t["id"] != tid: walk(t["id"])
        for t in by():
            if (t.get("parent") or "") == "": walk(t["id"])
        loose = [e["id"] for e in s.ordered() if (e.get("taxon") or "") not in T]
        return out + (["t:_"] + loose if loose else [])
    def order(s): return [s.db["e"][i] for i in s.seq() if i in s.db["e"]]
    def edit_cur(s):
        if s.cur and str(s.cur).startswith("t:"): s.taxa()
        elif s.cur and s.cur != "i:intro": s.edit(s.cur)
    def index(s):
        T = s.db["taxa"]; q = s.q.text().lower(); L = s.list; L.blockSignals(True); L.clear(); cur = [None]
        hit = lambda e: q in json.dumps([e.get(k) for k in ("name","sci","kind","habitat","region","desc","parts","custom")]).lower()
        def leaf(par, e):
            i = QTreeWidgetItem(par, [e["name"]]); i.setData(0, Qt.UserRole, e["id"])
            if not s.alive(e): i.setForeground(0, QColor("#9a8a68"))
            if e["id"] == s.cur: cur[0] = i
        def build(tid, par):
            n = 0
            for t in sorted(T.values(), key=tk):
                if (t.get("parent") or "") == tid and t["id"] != tid:
                    it = QTreeWidgetItem(); it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable); it.setText(0, t["name"]); it.setData(0, Qt.UserRole, "t:" + t["id"]); f = it.font(0); f.setBold(True); it.setFont(0, f); it.setForeground(0, QColor("#7c2a12"))
                    c = build(t["id"], it)
                    if s.cur == "t:" + t["id"]: cur[0] = it
                    for e in s.ordered():
                        if e.get("taxon") == t["id"] and hit(e): leaf(it, e); c += 1
                    if c: par.addChild(it); n += c
            return n
        if not q:
            ih = QTreeWidgetItem(L, ["Introduction"]); ih.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable); ih.setData(0, Qt.UserRole, "i:intro"); f = ih.font(0); f.setBold(True); ih.setFont(0, f)
            if s.cur in (None, "i:intro"): cur[0] = ih
        build("", L.invisibleRootItem())
        loose = [e for e in s.ordered() if (e.get("taxon") or "") not in T and hit(e)]
        if loose:
            h = QTreeWidgetItem(L, ["Unclassified"]); h.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable); h.setData(0, Qt.UserRole, "t:_"); [leaf(h, e) for e in loose]
        L.expandAll()
        if cur[0]: L.setCurrentItem(cur[0])
        L.blockSignals(False)
    def alive(s, e):
        a, b = num(e.get("from")) or 0, num(e.get("to"))
        return s.era < 0 or (a <= s.era and (b is None or s.era <= b))
    def chain(s, tid):
        out = []
        while tid in s.db["taxa"] and len(out) < 30: out.insert(0, s.db["taxa"][tid]); tid = out[0].get("parent")
        return out
    def taxa_flat(s, pid="", depth=0):
        out = []
        for t in sorted(s.db["taxa"].values(), key=tk):
            if (t.get("parent") or "") == pid: out += [(t["id"], "   "*depth + f"{t['rank']} {t['name']}")] + s.taxa_flat(t["id"], depth+1)
        return out
    def notes_for(s, e):
        ids = [i for t in s.chain(e.get("taxon")) for i in t.get("expl", [])] + e["expl"]
        return [i for n, i in enumerate(ids) if i in s.db["notes"] and i not in ids[:n]]
    def rich(s, text):
        names = {e["name"].lower(): "e:"+e["id"] for e in s.db["e"].values()}; names.update({n["title"].lower(): "n:"+n["id"] for n in s.db["notes"].values()})
        return re.sub(r"\[\[(.+?)\]\]", lambda m: f'<a href="{names[m[1].lower()]}">{m[1]}</a>' if m[1].lower() in names else m[1], x(text).replace("\n", "<br>"))

    def front(s): return [n for n in s.db["notes"].values() if n.get("front")]
    def show_intro(s):
        roots = sorted([t for t in s.db["taxa"].values() if not t.get("parent")], key=tk)
        s.left.setHtml("<h1>The Codex</h1><p><i>A natural history of a world of wind, heat and focused light</i></p><p>This codex records the life of a world whose weather is violent and whose nights are dark. It is a work in progress. Each entry describes what has been observed, and where study is incomplete it says so. Read the introduction first, then the kingdoms in the order given: each opens with a title page that lists its groups and sets out the ideas needed to understand them.</p><h3>The kingdoms</h3><p>" + "<br><br>".join(f'<a href="t:{t["id"]}"><b>{x(t["name"])}</b></a><br>{s.rich(t.get("desc", ""))}' for t in roots) + "</p>")
        s.right.setHtml("<h3>The world</h3>" + "".join(f"<h3>{x(n['title'])}</h3><p>{s.rich(n['text'])}</p>" for n in sorted(s.front(), key=lambda n: ["n_heat", "n_lens", "n_dark"].index(n["id"]) if n["id"] in ["n_heat", "n_lens", "n_dark"] else 9)))
    def show_taxon(s, tid):
        T = s.db["taxa"]; loose = tid == "_"
        t = {"name": "Unclassified", "rank": "", "desc": "Entries not yet placed in any group.", "expl": []} if loose else T[tid]
        subs = [] if loose else [c for c in sorted(T.values(), key=tk) if (c.get("parent") or "") == tid]
        mem = [e for e in s.ordered() if ((e.get("taxon") or "") not in T) == loose and (loose or e.get("taxon") == tid)]
        def below(i):
            out = [e for e in s.ordered() if e.get("taxon") == i]
            for c in T.values():
                if (c.get("parent") or "") == i and c["id"] != i: out += below(c["id"])
            return out
        pool = mem if loose else below(tid); plates = [(e, e["pics"][0]) for e in pool if e["pics"]][:4]
        path = " › ".join(c["name"] for c in s.chain(tid)[:-1]) if not loose else ""
        page = f"<h1>{x(t['name'])}</h1><p><i>{x(t['rank'])}</i>{'<br>' + x(path) if path else ''}</p><p>{s.rich(t.get('desc', ''))}</p>"
        if plates:
            page += "<table cellpadding=6 align=center>"
            for n, (e, p) in enumerate(plates):
                s.left.document().addResource(QTextDocument.ImageResource, QUrl(f"tp{n}"), framed(decode(p["url"]), 150))
                page += ("<tr>" if n % 2 == 0 else "") + f'<td align=center><a href="e:{e["id"]}"><img src="tp{n}"></a><br><small>{x(e["name"])}</small></td>' + ("</tr>" if n % 2 else "")
            page += "</table>"
        s.left.setHtml(page)
        out = ""
        if subs: out += "<h3>Groups within</h3><p>" + "<br>".join(f'<a href="t:{c["id"]}">{x(c["name"])}</a> <small>({x(c["rank"])})</small>' for c in subs) + "</p>"
        if mem: out += "<h3>Entries</h3><p>" + "<br>".join(f'<a href="e:{e["id"]}">{x(e["name"])}</a>' for e in mem) + "</p>"
        for i in t.get("expl", []):
            if i in s.db["notes"]: out += f"<h3>{x(s.db['notes'][i]['title'])}</h3><p>{s.rich(s.db['notes'][i]['text'])}</p>"
        s.right.setHtml(out)
    def show_entry(s):
        if not s.cur or s.cur == "i:intro": return s.show_intro()
        if str(s.cur).startswith("t:"): return s.show_taxon(s.cur[2:])
        e = s.db["e"].get(s.cur)
        if not e:
            L = s.ordered(); s.left.setHtml(f"<h1>The Codex</h1><p>{len(L)} entries: " + ", ".join(f"{sum(e['kind']==k for e in L)} {k.lower()}" for k in ("Animal","Lenstroph","Fungus","Other")) + f"<br>{len(s.db['taxa'])} taxonomic groups, {len(s.db['notes'])} explanations.</p><p>Pick an entry, or press New entry. Arrow keys turn pages.</p>")
            s.right.setHtml("<h3>Entries</h3><p>" + "<br>".join(f'<a href="e:{e["id"]}">{x(e["name"])}</a>' for e in L) + "</p>"); return
        link = lambda ids: ", ".join(f'<a href="e:{i}">{x(s.db["e"][i]["name"])}</a>' for i in ids if i in s.db["e"])
        page = f"<h1>{x(e['name'])}</h1><p><i>{x(e.get('sci',''))}</i><br>{' › '.join(t['rank'] + ' <a href="t:' + t['id'] + '">' + x(t['name']) + '</a>' for t in s.chain(e.get('taxon')))}</p>"
        for n, p in enumerate(e["pics"]):
            s.left.document().addResource(QTextDocument.ImageResource, QUrl(f"p{n}"), framed(decode(p["url"]), 330))
            page += f"<p align=center><img src='p{n}'><br><small>Plate {n+1}. {x(p.get('cap',''))}</small></p>"
        page += "<table cellpadding=3>" + "".join(f"<tr><td><b>{l}</b></td><td>{x(e[k])}</td></tr>" for k, l in FIELDS if e.get(k)) + "</table>"
        s.left.setHtml(page)
        kin = set(e["kin"]) | {o["id"] for o in s.ordered() if e["id"] in o["kin"]}
        out = f"<p>{s.rich(e.get('desc',''))}</p>"
        for p in e["parts"]: out += f"<h3>{x(p['title'])} <small>({p['kind']})</small></h3><p>{s.rich(p['text'])}</p>"
        for a, b in e["custom"]: out += f"<p><b>{x(a)}</b><br>{s.rich(b)}</p>"
        if e.get("notes"): out += f"<p><b>Notes</b><br>{s.rich(e['notes'])}</p>"
        for l, v in (("Descended from", link([e.get("parent")])), ("Shares an ancestor with", link(kin)), ("Eats", link(e["eats"]))):
            if v: out += f"<p><b>{l}</b><br>{v}</p>"
        ex = s.notes_for(e)
        if ex: out += "<h3>Explanations</h3><p>" + " · ".join(f'<a href="n:{i}">{x(s.db["notes"][i]["title"])}</a>' for i in ex) + "</p>"
        s.right.setHtml(out)
    def link(s, u):
        k, _, i = u.toString().partition(":")
        if k == "e" and i in s.db["e"]: s.go(i)
        elif k == "t" and (i in s.db["taxa"] or i == "_"): s.go("t:" + i)
        elif k == "n" and i in s.db["notes"]:
            n = s.db["notes"][i]; d = QDialog(s); d.setWindowTitle(n["title"]); v = QVBoxLayout(d); b = QTextBrowser(openLinks=False)
            b.setHtml(f"<h2>{x(n['title'])}</h2><p>{s.rich(n['text'])}</p>"); b.anchorClicked.connect(lambda u: (d.accept(), s.link(u))); v.addWidget(b); d.resize(480, 360); d.exec()
    def go(s, id):
        if id == s.cur: return
        names = s.seq(); fwd = s.cur not in names or names.index(id) > names.index(s.cur)
        old = s.book.grab(); s.cur = id; s.show_entry(); s.index(); Turn(s.book, old, s.book.grab(), fwd)
    def step(s, d):
        ids = s.seq()
        if ids: s.go(ids[(ids.index(s.cur)+d) % len(ids)] if s.cur in ids else ids[0])

    def edit(s, id=None):
        old = s.db["e"].get(id); e = json.loads(json.dumps(old)) if old else {"id": f"e{int(time.time()*1000)}", "name": "", "kind": "Animal", "pics": [], "custom": [], "kin": [], "eats": [], "parts": [], "expl": []}
        others = [o for o in s.ordered() if o["id"] != e["id"]]; e["kin"] = list(set(e["kin"]) | {o["id"] for o in others if e["id"] in o["kin"]})
        d = QDialog(s); d.setWindowTitle("Entry"); d.resize(600, min(700, QGuiApplication.primaryScreen().availableGeometry().height()-60)); outer = QVBoxLayout(d)
        area = QScrollArea(widgetResizable=True); body = QWidget(); form = QFormLayout(body); area.setWidget(body); outer.addWidget(area)
        name = QLineEdit(e["name"]); kind = QComboBox(); kind.addItems(["Animal","Lenstroph","Fungus","Other"]); kind.setCurrentText(e["kind"]); form.addRow("Common name", name); form.addRow("Kind", kind)
        tax = QComboBox(); tax.addItem("Unclassified", "")
        for i, l in s.taxa_flat(): tax.addItem(l, i)
        tax.setCurrentIndex(max(0, tax.findData(e.get("taxon", "")))); form.addRow("Classification", tax)
        boxes = {}
        for k, l in [("sci","Scientific name")] + FIELDS + [("desc","Description"),("notes","Notes")]:
            boxes[k] = QPlainTextEdit(str(e.get(k, ""))); boxes[k].setFixedHeight(110 if k in ("desc","notes") else 32); form.addRow(l, boxes[k])
        def lst(label, items, add, change, remove):
            w = QListWidget(); w.setFixedHeight(100); row = QHBoxLayout(); form.addRow(label, w); form.addRow(row)
            for t, fn in (("Add", add), ("Edit", change), ("Remove", remove)): b = QPushButton(t); b.clicked.connect(fn); row.addWidget(b)
            return w
        def part(p=None):
            t, k, b = QLineEdit(p["title"] if p else ""), QComboBox(), QPlainTextEdit(p["text"] if p else ""); k.addItems(KINDS); b.setMinimumHeight(220)
            if p: k.setCurrentText(p["kind"])
            if form_dialog(d, "Section", [("Title", t), ("Kind", k), ("Text (use [[Name]] to link)", b)]) and t.text().strip(): return {"title": t.text().strip(), "kind": k.currentText(), "text": b.toPlainText().strip()}
        def dparts(): parts.clear(); parts.addItems([f"{p['title']} ({p['kind']})" for p in e["parts"]])
        def padd():
            if (p := part()): e["parts"].append(p); dparts()
        def pedit():
            if parts.currentRow() >= 0 and (p := part(e["parts"][parts.currentRow()])): e["parts"][parts.currentRow()] = p; dparts()
        def prem():
            if parts.currentRow() >= 0: e["parts"].pop(parts.currentRow()); dparts()
        parts = lst("Sections (body parts, locomotion, feeding…)", None, padd, pedit, prem); dparts()
        par = QComboBox(); par.addItem("None", "")
        for o in others: par.addItem(o["name"], o["id"])
        par.setCurrentIndex(max(0, par.findData(e.get("parent", "")))); form.addRow("Descended from", par)
        pk = {}
        for k, l in (("kin","Shares an unnamed ancestor with"), ("eats","Eats")):
            w = pk[k] = QListWidget(); w.setFixedHeight(90); form.addRow(l, w)
            for o in others:
                it = QListWidgetItem(o["name"], w); it.setData(Qt.UserRole, o["id"]); it.setCheckState(Qt.Checked if o["id"] in e[k] else Qt.Unchecked)
        ex = QPushButton("Attach explanations…"); form.addRow("Explanations", ex)
        def pickx():
            r = checks(d, "Explanations", [(i, n["title"]) for i, n in s.db["notes"].items()], e["expl"])
            if r is not None: e["expl"] = r
        ex.clicked.connect(pickx)
        custom = QPlainTextEdit("\n".join(f"{a}: {b.replace(chr(10), ' / ')}" for a, b in e["custom"])); form.addRow("Other categories\n(Name: details)", custom)
        plates = lst("Plates", None, lambda: addpic(), lambda: crop(), lambda: remove())
        def draw(): plates.clear(); plates.addItems([f"Plate {n+1} {p.get('cap','')}" for n, p in enumerate(e["pics"])])
        def addpic():
            f = QFileDialog.getOpenFileName(d, "Photo of a drawing", "", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)")[0]
            if f:
                r = QImageReader(f); r.setAutoTransform(True); img = r.read()
                if not img.isNull() and (out := develop(d, img.scaled(900, 900, Qt.KeepAspectRatio, Qt.SmoothTransformation), True)):
                    t, _ = QInputDialog.getText(d, "Caption", "Caption"); e["pics"].append({"url": encode(out), "cap": t}); draw()
        def crop():
            n = plates.currentRow()
            if n >= 0 and (out := develop(d, decode(e["pics"][n]["url"]), False)): e["pics"][n]["url"] = encode(out)
        def remove():
            if plates.currentRow() >= 0: e["pics"].pop(plates.currentRow()); draw()
        draw(); bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel); outer.addWidget(bb); bb.accepted.connect(d.accept); bb.rejected.connect(d.reject)
        if old:
            db_ = QPushButton("Delete entry"); bb.addButton(db_, QDialogButtonBox.DestructiveRole)
            db_.clicked.connect(lambda: QMessageBox.question(d, "Delete", f"Delete {e['name']}?") == QMessageBox.Yes and d.done(2))
        r = d.exec()
        if r == 2:
            s.db["e"].pop(e["id"]); [o.update(kin=[k for k in o["kin"] if k != e["id"]], eats=[k for k in o["eats"] if k != e["id"]], parent="" if o.get("parent") == e["id"] else o.get("parent")) for o in s.db["e"].values()]
            s.cur = None; s.save(); s.index(); s.show_entry(); return
        if not r or not name.text().strip(): return
        p, seen = par.currentData(), set()
        while p in s.db["e"] and p not in seen:
            if p == e["id"]: QMessageBox.warning(s, "Lineage", "That ancestor is its own descendant."); p = None; break
            seen.add(p); p = s.db["e"][p].get("parent")
        e.update(name=name.text().strip(), kind=kind.currentText(), taxon=tax.currentData(), parent="" if p is None else par.currentData())
        for k, w in boxes.items(): e[k] = w.toPlainText().strip()
        for k, w in pk.items(): e[k] = [w.item(i).data(Qt.UserRole) for i in range(w.count()) if w.item(i).checkState() == Qt.Checked]
        e["custom"] = [[a.strip(), b.strip()] for a, _, b in (l.partition(":") for l in custom.toPlainText().splitlines()) if a.strip()]
        for o in others:
            if e["id"] not in e["kin"] and e["id"] in o["kin"]: o["kin"].remove(e["id"])
        s.db["e"][e["id"]] = e; s.cur = e["id"]; s.save(); s.index(); s.show_entry()

    def taxa(s):
        d = QDialog(s); d.setWindowTitle("Taxonomy: ranks from domain down to species"); d.resize(600, 520); v = QVBoxLayout(d); t = QTreeWidget(headerHidden=True); v.addWidget(t)
        def fill():
            t.clear(); at = {"": t.invisibleRootItem()}
            for i, l in s.taxa_flat():
                it = QTreeWidgetItem([l.strip()]); it.setData(0, Qt.UserRole, i); at[s.db["taxa"][i].get("parent") or ""].addChild(it); at[i] = it
            t.expandAll()
        def sel(): it = t.currentItem(); return it.data(0, Qt.UserRole) if it else None
        def form(tx=None):
            n, r = QLineEdit(tx["name"] if tx else ""), QComboBox(editable=True); r.addItems(RANKS); r.setCurrentText(tx["rank"] if tx else RANKS[min(len(s.chain(sel())), 7)] if sel() else "Kingdom")
            b = QPlainTextEdit(tx.get("desc", "") if tx else ""); b.setMinimumHeight(120)
            return (n.text().strip(), r.currentText().strip(), b.toPlainText().strip()) if form_dialog(d, "Taxon", [("Name", n), ("Rank", r), ("Description", b)]) and n.text().strip() else None
        def add(under):
            if (f := form()): i = f"t{int(time.time()*1000)}"; s.db["taxa"][i] = {"id": i, "name": f[0], "rank": f[1], "parent": under or "", "expl": [], "desc": f[2]}; s.save(); fill()
        def edit():
            if sel() and (f := form(s.db["taxa"][sel()])): s.db["taxa"][sel()].update(name=f[0], rank=f[1], desc=f[2]); s.save(); fill()
        def expl():
            if sel() and (r := checks(d, "Explanations for this group and everything under it", [(i, n["title"]) for i, n in s.db["notes"].items()], s.db["taxa"][sel()]["expl"])) is not None: s.db["taxa"][sel()]["expl"] = r; s.save()
        def delete():
            i = sel()
            if i and not any(c.get("parent") == i for c in s.db["taxa"].values()) and not any(e.get("taxon") == i for e in s.db["e"].values()): del s.db["taxa"][i]; s.save(); fill()
            elif i: QMessageBox.information(d, "Taxonomy", "Remove or move its sub-groups and creatures first.")
        for tx, fn in (("Add under selected", lambda: add(sel())), ("Add top level", lambda: add("")), ("Edit", edit), ("Explanations…", expl), ("Delete", delete)):
            b = QPushButton(tx); b.clicked.connect(fn); v.addWidget(b)
        fill(); d.exec(); s.index(); s.show_entry()
    def glossary(s):
        d = QDialog(s); d.setWindowTitle("Explanations: ideas shared by many entries"); d.resize(520, 420); v = QVBoxLayout(d); w = QListWidget(); v.addWidget(w)
        def fill(): w.clear(); [w.addItem(n["title"]) for n in sorted(s.db["notes"].values(), key=lambda n: n["title"].lower())]
        def form(n=None):
            t, b = QLineEdit(n["title"] if n else ""), QPlainTextEdit(n["text"] if n else ""); b.setMinimumHeight(220)
            return (t.text().strip(), b.toPlainText().strip()) if form_dialog(d, "Explanation", [("Title", t), ("Text", b)]) and t.text().strip() else None
        def cur(): return next((i for i, n in s.db["notes"].items() if n["title"] == w.currentItem().text()), None) if w.currentItem() else None
        def add():
            if (f := form()): i = f"n{int(time.time()*1000)}"; s.db["notes"][i] = {"id": i, "title": f[0], "text": f[1]}; s.save(); fill()
        def edit():
            if cur() and (f := form(s.db["notes"][cur()])): s.db["notes"][cur()].update(title=f[0], text=f[1]); s.save(); fill()
        def delete():
            i = cur()
            if i: del s.db["notes"][i]; [o["expl"].remove(i) for o in list(s.db["e"].values()) + list(s.db["taxa"].values()) if i in o["expl"]]; s.save(); fill()
        for t, fn in (("Add", add), ("Edit", edit), ("Delete", delete)): b = QPushButton(t); b.clicked.connect(fn); v.addWidget(b)
        fill(); d.exec(); s.index(); s.show_entry()
    def tree(s):
        E = s.db["e"]; up = {}
        def top(i):
            seen = set()
            while E[i].get("parent") in E and i not in seen: seen.add(i); i = E[i]["parent"]
            return i
        def find(i): return find(up[i]) if i in up else i
        for e in E.values():
            for k in e["kin"]:
                if k in E:
                    a, b = find(top(e["id"])), find(top(k))
                    if a != b: up[a] = b
        d = QDialog(s); d.setWindowTitle("Lineage"); d.resize(600, 500); v = QVBoxLayout(d); t = QTreeWidget(headerHidden=True); v.addWidget(t)
        def node(at, e):
            i = QTreeWidgetItem(at, [e["name"]]); [node(i, c) for c in s.ordered() if c.get("parent") == e["id"]]
        groups = {}
        for e in s.ordered():
            if e.get("parent") not in E: groups.setdefault(find(e["id"]), []).append(e)
        for m in groups.values():
            at = QTreeWidgetItem(t, ["Unnamed ancestor"]) if len(m) > 1 else t
            [node(at, e) for e in m]
        t.expandAll(); d.exec()

    def view(s, title, build):
        d = QDialog(s); d.setWindowTitle(title); d.resize(900, 620); v = QVBoxLayout(d); sc = QGraphicsScene(); build(sc)
        g = QGraphicsView(sc); g.setBackgroundBrush(QColor("#efe2bd")); g.setRenderHint(QPainter.Antialiasing); v.addWidget(g); d.exec()
    def timeline(s):
        L = sorted(s.db["e"].values(), key=lambda e: num(e.get("from")) or 0); mx = max([10] + [num(e.get("to")) or num(e.get("from")) or 0 for e in L]) * 1.1
        def build(sc):
            for i, e in enumerate(L):
                a, b = num(e.get("from")) or 0, num(e.get("to")) or mx
                sc.addText(f"{e['name']}  ({e.get('from') or 0} to {e.get('to') or 'living'} Myr)").setPos(0, i*30)
                sc.addRect(280 + a/mx*560, i*30 + 6, max(4, (b-a)/mx*560), 14, QPen(Qt.NoPen), QColor("#7c2a12"))
        s.view("Timeline (million years)", build)
    def web(s):
        L = [e for e in s.ordered() if s.alive(e)]; P = {}
        def build(sc):
            for i, e in enumerate(L): a = i/len(L)*math.tau; P[e["id"]] = QPointF(300*math.cos(a), 240*math.sin(a))
            for e in L:
                for f in e["eats"]:
                    if f in P:
                        a, b = P[f], P[e["id"]]; sc.addLine(QLineF(a, b), QPen(QColor("#7c2a12"), 2)); g = math.atan2(b.y()-a.y(), b.x()-a.x()); m = a + (b-a)*.8
                        sc.addPolygon(QPolygonF([m, m - QPointF(14*math.cos(g-.4), 14*math.sin(g-.4)), m - QPointF(14*math.cos(g+.4), 14*math.sin(g+.4))]), QPen(Qt.NoPen), QColor("#7c2a12"))
            for e in L: t = sc.addText(e["name"]); t.setPos(P[e["id"]] - QPointF(t.boundingRect().width()/2, 10))
        s.view("Food web (arrows point from food to eater)", build)
    def sizes(s):
        L = [e for e in s.ordered() if s.alive(e) and num(e.get("size"))]; mx = max([1.7] + [num(e["size"]) for e in L])
        def build(sc):
            X = 0
            for n, m, u in [("Human", 1.7, None)] + [(e["name"], num(e["size"]), e["pics"][0]["url"] if e["pics"] else None) for e in L]:
                hg = m/mx*420
                if u: pm = QPixmap.fromImage(decode(u)).scaledToHeight(int(hg), Qt.SmoothTransformation); sc.addPixmap(pm).setPos(X, 420-hg); wd = pm.width()
                else: sc.addRect(X, 420-hg, 24, hg, QPen(Qt.NoPen), QColor("#241a0d")); wd = 24
                sc.addText(f"{n}\n{m} m").setPos(X, 430); X += max(wd, 90) + 20
        s.view("Plate of sizes (crop drawings tightly to compare fairly)", build)
    def gallery(s):
        d = QDialog(s); d.setWindowTitle("Gallery"); d.resize(900, 620); v = QVBoxLayout(d); w = QListWidget(); w.setViewMode(QListWidget.IconMode); w.setIconSize(QSize(200, 200)); w.setGridSize(QSize(230, 250)); w.setResizeMode(QListWidget.Adjust); v.addWidget(w)
        for e in s.ordered():
            if s.alive(e): it = QListWidgetItem(QIcon(QPixmap.fromImage(framed(decode(e["pics"][0]["url"]), 200))) if e["pics"] else QIcon(), e["name"]); it.setData(Qt.UserRole, e["id"]); w.addItem(it)
        w.itemActivated.connect(lambda i: (d.accept(), s.go(i.data(Qt.UserRole)))); d.exec()
    def compare(s):
        d = QDialog(s); d.setWindowTitle("Compare"); d.resize(1000, 640); g = QGridLayout(d)
        def col(n):
            c = QComboBox(); [c.addItem(e["name"], e["id"]) for e in s.ordered()]; b = QTextBrowser(openLinks=False); b.document().setDefaultStyleSheet(CSS); c.setCurrentIndex(min(n, c.count()-1))
            def fill():
                e = s.db["e"].get(c.currentData())
                if not e: return
                h = f"<h2>{x(e['name'])}</h2><p>{x(' › '.join(t['rank']+' '+t['name'] for t in s.chain(e.get('taxon'))))}</p>"
                if e["pics"]: b.document().addResource(QTextDocument.ImageResource, QUrl("p"), framed(decode(e["pics"][0]["url"]), 260)); h += "<p align=center><img src='p'></p>"
                b.setHtml(h + "<table cellpadding=3>" + "".join(f"<tr><td><b>{l}</b></td><td>{x(e[k])}</td></tr>" for k, l in FIELDS if e.get(k)) + f"</table><p>{s.rich(e.get('desc',''))}</p>" + "".join(f"<h3>{x(p['title'])}</h3><p>{s.rich(p['text'])}</p>" for p in e["parts"]))
            c.currentIndexChanged.connect(fill); fill(); g.addWidget(c, 0, n); g.addWidget(b, 1, n)
        col(0); col(1); d.exec()
    def rangemap(s):
        e = s.db["e"].get(s.cur)
        if not e: return
        d = QDialog(s); d.setWindowTitle(f"Range of {e['name']}"); v = QVBoxLayout(d)
        pt = Paint(decode(s.db["map"]) if s.db["map"] else None, decode(e["range"]) if e.get("range") else None); v.addWidget(pt)
        def mapimg():
            f = QFileDialog.getOpenFileName(d, "Your map drawing", "", "Pictures (*.png *.jpg *.jpeg *.webp)")[0]
            if f and (o := develop(d, QImage(f).scaled(900, 900, Qt.KeepAspectRatio, Qt.SmoothTransformation), True)): s.db["map"] = encode(o); pt.bg = o; pt.update()
        def mode(er): pt.erase = er
        for t, fn in (("Paint", lambda: mode(False)), ("Erase", lambda: mode(True)), ("Use my own map drawing…", mapimg), ("Save range", d.accept)):
            b = QPushButton(t); b.clicked.connect(fn); v.addWidget(b)
        if d.exec(): e["range"] = encode(pt.rng)
        s.save()
    def atlas(s):
        bg = QImage(600, 380, QImage.Format_ARGB32); bg.fill(QColor("#b9c6b4")); p = QPainter(bg)
        if s.db["map"]: p.drawImage(QRect(0, 0, 600, 380), decode(s.db["map"]))
        key = []; cols = ["#b3260f", "#1f4f8b", "#3d6b22", "#7a2c7a", "#b07400", "#006d6d"]
        for e in [e for e in s.ordered() if e.get("range") and s.alive(e)]:
            c = cols[len(key) % 6]; t = decode(e["range"]).convertToFormat(QImage.Format_ARGB32); q = QPainter(t); q.setCompositionMode(QPainter.CompositionMode_SourceIn); q.fillRect(t.rect(), QColor(c)); q.end()
            p.setOpacity(.55); p.drawImage(0, 0, t); key.append(f'<span style="color:{c}">■ {x(e["name"])}</span>')
        p.end(); d = QDialog(s); d.setWindowTitle("Atlas"); v = QVBoxLayout(d); l = QLabel(); l.setPixmap(QPixmap.fromImage(bg)); v.addWidget(l); v.addWidget(QLabel("  ".join(key) or "Paint some ranges first.")); d.exec()
    def phylo(s):
        T, E_ = s.db["taxa"], s.db["e"]; sc = QGraphicsScene(); y = [0]; xmax = [0]; step = 190
        d = QDialog(s); d.setWindowTitle("Phylogenetic tree: click any name to open it"); d.resize(1000, 680); v = QVBoxLayout(d)
        class View(QGraphicsView):
            def mousePressEvent(me, ev):
                it = me.itemAt(ev.position().toPoint())
                if it and it.data(0): d.accept(); s.go(it.data(0))
                else: super().mousePressEvent(ev)
        def label(text, x, yy, bold=False, eid=None):
            t = sc.addText(text); f = t.font(); f.setBold(bold); t.setFont(f); t.setDefaultTextColor(QColor("#7c2a12" if bold else "#241a0d")); t.setPos(x + 6, yy - t.boundingRect().height()/2); t.setZValue(2)
            if bold: sc.addRect(t.sceneBoundingRect(), QPen(Qt.NoPen), QColor("#efe2bd")).setZValue(1)
            if eid: t.setData(0, eid); t.setCursor(Qt.PointingHandCursor)
            xmax[0] = max(xmax[0], x + 12 + t.boundingRect().width())
        pen = QPen(QColor("#7c2a12"), 2)
        def node(tid, x, top=False):
            ys = []
            ents = [e for e in s.ordered() if e.get("taxon") == tid]
            kids = [t for t in sorted(T.values(), key=tk) if (t.get("parent") or "") == tid and t["id"] != tid]
            for t in kids:
                c = node(t["id"], x + step)
                if c is not None: ys.append(c)
            for e in ents:
                y[0] += 26; label(e["name"], x + step, y[0], eid=e["id"]); ys.append(y[0])
            if not ys: return None
            my = (min(ys) + max(ys)) / 2; t = T[tid]; label(f'{t["name"]}', x, my - 12, bold=True, eid="t:" + tid)
            sc.addLine(x, my, x + 14, my, pen); sc.addLine(x + 14, min(ys), x + 14, max(ys), pen)
            for yy in ys: sc.addLine(x + 14, yy, x + step, yy, pen)
            return my
        for t in sorted(T.values(), key=tk):
            if (t.get("parent") or "") == "": node(t["id"], 10); y[0] += 18
        loose = [e for e in s.ordered() if (e.get("taxon") or "") not in T]
        if loose:
            label("Unclassified", 10, y[0] + 26, bold=True)
            for e in loose: y[0] += 26; label(e["name"], 10 + step, y[0] + 26, eid=e["id"])
        g = View(sc); g.setBackgroundBrush(QColor("#efe2bd")); g.setRenderHint(QPainter.Antialiasing); v.addWidget(g); d.exec()
    def pdf(s):
        f = QFileDialog.getSaveFileName(s, "Export codex book", "codex.pdf", "PDF (*.pdf)")[0]
        if not f: return
        ink, red = HexColor("#241a0d"), HexColor("#7c2a12")
        st = lambda n, **k: ParagraphStyle(n, **{"fontName": "Times-Roman", "textColor": ink, "fontSize": 11, "leading": 15, "spaceAfter": 6, **k})
        body, H0, H1, H2 = st("b"), st("h0", fontName="Times-Bold", fontSize=30, leading=34, textColor=red), st("h1", fontName="Times-Bold", fontSize=22, leading=26, textColor=red), st("h2", fontName="Times-Bold", fontSize=13, textColor=red, spaceBefore=8)
        cl = lambda t: t.encode("cp1252", "replace").decode("cp1252")
        names = {e["name"].lower(): "e_"+e["id"] for e in s.db["e"].values()}; names.update({n["title"].lower(): "n_"+n["id"] for n in s.db["notes"].values()})
        R = lambda t: re.sub(r"\[\[(.+?)\]\]", lambda m: f'<a href="#{names[m[1].lower()]}" color="#7c2a12">{m[1]}</a>' if m[1].lower() in names else m[1], cl(x(t)).replace("\n", "<br/>"))
        def head(text, key, lvl, sty):
            p = Paragraph(f'<a name="{key}"/>{cl(x(text))}', sty); p.toc = (lvl, cl(text), key); return p
        class Doc(BaseDocTemplate):
            def afterFlowable(me, fl):
                if getattr(fl, "toc", None):
                    lvl, text, key = fl.toc; me.notify("TOCEntry", (lvl, text, me.page, "t_"+key)); me.canv.bookmarkPage("t_"+key); me.canv.addOutlineEntry(text, "t_"+key, lvl, 0)
        def deco(c, doc):
            W, Hh = letter; c.setFillColor(HexColor("#efe2bd")); c.rect(0, 0, W, Hh, 0, 1); c.setStrokeColor(red); c.setLineWidth(3); c.rect(24, 24, W-48, Hh-48); c.setLineWidth(.8); c.rect(30, 30, W-60, Hh-60)
            c.setFillColor(ink); c.setFont("Times-Roman", 10); c.drawCentredString(W/2, 38, str(doc.page))
        doc = Doc(f, pagesize=letter, title="Codex", leftMargin=.9*inch, rightMargin=.9*inch, topMargin=.9*inch, bottomMargin=.9*inch)
        doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=deco)])
        toc = TableOfContents(); toc.levelStyles = [st("l0", fontName="Times-Bold", fontSize=13, leading=20)] + [st(f"l{k}", leftIndent=14*k, leading=15, spaceAfter=0) for k in range(1, 5)]
        roots = sorted([t for t in s.db["taxa"].values() if not t.get("parent")], key=tk)
        intro = [head("Introduction", "intro", 0, H1), Paragraph("This codex records the life of a world whose weather is violent and whose nights are dark. It is a work in progress: each entry describes what has been observed, and where study is incomplete it says so. Read this introduction first, then the kingdoms in the order given. Each opens with a title page that lists its groups and sets out the ideas needed to understand them.", body), Paragraph("The kingdoms", H2)]
        intro += [Paragraph(f'<a href="#x_{t["id"]}" color="#7c2a12"><b>{cl(x(t["name"]))}</b></a>: {R(t.get("desc", ""))}', body) for t in roots]
        for n in sorted(s.front(), key=lambda n: ["n_heat", "n_lens", "n_dark"].index(n["id"]) if n["id"] in ["n_heat", "n_lens", "n_dark"] else 9): intro += [Paragraph(cl(x(n["title"])), H2), Paragraph(R(n["text"]), body)]
        story = [Spacer(1, 2*inch), Paragraph("The Codex", H0), Paragraph("A natural history of a world of wind, heat and focused light", body), PageBreak(), Paragraph("Contents", H1), toc, PageBreak()] + intro + [PageBreak()]
        depth = lambda tid: max(0, len(s.chain(tid)) - 1)
        def taxon_flow(tid):
            T = s.db["taxa"]; loose = tid == "_"
            t = {"name": "Unclassified", "rank": "", "desc": "Entries not yet placed in any group.", "expl": []} if loose else T[tid]; lv = 0 if loose else min(depth(tid), 3)
            fl = [Spacer(1, 1.2*inch), head(t["name"], "x_" + tid, lv, H0 if lv == 0 else H1), Paragraph(f"<i>{cl(x(t['rank']))}</i>", body)]
            if t.get("desc"): fl.append(Paragraph(R(t["desc"]), body))
            subs = [] if loose else [c for c in sorted(T.values(), key=tk) if (c.get("parent") or "") == tid]
            mem = [e for e in s.ordered() if ((e.get("taxon") or "") not in T) == loose and (loose or e.get("taxon") == tid)]
            if subs or mem: fl.append(Paragraph("In this group", H2))
            fl += [Paragraph(f'<a href="#x_{c["id"]}" color="#7c2a12">{cl(x(c["name"]))}</a> ({cl(x(c["rank"]))})', body) for c in subs]
            fl += [Paragraph(f'<a href="#e_{e["id"]}" color="#7c2a12">{cl(x(e["name"]))}</a>', body) for e in mem]
            for i in t.get("expl", []):
                if i in s.db["notes"]: fl += [Paragraph(cl(x(s.db["notes"][i]["title"])), H2), Paragraph(R(s.db["notes"][i]["text"]), body)]
            return fl + [PageBreak()]
        for it in s.seq():
            if it.startswith("i:"): continue
            if it.startswith("t:"):
                story += taxon_flow(it[2:]); continue
            e = s.db["e"][it]; lvl = min(depth(e["taxon"]) + 1, 4) if e.get("taxon") in s.db["taxa"] else 1
            story += [head(e["name"], "e_"+e["id"], lvl, H1), Paragraph(f"<i>{cl(x(e.get('sci','')))}</i>", body)]
            if s.chain(e.get("taxon")): story.append(Paragraph(cl(x(" > ".join(t["rank"]+" "+t["name"] for t in s.chain(e["taxon"])))), body))
            for n, p in enumerate(e["pics"]):
                im = framed(decode(p["url"]), 400); bf = QBuffer(); bf.open(QIODevice.WriteOnly); im.save(bf, "PNG")
                tb = Table([[RImage(io.BytesIO(bytes(bf.data())), width=im.width()*.75, height=im.height()*.75)], [Paragraph(f"<i>Plate {n+1}. {cl(x(p.get('cap','')))}</i>", body)]]); story.append(KeepTogether([tb, Spacer(1, 8)]))
            if e.get("desc"): story.append(Paragraph(R(e["desc"]), body))
            for p in e["parts"]: story += [Paragraph(f"{cl(x(p['title']))} ({p['kind']})", H2), Paragraph(R(p["text"]), body)]
            for a, b in e["custom"]: story += [Paragraph(cl(x(a)), H2), Paragraph(R(b), body)]
            for k, l in FIELDS:
                if e.get(k): story.append(Paragraph(f"<b>{l}:</b> {cl(x(e[k]))}", body))
            ex = s.notes_for(e)
            if ex: story.append(Paragraph("<b>Explanations:</b> " + " · ".join(f'<a href="#n_{i}" color="#7c2a12">{cl(x(s.db["notes"][i]["title"]))}</a>' for i in ex), body))
            story.append(PageBreak())
        if s.db["notes"]:
            story.append(head("Explanations", "expl", 0, H1))
            for i, n in sorted(s.db["notes"].items(), key=lambda kv: kv[1]["title"].lower()): story += [head(n["title"], "n_"+i, 1, H2), Paragraph(R(n["text"]), body)]
        try: doc.multiBuild(story); s.statusBar().showMessage(f"Exported {f}")
        except Exception as ex: QMessageBox.warning(s, "Export failed", str(ex))

class Keys(QObject):
    def eventFilter(s, o, ev):
        if ev.type() == QEvent.KeyPress and not ev.modifiers() and w.isActiveWindow() and ev.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            if isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit, QComboBox)): return False
            ids = w.seq()
            if ids: w.step(-1) if ev.key() == Qt.Key_Left else w.step(1) if ev.key() == Qt.Key_Right else w.go(ids[0 if ev.key() == Qt.Key_Home else -1])
            return True
        return False

app = QApplication(sys.argv); app.setStyle("Fusion")

def hook(t, v, tb):
    import traceback
    QMessageBox.critical(None, "Something went wrong", "".join(traceback.format_exception(t, v, tb))[-1500:])
sys.excepthook = hook
w = Codex(); keys = Keys(); app.installEventFilter(keys); w.show(); sys.exit(app.exec())
