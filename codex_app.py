import base64, json, math, os, shutil, sys, time
from pathlib import Path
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
FIELDS = [("sci","Scientific name"),("habitat","Habitat"),("region","Region"),("diet","Diet or energy"),("size","Height (m)"),("from","Appears (Myr)"),("to","Extinct (Myr)"),("desc","Description"),("notes","Notes")]

def decode(url):
    return QImage.fromData(base64.b64decode(url.split(",", 1)[1]))

def encode(img):
    b = QBuffer(); b.open(QIODevice.WriteOnly); img.save(b, "PNG")
    return "data:image/png;base64," + bytes(b.data().toBase64()).decode()

def lift(img, strength=3):
    w, h = img.width(), img.height()
    bg = img.scaled(max(1, w//24), max(1, h//24), Qt.IgnoreAspectRatio, Qt.SmoothTransformation).scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    g, b = img.convertToFormat(QImage.Format_Grayscale8), bg.convertToFormat(QImage.Format_Grayscale8)
    out = img.convertToFormat(QImage.Format_RGBA8888)
    gp, bp, px, gs, os_ = bytes(g.constBits()), bytes(b.constBits()), bytearray(out.constBits()), g.bytesPerLine(), out.bytesPerLine()
    for y in range(h):
        for x in range(w):
            a = (.93 - gp[y*gs+x] / (bp[y*gs+x] + 1)) * strength * 255
            px[y*os_+x*4+3] = 0 if a < 0 else 255 if a > 255 else int(a)
    return QImage(bytes(px), w, h, os_, QImage.Format_RGBA8888).copy()

class Crop(QWidget):
    def __init__(s, img):
        super().__init__(); s.img = img; s.setMinimumSize(640, 420); s.whole()
    def whole(s):
        s.box = QRectF(s.img.rect()); s.anchor = None; s.update()
    def view(s):
        k = min(s.width()/s.img.width(), s.height()/s.img.height())
        return k, QRectF(0, 0, s.img.width()*k, s.img.height()*k)
    def pos(s, e):
        k, _ = s.view(); p = e.position()/k
        return QPointF(min(max(p.x(), 0), s.img.width()), min(max(p.y(), 0), s.img.height()))
    def mousePressEvent(s, e):
        p, b = s.pos(e), s.box
        s.anchor = p
        for c, opposite in ((b.topLeft(), b.bottomRight()), (b.topRight(), b.bottomLeft()), (b.bottomLeft(), b.topRight()), (b.bottomRight(), b.topLeft())):
            if (p-c).manhattanLength()*s.view()[0] < 30:
                s.anchor = opposite
    def mouseMoveEvent(s, e):
        if s.anchor is not None:
            s.box = QRectF(s.anchor, s.pos(e)).normalized(); s.update()
    def paintEvent(s, e):
        p = QPainter(s); k, r = s.view()
        p.fillRect(r, QColor("#efe2bd")); p.drawImage(r, s.img)
        b = QRectF(s.box.topLeft()*k, s.box.size()*k)
        shade = QPainterPath(); shade.addRect(r); shade.addRect(b)
        p.fillPath(shade, QColor(0, 0, 0, 150)); p.setPen(QPen(QColor("#ffb52e"), 2)); p.drawRect(b)
        for c in (b.topLeft(), b.topRight(), b.bottomLeft(), b.bottomRight()):
            p.fillRect(QRectF(c-QPointF(5, 5), QSizeF(10, 10)), QColor("#ffb52e"))

def develop(parent, img, fresh):
    d = QDialog(parent); d.setWindowTitle("Prepare plate"); v = QVBoxLayout(d)
    c = Crop(img); ink = QCheckBox("Lift ink off the paper"); ink.setChecked(fresh)
    v.addWidget(c); v.addWidget(ink)
    for text, fn in (("Turn", lambda: (setattr(c, "img", c.img.transformed(QTransform().rotate(90))), c.whole())), ("Whole picture", c.whole), ("Mount plate", d.accept)):
        btn = QPushButton(text); btn.clicked.connect(fn); v.addWidget(btn)
    if not d.exec():
        return None
    r = c.box.toRect()
    out = c.img.copy(r if r.width() > 10 and r.height() > 10 else c.img.rect())
    return lift(out) if ink.isChecked() else out

class Turn(QWidget):
    def __init__(s, parent, old, new, forward):
        super().__init__(parent); s.old, s.new, s.f = old, new, forward
        s.resize(parent.size()); s.t = 0
        s.a = QVariantAnimation(s, startValue=0.0, endValue=1.0, duration=700)
        s.a.valueChanged.connect(lambda t: (setattr(s, "t", t), s.update()))
        s.a.finished.connect(s.deleteLater); s.show(); s.a.start()
    def paintEvent(s, e):
        p = QPainter(s); w, h = s.width()/2, s.height(); r = s.old.devicePixelRatio()
        def half(pm, i, target):
            p.drawPixmap(target, pm, QRectF(i*w*r, 0, w*r, h*r))
        half(s.old if s.f else s.new, 0, QRectF(0, 0, w, h))
        half(s.new if s.f else s.old, 1, QRectF(w, 0, w, h))
        c = math.cos(s.t*math.pi); right = (c > 0) == s.f; lw = w*abs(c)
        leaf = QRectF(w if right else w-lw, 0, lw, h)
        half(s.old if c > 0 else s.new, 1 if right else 0, leaf)
        p.fillRect(leaf, QColor(0, 0, 0, int(110*(1-abs(c)))))

class Codex(QMainWindow):
    def __init__(s):
        super().__init__(); s.setWindowTitle("Codex Machine"); s.resize(1000, 700)
        s.db = json.loads(DATA.read_text("utf-8")) if DATA.exists() else None
        s.db = s.db or {"e": {}, "map": ""}; s.cur = None; s.last = 0
        s.backup(True)
        bar = s.addToolBar("Menu"); bar.setMovable(False)
        for text, fn in (("✚ New entry", lambda: s.edit()), ("Edit", lambda: s.cur and s.edit(s.cur)), ("◄ Page", lambda: s.step(-1)), ("Page ►", lambda: s.step(1)), ("Lineage", s.tree), ("Back up", lambda: s.backup(True))):
            bar.addAction(text, fn)
        s.q = QLineEdit(placeholderText="Search"); s.list = QListWidget()
        s.q.textChanged.connect(s.index); s.list.itemClicked.connect(lambda i: s.go(i.data(Qt.UserRole)))
        side = QWidget(); side.setFixedWidth(220); v = QVBoxLayout(side); v.addWidget(s.q); v.addWidget(s.list)
        s.book = QWidget(); h = QHBoxLayout(s.book); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
        s.left, s.right = QTextBrowser(), QTextBrowser(); h.addWidget(s.left); h.addWidget(s.right)
        main = QWidget(); m = QHBoxLayout(main); m.addWidget(side); m.addWidget(s.book); s.setCentralWidget(main)
        QShortcut(QKeySequence(Qt.Key_Left), s, lambda: s.step(-1)); QShortcut(QKeySequence(Qt.Key_Right), s, lambda: s.step(1))
        s.index(); s.show_entry()

    def ordered(s):
        return sorted(s.db["e"].values(), key=lambda e: e["name"].lower())
    def backup(s, force=False):
        if DATA.exists() and (force or time.time()-s.last > 300):
            BACKUPS.mkdir(exist_ok=True); s.last = time.time()
            shutil.copyfile(DATA, BACKUPS / f"codex-{time.strftime('%Y%m%d-%H%M%S')}.json")
            for f in sorted(BACKUPS.glob("codex-*.json"))[:-50]:
                f.unlink()
    def save(s):
        s.backup(); tmp = DATA.with_suffix(".tmp")
        tmp.write_text(json.dumps(s.db), "utf-8"); os.replace(tmp, DATA)
        s.statusBar().showMessage(f"Saved to {DATA}")
    def index(s):
        s.list.clear()
        for e in s.ordered():
            if s.q.text().lower() in json.dumps([e.get(k) for k in ("name","sci","kind","habitat","region","desc","custom")]).lower():
                i = QListWidgetItem(f"{e['name']} · {e['kind']}"); i.setData(Qt.UserRole, e["id"]); s.list.addItem(i)

    def show_entry(s):
        e = s.db["e"].get(s.cur)
        for pane in (s.left, s.right):
            pane.clear()
        if not e:
            s.left.setHtml("<h1>Codex Machine</h1><p>Pick an entry or add one.</p>"); return
        esc = lambda t: str(t).replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
        page = f"<h1>{esc(e['name'])}</h1><i>{esc(e.get('sci',''))}</i>"
        for n, p in enumerate(e["pics"]):
            img = decode(p["url"]).scaled(340, 380, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            s.left.document().addResource(QTextDocument.ImageResource, QUrl(f"p{n}"), img)
            page += f"<p align=center><img src='p{n}'><br>Plate {n+1}. {esc(p.get('cap',''))}</p>"
        s.left.setHtml(page)
        rows = [(l, e.get(k)) for k, l in FIELDS if k not in ("sci","desc")] + list(e["custom"])
        names = lambda ids: ", ".join(s.db["e"][i]["name"] for i in ids if i in s.db["e"])
        kin = set(e["kin"]) | {x["id"] for x in s.ordered() if e["id"] in x["kin"]}
        rows += [("Descended from", names([e.get("parent")])), ("Shares an ancestor with", names(kin)), ("Eats", names(e["eats"]))]
        s.right.setHtml(f"<p>{esc(e.get('desc',''))}</p>" + "".join(f"<p><b>{esc(l)}</b><br>{esc(v)}</p>" for l, v in rows if v))

    def go(s, id):
        names = [e["id"] for e in s.ordered()]
        forward = s.cur not in names or names.index(id) > names.index(s.cur)
        changed = id != s.cur; old = s.book.grab(); s.cur = id; s.show_entry()
        if changed:
            Turn(s.book, old, s.book.grab(), forward)
    def step(s, d):
        ids = [e["id"] for e in s.ordered()]
        if ids:
            s.go(ids[(ids.index(s.cur)+d) % len(ids)] if s.cur in ids else ids[0])

    def edit(s, id=None):
        old = s.db["e"].get(id)
        e = json.loads(json.dumps(old)) if old else {"id": f"e{int(time.time()*1000)}", "name": "", "kind": "Animal", "pics": [], "custom": [], "kin": [], "eats": []}
        others = [x for x in s.ordered() if x["id"] != e["id"]]
        e["kin"] = list(set(e["kin"]) | {x["id"] for x in others if e["id"] in x["kin"]})
        d = QDialog(s); d.setWindowTitle("Entry"); d.resize(560, 640); outer = QVBoxLayout(d)
        area = QScrollArea(widgetResizable=True); body = QWidget(); form = QFormLayout(body); area.setWidget(body); outer.addWidget(area)
        name = QLineEdit(e["name"]); kind = QComboBox(); kind.addItems(["Animal","Plant","Fungus","Other"]); kind.setCurrentText(e["kind"])
        form.addRow("Common name", name); form.addRow("Kind", kind); boxes = {}
        for k, l in FIELDS:
            boxes[k] = QPlainTextEdit(str(e.get(k, ""))); boxes[k].setFixedHeight(90 if k in ("desc","notes") else 32); form.addRow(l, boxes[k])
        parent = QComboBox(); parent.addItem("None", "")
        for x in others:
            parent.addItem(x["name"], x["id"])
        parent.setCurrentIndex(max(0, parent.findData(e.get("parent", "")))); form.addRow("Descended from", parent)
        picks = {}
        for k, l in (("kin","Shares an unnamed ancestor with"), ("eats","Eats")):
            w = picks[k] = QListWidget(); w.setFixedHeight(100)
            for x in others:
                i = QListWidgetItem(x["name"], w); i.setData(Qt.UserRole, x["id"]); i.setCheckState(Qt.Checked if x["id"] in e[k] else Qt.Unchecked)
            form.addRow(l, w)
        custom = QPlainTextEdit("\n".join(f"{a}: {b.replace(chr(10), ' / ')}" for a, b in e["custom"])); form.addRow("Your categories\n(Name: details)", custom)
        plates = QListWidget(); plates.setFixedHeight(90); form.addRow("Plates", plates)
        def draw():
            plates.clear(); plates.addItems([f"Plate {n+1} {p.get('cap','')}" for n, p in enumerate(e["pics"])])
        def add():
            f = QFileDialog.getOpenFileName(d, "Photo of a drawing", "", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)")[0]
            if f:
                r = QImageReader(f); r.setAutoTransform(True); img = r.read()
                if not img.isNull():
                    out = develop(d, img.scaled(900, 900, Qt.KeepAspectRatio, Qt.SmoothTransformation), True)
                    if out: e["pics"].append({"url": encode(out), "cap": ""}); draw()
        def crop():
            n = plates.currentRow()
            if n >= 0:
                out = develop(d, decode(e["pics"][n]["url"]), False)
                if out: e["pics"][n]["url"] = encode(out)
        def caption():
            n = plates.currentRow()
            if n >= 0:
                t, ok = QInputDialog.getText(d, "Caption", "Caption", text=e["pics"][n].get("cap",""))
                if ok: e["pics"][n]["cap"] = t; draw()
        def remove():
            if plates.currentRow() >= 0:
                e["pics"].pop(plates.currentRow()); draw()
        row = QHBoxLayout(); form.addRow(row)
        for text, fn in (("Add picture", add), ("Crop again", crop), ("Caption", caption), ("Remove", remove)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        draw()
        ok = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel); outer.addWidget(ok)
        ok.accepted.connect(d.accept); ok.rejected.connect(d.reject)
        if not d.exec() or not name.text().strip():
            return
        p, seen = parent.currentData(), set()
        while p in s.db["e"] and p not in seen:
            if p == e["id"]:
                QMessageBox.warning(s, "Lineage", "That ancestor is its own descendant."); p = None; break
            seen.add(p); p = s.db["e"][p].get("parent")
        e.update(name=name.text().strip(), kind=kind.currentText(), parent="" if p is None else parent.currentData())
        for k, _ in FIELDS:
            e[k] = boxes[k].toPlainText().strip()
        for k, w in picks.items():
            e[k] = [w.item(i).data(Qt.UserRole) for i in range(w.count()) if w.item(i).checkState() == Qt.Checked]
        e["custom"] = [[a.strip(), b.strip()] for a, _, b in (l.partition(":") for l in custom.toPlainText().splitlines()) if a.strip()]
        for x in others:
            if x["id"] not in e["kin"] and e["id"] in x["kin"]:
                x["kin"].remove(e["id"])
        s.db["e"][e["id"]] = e; s.save(); s.cur = e["id"]; s.index(); s.show_entry()

    def tree(s):
        E = s.db["e"]; up = {}
        def top(i):
            seen = set()
            while E[i].get("parent") in E and i not in seen:
                seen.add(i); i = E[i]["parent"]
            return i
        def find(i):
            return find(up[i]) if i in up else i
        for e in E.values():
            for k in e["kin"]:
                if k in E:
                    a, b = find(top(e["id"])), find(top(k))
                    if a != b: up[a] = b
        d = QDialog(s); d.setWindowTitle("Lineage"); d.resize(600, 500); v = QVBoxLayout(d)
        t = QTreeWidget(headerHidden=True); v.addWidget(t)
        def node(at, e):
            i = QTreeWidgetItem(at, [e["name"]])
            for c in s.ordered():
                if c.get("parent") == e["id"]: node(i, c)
        groups = {}
        for e in s.ordered():
            if e.get("parent") not in E: groups.setdefault(find(e["id"]), []).append(e)
        for members in groups.values():
            at = QTreeWidgetItem(t, ["Unnamed ancestor"]) if len(members) > 1 else t
            for e in members: node(at, e)
        t.expandAll(); d.exec()

app = QApplication(sys.argv); app.setStyle("Fusion")
app.setStyleSheet("""*{font-family:'Palatino Linotype',Palatino,serif;font-size:15px;border-radius:0}
QMainWindow,QDialog,QToolBar,QStatusBar{background:#454e47;color:#ffc14d}QLabel,QCheckBox{color:#ffc14d}
QPushButton,QToolButton{background:#2b302c;color:#ffc14d;border:4px outset #8a938b;padding:4px 10px}QPushButton:pressed,QToolButton:pressed{border-style:inset}
QTextBrowser,QListWidget,QLineEdit,QPlainTextEdit,QTreeWidget,QComboBox{background:#efe2bd;color:#241a0d;border:4px ridge #9a7a35}""")
w = Codex(); w.show(); sys.exit(app.exec())
