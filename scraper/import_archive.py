#!/usr/bin/env python3
"""Importiert das DSB-Bundesliga-Archiv (Luftpistole) in data/seasons/<saison>.json.

Quelle: https://bundesliga.dsb.de/informationen/archiv (ZIP pro Saison).
Formate:
  * 2010-11 … 2023-24: PDFs "<code><wk>erg.pdf" (pdftotext -layout)
  * 2024-25: eine xlsx pro Liga, ein Blatt pro Wettkampftag
  * 2025-26: eine xlsx pro Wettkampftag, Namen als "Vorname Nachname"

Aufruf: python3 scraper/import_archive.py <entpacktes-archiv-verzeichnis> [--download]
Mit --download werden die ZIPs geladen und entpackt (inkl. verschachtelter ZIPs).
"""
import argparse
import datetime as dt
import io
import json
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "seasons"
ARCHIV_URL = "https://bundesliga.dsb.de/informationen/archiv"

GROUPS = {"nord": "Nord", "sued": "Süd", "süd": "Süd", "ost": "Ost", "west": "West",
          "suedwest": "Südwest", "südwest": "Südwest", "sw": "Südwest"}


def league_key(tier, group):
    g = {"Nord": "nord", "Süd": "sued", "Ost": "ost", "West": "west", "Südwest": "suedwest"}[group]
    return f"{tier}-bl-{g}"


def league_meta(tier, group):
    return {"name": f"{tier}. Bundesliga {group}", "tier": tier, "group": group,
            "slug": league_key(tier, group)}


# ------------------------------------------------------------------ Download
def download(dest: Path):
    dest.mkdir(parents=True, exist_ok=True)
    html = urllib.request.urlopen(ARCHIV_URL, timeout=60).read().decode("utf-8", "replace")
    urls = sorted(set(re.findall(r'https://[^"]*Archiv_Bundesliga_[0-9-]+\.zip', html)))

    def ext(zf, prefix):
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            if info.is_dir() or ".." in name.split("/"):
                continue
            data = zf.read(info)
            if name.lower().endswith(".zip"):
                try:
                    ext(zipfile.ZipFile(io.BytesIO(data)), prefix / Path(name).with_suffix(""))
                except zipfile.BadZipFile:
                    pass
                continue
            p = prefix / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)

    for u in urls:
        print("Lade", u, file=sys.stderr)
        data = urllib.request.urlopen(u, timeout=300).read()
        ext(zipfile.ZipFile(io.BytesIO(data)), dest / Path(u).stem)


# ------------------------------------------------------------------ Helpers
RE_NAME_SO = re.compile(r"^(.*?)\s*\((\d+(?:[.,]\d)?)\)\s*$")


def split_shootoff(name, so):
    """Stechwert, der im PDF direkt am Namen klebt („Krause, Claudia (9)“)."""
    m = RE_NAME_SO.match(name or "")
    if m:
        return m.group(1).strip(), so if so is not None else num(m.group(2))
    return name, so


def new_duel(pos, hn, ht, hp, ap, at, an, hso=None, aso=None):
    hn, hso = split_shootoff(hn, hso)
    an, aso = split_shootoff(an, aso)
    return {"pos": pos,
            "home": {"name": hn, "total": ht, "point": hp, "shootoff": hso, "series": []},
            "away": {"name": an, "total": at, "point": ap, "shootoff": aso, "series": []},
            "flags": []}


def new_match(home, away, ht=None, hp=None, ap=None, at=None, venue=None, time=None):
    return {"id": None, "no": None, "time": time, "venue": venue, "home": home, "away": away,
            "home_total": ht, "home_points": hp, "away_points": ap, "away_total": at,
            "played": hp is not None, "duels": []}


def finish_match(m):
    if len(m["duels"]) > 5:  # Paarung im PDF nicht erkannt: Zuordnung unsicher, Rest verwerfen
        m["duels"] = m["duels"][:5]
        m["home_total"] = m["away_total"] = None
    if m["duels"]:
        if m["home_total"] is None:
            m["home_total"] = sum(d["home"]["total"] or 0 for d in m["duels"])
            m["away_total"] = sum(d["away"]["total"] or 0 for d in m["duels"])
        if m["home_points"] is None:
            m["home_points"] = sum(d["home"]["point"] or 0 for d in m["duels"])
            m["away_points"] = sum(d["away"]["point"] or 0 for d in m["duels"])
            m["played"] = True
    return m


