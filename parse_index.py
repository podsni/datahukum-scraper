#!/usr/bin/env python3
"""Parse search/index.php (direktori DataHukum) menjadi indeks metadata JSON.

Menangkap: kategori, tipe, judul, URL halaman, judul lengkap, status
(Berlaku/Tidak berlaku), dan struktur pohon (peraturan anak di bawah induknya).
"""
import json
import re
from html.parser import HTMLParser

SRC = "search.html"
OUT = "index_direktori.json"


class DirParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.stack = []          # ('li', item) atau ('ul', is_tree) atau ('h', tag)
        self.current_category = None
        self.in_heading = None
        self.heading_text = ""
        self.in_title_link = False
        self.in_meta = False
        self.meta_depth = 0
        self.in_status = False

    def _current_item(self):
        for kind, obj in reversed(self.stack):
            if kind == "li":
                return obj
        return None

    def _li_depth(self):
        return sum(1 for kind, obj in self.stack if kind == "ul_tree")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        if tag in ("h2", "h3"):
            self.in_heading = tag
            self.heading_text = ""
        elif tag == "ul" and "category-tree" in cls:
            self.stack.append(("ul_tree", None))
        elif tag == "li" and "category-item" in cls:
            item = {
                "kategori": self.current_category,
                "tipe": a.get("data-reg-type", ""),
                "level_class": next((c for c in cls.split() if c.startswith("level-")), ""),
                "judul_singkat": "",
                "url": "",
                "judul_lengkap": "",
                "status": "",
                "kedalaman": self._li_depth(),
                "induk_url": "",
            }
            # induk = li terdekat di stack
            for kind, obj in reversed(self.stack):
                if kind == "li" and obj.get("url"):
                    item["induk_url"] = obj["url"]
                    break
            self.stack.append(("li", item))
            self.items.append(item)
        elif tag == "a" and "category-item-title" in cls:
            it = self._current_item()
            if it is not None:
                it["url"] = a.get("href", "")
                self.in_title_link = True
        elif tag == "div" and "category-item-meta" in cls:
            self.in_meta = True
            self.meta_depth = 1
        elif tag == "span" and "category-status" in cls and "category-status-stack" not in cls:
            self.in_status = True
        elif self.in_meta:
            self.meta_depth += 1

    def handle_endtag(self, tag):
        if tag in ("h2", "h3") and self.in_heading == tag:
            text = self.heading_text.strip()
            # heading kategori: bukan UI ('Kategori', 'Semua kategori')
            if text and text not in ("Kategori", "Semua kategori"):
                self.current_category = text
            self.in_heading = None
        elif tag == "ul":
            if self.stack and self.stack[-1][0] == "ul_tree":
                self.stack.pop()
        elif tag == "li":
            if self.stack and self.stack[-1][0] == "li":
                self.stack.pop()
        elif tag == "a" and self.in_title_link:
            self.in_title_link = False
        elif tag == "span" and self.in_status:
            self.in_status = False
        elif self.in_meta:
            self.meta_depth -= 1
            if self.meta_depth <= 0:
                self.in_meta = False

    def handle_data(self, data):
        if self.in_heading is not None:
            self.heading_text += data
            return
        it = self._current_item()
        if it is None:
            return
        if self.in_title_link:
            it["judul_singkat"] += data.strip()
        elif self.in_status:
            it["status"] += data.strip()
        elif self.in_meta:
            # span pertama di meta = judul lengkap; abaikan isi views (hidden)
            t = data.strip()
            if t and not it["judul_lengkap"]:
                it["judul_lengkap"] = t


def parse_directory(src=SRC, out=OUT):
    """Parse file direktori (search/index.php) -> daftar item unik (JSON)."""
    p = DirParser()
    with open(src, encoding="utf-8", errors="ignore") as f:
        p.feed(f.read())

    items = p.items
    # bersihkan judul lengkap yang masih kosong -> pakai judul singkat
    for it in items:
        if not it["judul_lengkap"]:
            it["judul_lengkap"] = it["judul_singkat"]

    # Direktori menampilkan tiap peraturan 2x: sekali di daftar datar
    # "Semua kategori" (kategori=None) dan sekali di bawah kategorinya.
    # Dedup per URL, utamakan entri yang punya kategori; gabungkan info
    # pohon (induk/kedalaman) dari kemunculan lain.
    by_url = {}
    for it in items:
        key = it["url"]
        cur = by_url.get(key)
        if cur is None:
            by_url[key] = it
            continue
        if not cur["kategori"] and it["kategori"]:
            it["induk_url"] = it["induk_url"] or cur["induk_url"]
            it["kedalaman"] = max(it["kedalaman"], cur["kedalaman"])
            by_url[key] = it
        else:
            if not cur["induk_url"]:
                cur["induk_url"] = it["induk_url"]
            cur["kedalaman"] = max(cur["kedalaman"], it["kedalaman"])
    items = sorted(by_url.values(), key=lambda x: (x["tipe"], x["url"]))

    with open(out, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    return items


def main():
    from collections import Counter
    items = parse_directory()
    print(f"total item direktori: {len(items)}")
    print("kategori:", len(set(i["kategori"] for i in items)))
    print("status:", Counter(i["status"] for i in items))
    print("tipe:", Counter(i["tipe"] for i in items).most_common(15))
    print("url unik:", len(set(i["url"] for i in items if i["url"])))
    print("tanpa url:", sum(1 for i in items if not i["url"]))
    print("contoh:", json.dumps(items[0], ensure_ascii=False))


if __name__ == "__main__":
    main()
