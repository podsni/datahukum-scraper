#!/usr/bin/env python3
"""Parse semua halaman peraturan DataHukum (pages/*.html) menjadi dataset JSON.

Dua template halaman:
  A. Modern (920 hal.): elemen ber-data-node-id (buku/bab/bagian/paragraf/pasal/
     penjelasan_pasal/penjelasan_umum) -> node terstruktur per pasal.
  B. Lama (82 hal., cth. BW, KHI): pasangan div .pasal-header + .content
     (+ .penjelasan / .notesMK) tanpa data-node-id -> dikelompokkan jadi pasal.

Per halaman diekstrak: judul, deskripsi meta, JSON-LD Legislation,
meta pengesahan per artikel (Disahkan/Diundangkan/LN/TLN),
daftar putusan MK (.mk-decisions), node/pasal, teks lengkap.

Status (Berlaku/Tidak berlaku/Inkonstitusional) diambil dari indeks direktori.
"""
import csv
import html as htmlmod
import json
import os
import re
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = os.path.join(HERE, "pages")
OUT_JSON = os.path.join(HERE, "datahukum_peraturan.json")
OUT_CSV = os.path.join(HERE, "datahukum_ringkasan.csv")

INDEX = {}
idx_path = os.path.join(HERE, "index_direktori.json")
if os.path.exists(idx_path):
    for it in json.load(open(idx_path, encoding="utf-8")):
        INDEX[it["url"].lstrip("/")] = it

COUNTED = ("div", "section", "article", "main")
SUB_KINDS = ("pasal-header", "content", "penjelasan", "notesMK")