# ------------------------------------------------------------------ PDF
RE_TITLE = re.compile(r"Luftpistole\s+(?:(\d)\.\s*)?(Bundesliga|Regionalliga)\s+(\S+)\s*/\s*(\d+)\.\s*Wettkampf")
RE_DATE = re.compile(r"Stand:\s*(\d{2})\.(\d{2})\.(\d{4})")
RE_HEAD = re.compile(r"^(\S.*?)\s+(\d{1,4})\s+(\d)\s+(\d)\s+(\d{1,4})\s{2,}(\S.*?)\s*$")
RE_HEAD_WRAP = re.compile(r"^\s+(\d{3,4})\s+(\d)\s+(\d)\s+(\d{1,4})\s{2,}(\S.*?)\s*$")
# Gesamtergebnisse: 1–3 Ziffern; im PDF teils mit angeklebter Fußnote („36110“ = 361), Rest ignorieren
RE_DUEL = re.compile(r"^(\S.*?)\s{2,}(?:\((\d+(?:[.,]\d)?)\)\s+)?(\d{1,3})\d{0,2}\s+([01])\s+([01])\s+(\d{1,3})\d{0,2}"
                     r"\s+(?:\((\d+(?:[.,]\d)?)\)\s+)?(\S.*?)\s*$")


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", ".")
    f = float(s)
    return int(f) if f.is_integer() else f


def parse_pdf(path):
    text = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True,
                          text=True, check=True).stdout
    t = RE_TITLE.search(text)
    if not t:
        return None
    tier = int(t.group(1)) if t.group(1) else (2 if t.group(2) == "Regionalliga" else 1)
    group = GROUPS.get(t.group(3).lower().replace("ü", "ü"))
    if not group:
        return None
    d = RE_DATE.search(text)
    date = dt.date(int(d.group(3)), int(d.group(2)), int(d.group(1))).isoformat() if d else None
    day = {"day": int(t.group(4)), "date": date, "matches": []}
    cur, prev = None, None
    body = text.split("Tabelle")[0]
    for line in body.splitlines():
        line = line.rstrip()
        if not line.strip():
            continue
        w = RE_HEAD_WRAP.match(line)
        if w and prev:  # Vereinsname stand allein in der Zeile davor
            cur = new_match(prev.strip(), w.group(5).strip(), int(w.group(1)), int(w.group(2)),
                            int(w.group(3)), int(w.group(4)))
            day["matches"].append(cur)
            prev = None
            continue
        prev = line
        h = RE_HEAD.match(line)
        if h and (int(h.group(2)) > 500 or int(h.group(5)) > 500 or
                  int(h.group(3)) + int(h.group(4)) > 2):
            cur = new_match(h.group(1).strip(), h.group(6).strip(), int(h.group(2)),
                            int(h.group(3)), int(h.group(4)), int(h.group(5)))
            day["matches"].append(cur)
            continue
        m = RE_DUEL.match(line)
        if m and cur is not None and (int(m.group(3)) or int(m.group(6))):
            cur["duels"].append(new_duel(len(cur["duels"]) + 1, m.group(1).strip(), int(m.group(3)),
                                         int(m.group(4)), int(m.group(5)), int(m.group(6)),
                                         m.group(8).strip(), num(m.group(2)), num(m.group(7))))
    for mt in day["matches"]:
        finish_match(mt)
    return tier, group, day


# ------------------------------------------------------------------ XLSX
def _clean(row):
    return [c for c in row if c is not None and str(c).strip() not in ("", ":")]


def _is_num(c):
    if isinstance(c, (int, float)):
        return True
    return isinstance(c, str) and re.fullmatch(r"\d+(?:[.,]\d+)?", c.strip()) is not None


def parse_xlsx_rows(rows, day):
    """Gemeinsamer Parser für beide xlsx-Varianten."""
    cur, venue, time = None, None, None
    for raw in rows:
        r = _clean(raw)
        if not r:
            continue
        if isinstance(r[0], str) and r[0].strip() == "Ausrichter":
            venue = str(r[1]).strip() if len(r) > 1 else None
            continue
        if len(r) >= 2 and isinstance(r[1], (dt.datetime, dt.date)):
            day["date"] = r[1].date().isoformat() if isinstance(r[1], dt.datetime) else r[1].isoformat()
            continue
        if len(r) == 1 and isinstance(r[0], str) and re.match(r"\d{1,2}:\d{2}", r[0]):
            time = r[0].replace(" Uhr", "").strip()
            continue
        if not (isinstance(r[0], str) and isinstance(r[-1], str)) or len(r) < 2:
            if any(_is_num(c) for c in r):
                print(f"   übersprungen: {r}", file=sys.stderr)
            continue
        nums = [num(c) for c in r[1:-1] if _is_num(c)]
        a, b = str(r[0]).strip(), str(r[-1]).strip()
        if "nicht angetreten" in (a.lower(), b.lower()):
            cur = None
            continue
        if len(nums) == 0 and len(r) == 2 and ", " in a and ", " in b:
            continue  # nur Aufstellung, Ergebnis fehlt im Archiv
        if len(nums) == 0 and len(r) == 2:
            cur = new_match(a, b, venue=venue, time=time)  # Paarung ohne Ergebnis
            day["matches"].append(cur)
        elif len(nums) == 2:
            cur = new_match(a, b, None, nums[0], nums[1], None, venue, time)
            day["matches"].append(cur)
        elif len(nums) == 4 and (nums[0] > 500 or nums[3] > 500):
            cur = new_match(a, b, nums[0], nums[1], nums[2], nums[3], venue, time)
            day["matches"].append(cur)
        elif len(nums) >= 4 and cur is None:
            continue
        elif len(nums) >= 4:
            mid = nums[1:-1]
            pidx = [i for i, v in enumerate(mid) if isinstance(v, int) and v in (0, 1)]
            if len(pidx) < 2:
                print(f"   unklar: {r}", file=sys.stderr)
                continue
            p1, p2 = pidx[0], pidx[1]
            hso = next((v for i, v in enumerate(mid) if i < p1), None)
            aso = next((v for i, v in enumerate(mid) if i > p2), None)
            cur["duels"].append(new_duel(len(cur["duels"]) + 1, a, nums[0], mid[p1], mid[p2],
                                         nums[-1], b, hso, aso))
    for mt in day["matches"]:
        finish_match(mt)


def parse_xlsx_league(path):
    """2024-25: eine Datei pro Liga, Blätter 1..11."""
    import openpyxl
    m = re.search(r"(\d)\. BL LP (\w+)", path.name)
    tier, group = int(m.group(1)), GROUPS[m.group(2).lower()]
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    days = []
    for sn in wb.sheetnames:
        if not sn.strip().isdigit():
            continue
        day = {"day": int(sn), "date": None, "matches": []}
        parse_xlsx_rows(wb[sn].iter_rows(values_only=True), day)
        days.append(day)
    return tier, group, days


def parse_xlsx_day(path, tier, group):
    """2025-26: eine Datei pro Wettkampftag."""
    import openpyxl
    n = int(re.match(r"(\d+)", path.name).group(1))
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["Ergebnisse"] if "Ergebnisse" in wb.sheetnames else wb[wb.sheetnames[0]]
    day = {"day": n, "date": None, "matches": []}
    rows = list(ws.iter_rows(values_only=True))
    # Titelzeile ist maßgeblich (im Archiv liegen einzelne Dateien im falschen Ordner)
    m = re.match(r"\s*(\d)\.\s*Bundesliga\s+(\S+)", str(rows[0][0] if rows and rows[0] else ""))
    if m and m.group(2).lower() in GROUPS:
        tier, group = int(m.group(1)), GROUPS[m.group(2).lower()]
    parse_xlsx_rows(rows, day)
    return tier, group, day


# ------------------------------------------------------------------ Setzlisten (Ausländerstatus)
FOREIGN = ("AS", "EU", "A")
RE_SL_TITLE = re.compile(r"Setzliste\s+Luftpistole\s+(?:(\d)\.\s*)?Bundesliga\s+(\S+)")
RE_SL_ROW = re.compile(r"^(\S.*?,.*?)\s+(?:\d{1,3},\d{2}\s+)?[FSE](?:\s+(AS|EU|A))?(?=\s|$)")