def clean_text(s):
    s = htmlmod.unescape(s)
    s = re.sub(r"[ \t\r]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
             "link", "meta", "param", "source", "track", "wbr"}


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.title = ""
        self.description = ""
        self.json_ld = []
        self.in_title = False
        self.in_ld = False
        self.ld_buf = ""
        # artikel: stack of {uu_id, slug, kind, open_depth, meta}
        self.article_stack = []
        self.articles = []
        # node modern: stack of {node_id, node_type, doc_id, lang, open_depth, buf, subs}
        self.node_stack = []
        self.nodes = []
        # sub-div pasal: stack of (kind, open_depth)
        self.sub_stack = []
        # div pasal template lama: stack of {kind, open_depth, buf}
        self.flat_stack = []
        self.flat_divs = []
        # putusan MK
        self.mk_stack = []
        self.mk_texts = []
        # teks lengkap: isi <div class="maincontent"> (artikel <article> hanya
        # berisi header/meta; isi pasal ada di maincontent sebagai saudara)
        self.mc_stack = []
        self.mc_texts = []

    # ---------- helpers ----------
    def _in_article(self):
        return bool(self.article_stack)

    # ---------- parser events ----------
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") == "description":
            self.description = a.get("content", "")
        if tag in VOID_TAGS:
            # elemen void (<br>, <img>, <hr>, ...) tidak punya tag penutup:
            # menaikkan depth untuk mereka menggeser semua pencocokan
            # open_depth/close di bawahnya (pernah membuat teks_lengkap
            # kosong pada 179 halaman yang banyak <br> di dalam maincontent).
            return
        self.depth += 1
        cls = a.get("class", "").split()
        if tag == "title":
            self.in_title = True
        if tag == "script" and a.get("type") == "application/ld+json":
            self.in_ld = True
            self.ld_buf = ""
        if tag == "article" and "uu" in cls:
            m = re.search(r"uu--(original|amendment)", " ".join(cls))
            art = {"uu_id": a.get("data-uu-id", ""),
                   "slug": cls[-1] if cls else "",
                   "kind": m.group(1) if m else "",
                   "open_depth": self.depth, "meta": "", "node_count": 0}
            self.article_stack.append(art)
            self.articles.append(art)
        if "uu-meta" in cls and self.article_stack:
            self.article_stack[-1].setdefault("_meta_open", self.depth)
        if "mk-decisions" in cls:
            self.mk_stack.append({"open_depth": self.depth, "buf": []})
        if "maincontent" in cls:
            self.mc_stack.append({"open_depth": self.depth, "buf": []})
        if "data-node-id" in a:
            self.node_stack.append({
                "node_id": a["data-node-id"],
                "node_type": a.get("data-node-type", ""),
                "doc_id": a.get("data-doc-id", ""),
                "lang": a.get("data-language", ""),
                "open_depth": self.depth, "buf": [], "subs": {}})
        for kind in SUB_KINDS:
            if kind in cls and self.node_stack:
                self.sub_stack.append((kind, self.depth))
                self.node_stack[-1]["subs"].setdefault(kind, [])
                break
        # template lama: div pasal-header/content/penjelasan/notesMK
        for kind in SUB_KINDS:
            if kind in cls and tag == "div":
                self.flat_stack.append({"kind": kind, "open_depth": self.depth, "buf": []})
                break

    def handle_startendtag(self, tag, attrs):
        if tag in VOID_TAGS:
            return
        super().handle_startendtag(tag, attrs)

    def handle_endtag(self, tag):
        # tutup div .uu-meta: berhenti menangkap teks meta
        if self.article_stack and self.article_stack[-1].get("_meta_open") == self.depth:
            del self.article_stack[-1]["_meta_open"]
        # sub-div pasal (modern)
        if self.sub_stack and self.sub_stack[-1][1] == self.depth:
            self.sub_stack.pop()
        # node modern: tutup saat depth kembali ke open_depth
        if self.node_stack and self.node_stack[-1]["open_depth"] == self.depth:
            node = self.node_stack.pop()
            text = clean_text(" ".join(node["buf"]))
            subs = {k: clean_text(" ".join(v)) for k, v in node["subs"].items() if v}
            rec = {"node_id": node["node_id"], "node_type": node["node_type"],
                   "doc_id": node["doc_id"], "teks": text}
            if subs:
                rec["bagian"] = subs
            self.nodes.append(rec)
            if self.article_stack:
                self.article_stack[-1]["node_count"] += 1
        # div template lama
        if self.flat_stack and self.flat_stack[-1]["open_depth"] == self.depth:
            d = self.flat_stack.pop()
            self.flat_divs.append({"kind": d["kind"], "teks": clean_text(" ".join(d["buf"]))})
        # putusan MK
        if self.mk_stack and self.mk_stack[-1]["open_depth"] == self.depth:
            d = self.mk_stack.pop()
            self.mk_texts.append(clean_text(" ".join(d["buf"])))
        # maincontent
        if self.mc_stack and self.mc_stack[-1]["open_depth"] == self.depth:
            d = self.mc_stack.pop()
            self.mc_texts.append(clean_text(" ".join(d["buf"])))
        # artikel
        if self.article_stack and self.article_stack[-1]["open_depth"] == self.depth:
            self.article_stack.pop()
        if tag == "title":
            self.in_title = False
        if tag == "script" and self.in_ld:
            self.in_ld = False
            try:
                self.json_ld.append(json.loads(self.ld_buf))
            except Exception:
                pass
        self.depth -= 1

    def handle_data(self, data):
        if not data.strip():
            return
        if self.in_title:
            self.title += data
        if self.in_ld:
            self.ld_buf += data
        if self.article_stack:
            art = self.article_stack[-1]
            if "_meta_open" in art and self.depth >= art["_meta_open"]:
                art["meta"] += data
        if self.mc_stack:
            self.mc_stack[-1]["buf"].append(data)
        if self.node_stack:
            node = self.node_stack[-1]
            node["buf"].append(data)
            if self.sub_stack:
                kind = self.sub_stack[-1][0]
                if kind in node["subs"]:
                    node["subs"][kind].append(data)
        if self.flat_stack:
            self.flat_stack[-1]["buf"].append(data)
        if self.mk_stack:
            self.mk_stack[-1]["buf"].append(data)


def group_flat_divs(flat_divs):
    """Template lama: kelompokkan div berurutan jadi unit pasal."""
    units = []
    cur = None
    for d in flat_divs:
        if d["kind"] == "pasal-header":
            cur = {"node_id": "", "node_type": "pasal", "doc_id": "",
                   "teks": d["teks"], "bagian": {"pasal-header": d["teks"]}}
            units.append(cur)
        elif cur is not None:
            cur["bagian"][d["kind"]] = d["teks"]
            cur["teks"] = (cur["teks"] + "\n" + d["teks"]).strip()
        # div content/penjelasan tanpa header sebelumnya: abaikan
    return units


def parse_file(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    p = PageParser()
    p.feed(raw)
    legislation = None
    for obj in p.json_ld:
        if isinstance(obj, dict):
            for item in obj.get("@graph", []):
                if isinstance(item, dict) and item.get("@type") == "Legislation":
                    legislation = item
    # meta pengesahan dari artikel PERTAMA (original); ratakan ke satu baris
    # supaya regex tanggal tidak tertukar label (kasus BW/KHI: label kosong).
    meta = ""
    if p.articles:
        meta = re.sub(r"\s+", " ", clean_text(p.articles[0].get("meta", ""))).strip()

    def grab(pat):
        m = re.search(pat, meta, flags=re.I | re.S)
        return m.group(1).strip() if m else ""

    nodes = p.nodes
    template = "modern"
    if not nodes:
        nodes = group_flat_divs(p.flat_divs)
        template = "lama"
    full_text = "\n".join(p.mc_texts)
    return {
        "judul": clean_text(p.title),
        "deskripsi": p.description,
        "legislation": legislation,
        "disahkan": grab(r"Disahkan:\s*((?:(?!Diundangkan:|LN |Staatsblad).)+)"),
        "diundangkan": grab(r"Diundangkan:\s*((?:(?!LN |Staatsblad).)+)"),
        "lembaran_negara": grab(r"(LN Tahun[^\n]{0,80})"),
        "putusan_mk": p.mk_texts,
        "template": template,
        "jumlah_node": len(nodes),
        "jumlah_pasal": sum(1 for n in nodes if n["node_type"] == "pasal"),
        "artikel": [{k: v for k, v in a.items() if not k.startswith("_")}
                    for a in p.articles],
        "nodes": nodes,
        "teks_lengkap": full_text,
        "panjang_teks": len(full_text),
    }


def infer_missing_status(records):
    """Isi status/kategori/tipe yang kosong untuk halaman turunan
    (terjemahan Inggris & lampiran) dari peraturan induknya."""
    by_url = {r["url"]: r for r in records}
    filled = 0
    for r in records:
        if r.get("status"):
            continue
        fn = r["file"][len("peraturan_"):]
        base = None
        m = re.match(r"english_([A-Za-z]+)_(\d+)_Tahun_(\d+)", fn)
        if m:
            base = f"/peraturan/{m.group(1).upper()}_{m.group(2)}_Tahun_{m.group(3)}.html"
        if not base:
            m = re.match(r"(?:english_)?lampiran_uu_(\d+)_tahun_(\d+)", fn)
            if m:
                base = f"/peraturan/UU_{m.group(1)}_Tahun_{m.group(2)}.html"
        if base and base in by_url and by_url[base].get("status"):
            src = by_url[base]
            r["status"] = src["status"]
            r["kategori"] = r.get("kategori") or src.get("kategori", "")
            r["tipe"] = r.get("tipe") or src.get("tipe", "")
            r["status_sumber"] = f"turunan dari {base}"
            filled += 1
    return filled


def write_csv(records, path):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["url", "tipe", "kategori", "status", "judul", "disahkan", "diundangkan",
                    "lembaran_negara", "template", "jumlah_pasal", "jumlah_node", "panjang_teks"])
        for r in records:
            w.writerow([r["url"], r.get("tipe", ""), r.get("kategori", ""), r.get("status", ""),
                        r.get("judul", ""), r.get("disahkan", ""), r.get("diundangkan", ""),
                        r.get("lembaran_negara", ""), r.get("template", ""),
                        r.get("jumlah_pasal", ""), r.get("jumlah_node", ""),
                        r.get("panjang_teks", "")])