def parse_setlist_pdf(path):
    """2010-11 … 2023-24: <code><wk>sl.pdf -> (tier, group, {Name: Kürzel})."""
    text = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True,
                          text=True, check=True).stdout
    t = RE_SL_TITLE.search(text)
    if not t:
        return None
    tier = int(t.group(1)) if t.group(1) else 1
    group = GROUPS.get(t.group(2).lower())
    if not group:
        return None
    out = {}
    for line in text.splitlines():
        m = RE_SL_ROW.match(line.rstrip())
        if m and m.group(2):
            out[m.group(1).strip().rstrip(",").strip()] = m.group(2)
    return tier, group, out


def parse_setlist_xlsx(path):
    """2025-26: Setzliste.xlsx je Liga (Spalten Platz, Status, Ausländerstatus, Mannschaft, Name)."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    m = re.match(r"\s*(\d)\.\s*Bundesliga\s+(\S+)", ws.title)
    if not m or m.group(2).lower() not in GROUPS:
        return None
    out, cols = {}, None
    for r in ws.iter_rows(values_only=True):
        if r and r[0] == "Platz":
            cols = {str(v).strip(): i for i, v in enumerate(r) if v}
            continue
        if not cols or "Ausländerstatus" not in cols or "Name" not in cols:
            continue
        code, name = r[cols["Ausländerstatus"]], r[cols["Name"]]
        if name and code and str(code).strip() in FOREIGN:
            out[str(name).strip()] = str(code).strip()
    return int(m.group(1)), GROUPS[m.group(2).lower()], out


# ------------------------------------------------------------------ Namen
PARTICLES = {"van", "von", "de", "der", "den", "da", "di", "del", "la", "le", "zu", "ten", "ter"}


def flip_names(season_data, known):
    """'Vorname Nachname' -> 'Nachname, Vorname' (bekannte Namen bevorzugt)."""
    def flip(n):
        if "," in n or not n.strip():
            return n
        parts = n.split()
        cands = [f"{' '.join(parts[i:])}, {' '.join(parts[:i])}" for i in range(1, len(parts))]
        for c in cands:
            if c.lower() in known:
                return c
        i = len(parts) - 1
        while i > 1 and parts[i - 1].lower() in PARTICLES:
            i -= 1
        return f"{' '.join(parts[i:])}, {' '.join(parts[:i])}" if len(parts) > 1 else n
    for lg in season_data["leagues"].values():
        if lg.get("foreign"):
            lg["foreign"] = {flip(k): v for k, v in lg["foreign"].items()}
        for d in lg["matchdays"]:
            for m in d["matches"]:
                for du in m["duels"]:
                    du["home"]["name"] = flip(du["home"]["name"])
                    du["away"]["name"] = flip(du["away"]["name"])


def collect_names(seasons):
    s = set()
    for sd in seasons.values():
        for lg in sd["leagues"].values():
            for d in lg["matchdays"]:
                for m in d["matches"]:
                    for du in m["duels"]:
                        for side in ("home", "away"):
                            if "," in du[side]["name"]:
                                s.add(du[side]["name"].lower())
    return s


# ------------------------------------------------------------------ Main
def season_of(dirname):
    m = re.search(r"(20\d\d)-(20\d\d)", dirname)
    return f"{m.group(1)}-{m.group(2)[-2:]}"


def apply_corrections(season, leagues):
    """Bekannte Namensfehler des Archivs berichtigen (data/korrekturen.json)."""
    f = Path(__file__).resolve().parent.parent / "data" / "korrekturen.json"
    for k in json.loads(f.read_text(encoding="utf-8"))["namen"]:
        if k["saison"] != season:
            continue
        hits = [d[s] for day in leagues.get(k["liga"], {}).get("matchdays", []) if day["day"] == k["wk"]
                for m in day["matches"] for s in ("home", "away") if m[s] == k["team"]
                for d in m["duels"] if d["pos"] == k["pos"] and d[s]["name"] == k["von"]]
        for h in hits:
            h["name"] = k["zu"]
        if len(hits) != 1:
            print(f"  Korrektur passt nicht ({len(hits)} Treffer): {k}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archive_dir")
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    base = Path(args.archive_dir)
    if args.download:
        download(base)

    seasons = {}
    for sdir in sorted(base.glob("Archiv_Bundesliga_*")):
        season = season_of(sdir.name)
        leagues = {}

        def put(tier, group, day):
            key = league_key(tier, group)
            lg = leagues.setdefault(key, {**league_meta(tier, group), "table": [], "matchdays": [], "clubs": {}})
            if any(d["day"] == day["day"] for d in lg["matchdays"]):
                print(f"  doppelt: {season} {key} WK {day['day']}", file=sys.stderr); return  # Datei liegt im Archiv doppelt (z. B. 2010-11 in verschachteltem Ordner)
            lg["matchdays"].append(day)

        # PDFs (nur Luftpistole-Ordner, keine Setzlisten/Finale)
        for pdf in sorted(sdir.rglob("*erg.pdf")):
            if not re.search(r"(lp|Buli LP|LP)", str(pdf.parent.relative_to(sdir)), re.I):
                continue
            res = parse_pdf(pdf)
            if res:
                put(*res)
        # xlsx (2024-25)
        for x in sorted(sdir.rglob("*BL LP*.xlsx")):
            tier, group, days = parse_xlsx_league(x)
            for d in days:
                put(tier, group, d)
        # xlsx (2025-26)
        for ldir in sorted(sdir.rglob("LP [12]. BL *")):
            m = re.match(r"LP (\d)\. BL (\S+)", ldir.name)
            tier, group = int(m.group(1)), GROUPS[m.group(2).lower()]
            for x in sorted(ldir.glob("*WK*Tag*.xlsx")):
                put(*parse_xlsx_day(x, tier, group))
        # Setzlisten: Ausländerstatus (A/EU/AS); 2024-25 enthält keinen
        sls = [parse_setlist_pdf(p) for p in sorted(sdir.rglob("*sl.pdf"))]
        sls += [parse_setlist_xlsx(p) for p in sorted(sdir.rglob("LP [12]. BL */Setzliste.xlsx"))]
        for res in filter(None, sls):
            tier, group, codes = res
            key = league_key(tier, group)
            if key in leagues and codes:
                leagues[key].setdefault("foreign", {}).update(codes)
        for lg in leagues.values():
            lg["matchdays"].sort(key=lambda d: d["day"])
        if leagues:
            seasons[season] = {"season": season, "source": ARCHIV_URL, "imported_from": "archiv",
                               "scraped_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                               "leagues": leagues}

    # Termine ergänzen, wo das Archiv keine Datumsangaben hat (Quelle: DSB-Wettkampfpläne)
    tf = ROOT / "data" / "termine.json"
    if tf.exists():
        termine = json.loads(tf.read_text(encoding="utf-8"))
        for season, sd in seasons.items():
            for key, lg in sd["leagues"].items():
                dates = termine.get(season, {}).get(key, {})
                for d in lg["matchdays"]:
                    if not d["date"] and str(d["day"]) in dates:
                        d["date"] = dates[str(d["day"])]

    known = collect_names(seasons)
    for f in OUT.glob("*.json"):
        known |= collect_names({f.stem: json.loads(f.read_text())})
    for sd in seasons.values():
        flip_names(sd, known)

    OUT.mkdir(parents=True, exist_ok=True)
    for season, sd in seasons.items():
        p = OUT / f"{season}.json"
        if p.exists() and json.loads(p.read_text()).get("imported_from") != "archiv":
            print(f"{season}: Live-Daten vorhanden, Archiv wird nicht übernommen", file=sys.stderr)
            continue
        apply_corrections(season, sd["leagues"])
        p.write_text(json.dumps(sd, ensure_ascii=False, indent=1), encoding="utf-8")
        n = sum(len(m["duels"]) for lg in sd["leagues"].values() for d in lg["matchdays"] for m in d["matches"])
        nm = sum(len(d["matches"]) for lg in sd["leagues"].values() for d in lg["matchdays"])
        print(f"{season}: {len(sd['leagues'])} Ligen, {nm} Begegnungen, {n} Duelle", file=sys.stderr)


if __name__ == "__main__":
    main()