def file_to_url_map():
    """Petakan nama file lokal -> URL asli situs.

    Nama file dibuat dari URL dengan '/' -> '_', jadi rekonstruksi dari nama
    file saja TIDAK bisa dibalik (cth. 'peraturan/english/UU_..' vs
    'peraturan/english_UU_..' jadi file yang sama). Sumber kebenaran adalah
    manifest.csv (url,filename) yang ditulis saat download.
    """
    mapping = {}
    mp = os.path.join(HERE, "manifest.csv")
    if os.path.exists(mp):
        with open(mp, encoding="utf-8") as f:
            r = csv.reader(f)
            next(r, None)
            for row in r:
                if len(row) >= 2 and row[2] == "200":
                    mapping[row[1]] = row[0]
    # cadangan: daftar URL dari indeks + sitemap
    if not mapping:
        for fn in ("links_search.txt", "links_sitemap.txt"):
            p = os.path.join(HERE, fn)
            if os.path.exists(p):
                for line in open(p, encoding="utf-8"):
                    u = line.strip()
                    if u:
                        mapping[u.replace("/", "_")] = u
    idx = os.path.join(HERE, "index_direktori.json")
    if os.path.exists(idx):
        for it in json.load(open(idx, encoding="utf-8")):
            u = it.get("url", "").lstrip("/")
            if u:
                mapping[u.replace("/", "_")] = u
    return mapping


def main():
    files = sorted(f for f in os.listdir(PAGES) if f.endswith(".html"))
    print(f"mem-parse {len(files)} file...")
    f2u = file_to_url_map()
    records = []
    for i, fn in enumerate(files, 1):
        rel = f2u.get(fn)
        if rel is None:
            # fallback terakhir (tidak bisa dibalik sempurna untuk subfolder)
            rel = "peraturan/" + fn[len("peraturan_"):]
            print(f"  PERINGATAN: {fn} tidak ada di manifest, URL ditebak: {rel}")
        rec = {"url": "/" + rel, "file": fn}
        idx = INDEX.get(rel, {})
        rec["kategori"] = idx.get("kategori", "")
        rec["tipe"] = idx.get("tipe", "")
        rec["status"] = idx.get("status", "")
        rec["judul_direktori"] = idx.get("judul_lengkap", "")
        rec["induk_url"] = idx.get("induk_url", "")
        try:
            rec.update(parse_file(os.path.join(PAGES, fn)))
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
        records.append(rec)
        if i % 200 == 0:
            print(f"  {i}/{len(files)}")
    filled = infer_missing_status(records)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    write_csv(records, OUT_CSV)
    ok = sum(1 for r in records if "error" not in r)
    errs = [r for r in records if "error" in r]
    tot_pasal = sum(r.get("jumlah_pasal", 0) for r in records)
    tot_chars = sum(r.get("panjang_teks", 0) for r in records)
    print(f"SELESAI: {ok}/{len(records)} ter-parse, error {len(errs)}, status turunan terisi {filled}")
    for e in errs[:10]:
        print("  ERR:", e["url"], e["error"])
    print(f"total pasal: {tot_pasal:,}, total karakter teks: {tot_chars:,}")
    print("JSON:", OUT_JSON, f"{os.path.getsize(OUT_JSON)/1e6:.1f} MB")
    print("CSV:", OUT_CSV)


if __name__ == "__main__":
    main()
