#!/usr/bin/env python3
"""Scraper für die DSB-Bundesliga Luftpistole (bundesliga.dsb.de).

Die DSB-Seite zeigt nur die laufende Saison. Dieses Skript speichert deshalb
pro Saison eine JSON-Datei (data/seasons/<saison>.json). Wer es regelmäßig
laufen lässt, baut so über die Jahre ein eigenes Archiv auf.

Aufruf:  python3 scraper/scrape.py [--season 2026-27] [--leagues 1-bl-nord,1-bl-sued]
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

BASE = "https://bundesliga.dsb.de"
LEAGUES = {
    "1-bl-nord": {"name": "1. Bundesliga Nord", "tier": 1, "group": "Nord"},
    "1-bl-sued": {"name": "1. Bundesliga Süd", "tier": 1, "group": "Süd"},
    "2-bl-nord": {"name": "2. Bundesliga Nord", "tier": 2, "group": "Nord"},
    "2-bl-ost": {"name": "2. Bundesliga Ost", "tier": 2, "group": "Ost"},
    "2-bl-west": {"name": "2. Bundesliga West", "tier": 2, "group": "West"},
    "2-bl-suedwest": {"name": "2. Bundesliga Südwest", "tier": 2, "group": "Südwest"},
    "2-bl-sued": {"name": "2. Bundesliga Süd", "tier": 2, "group": "Süd"},
}
UA = "Mozilla/5.0 (compatible; buli-lp-stats/0.1)"
DELAY = 0.7  # Sekunden zwischen Requests, um den Server zu schonen


def fetch(path):
    url = path if path.startswith("http") else BASE + path
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                html = r.read().decode("utf-8", "replace")
            time.sleep(DELAY)
            return html
        except Exception as e:  # noqa: BLE001
            print(f"  Fehler bei {url}: {e} (Versuch {attempt + 1})", file=sys.stderr)
            time.sleep(3)
    raise RuntimeError(f"Konnte {url} nicht laden")


def txt(el):
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def to_int(s):
    s = (s or "").strip()
    return int(s) if re.fullmatch(r"-?\d+", s) else None


def season_for(date):
    """Saison beginnt im Sommer: Okt 2026 -> 2026-27."""
    y = date.year if date.month >= 7 else date.year - 1
    return f"{y}-{str(y + 1)[-2:]}"


def parse_date(s):
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


# ---------------------------------------------------------------- Tabelle
def parse_table(soup):
    h2 = soup.find("h2", string=re.compile("Tabelle"))
    rows = []
    if not h2:
        return rows
    table = h2.find_next("table")
    for tr in table.select("tbody tr"):
        tds = tr.find_all("td")
        rank = to_int(txt(tr.find("th")))
        name_div = tds[0].find("div", style=re.compile("min-width"))
        club_a = tds[0].find("a", href=re.compile("/verein/show/club/"))
        club_href = club_a["href"] if club_a else None
        club_id = re.search(r"/club/([0-9A-F-]+)/", club_href).group(1) if club_href else None
        btn = tds[0].find("button", attrs={"data-url": True})
        team_id = None
        if btn:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(btn["data-url"]).query)
            team_id = (q.get("tx_piidatash_setlist[team]") or [None])[0]
        def pair(td):
            spans = [to_int(s.get_text()) for s in td.find_all("span")]
            return [spans[0], spans[2]] if len(spans) >= 3 else [None, None]
        rows.append({
            "rank": rank,
            "team": txt(name_div),
            "team_id": team_id,
            "setlist_url": btn["data-url"] if btn else None,
            "club_id": club_id,
            "club_href": club_href,
            "ind_points": pair(tds[1]),
            "team_points": pair(tds[2]),
        })
    return rows


# ---------------------------------------------------------------- Wettkämpfe
def parse_side(td):
    """Zelle eines Einzelduells: Ringzahl + evtl. Stechergebnis-Badge."""
    total, shootoff = None, None
    for sp in td.find_all("span"):
        t = sp.get_text(strip=True)
        if sp.get("title") == "Stechergebnis":
            shootoff = to_int(t)
        elif to_int(t) is not None:
            total = to_int(t)
    if total is None:
        total = to_int(txt(td))
    return total, shootoff


def parse_series(collapse):
    home, away = [], []
    if not collapse:
        return home, away
    tbl = collapse.find("table")
    if not tbl:
        return home, away
    for tr in tbl.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) != 4:
            break  # ab hier folgt der Stechbereich
        h, a = to_int(tds[0].get_text()), to_int(tds[3].get_text())
        if h is not None:
            home.append(h)
        if a is not None:
            away.append(a)
    return home, away


def parse_duel(li):
    row = li.find("div", class_="row")
    cols = row.find_all("div", recursive=False)
    pos = to_int(txt(cols[0]))
    home_name = txt(cols[2])
    away_name = txt(cols[4])
    tbl = cols[3].find("table")
    tds = tbl.find("tr").find_all("td", recursive=False) if tbl and tbl.find("tr") else []
    if len(tds) < 4:
        return None
    h_tot, h_so = parse_side(tds[0])
    a_tot, a_so = parse_side(tds[3])
    flags = [td.get("title") for td in tds if td.get("title")]
    coll = li.find("div", class_="collapse")
    hs, as_ = parse_series(coll)
    return {
        "pos": pos,
        "home": {"name": home_name, "total": h_tot, "point": to_int(tds[1].get_text()),
                 "shootoff": h_so, "series": hs},
        "away": {"name": away_name, "total": a_tot, "point": to_int(tds[2].get_text()),
                 "shootoff": a_so, "series": as_},
        "flags": sorted(set(flags)),
    }


def parse_matchdays(soup):
    days = []
    for pane in soup.select("div.tab-pane"):
        h2 = pane.find("h2")
        if not h2 or "Wettkampftag" not in h2.get_text():
            continue
        num = to_int(re.match(r"\s*(\d+)", h2.get_text()).group(1))
        date_h4 = h2.find_next_sibling("h4")
        date = parse_date(txt(date_h4)) if date_h4 else None
        day = {"day": num, "date": date.isoformat() if date else None, "matches": []}
        venue = None
        for el in pane.find_all(["div"], class_=["card-header", "list-group-item"]):
            classes = el.get("class", [])
            if "card-header" in classes:
                venue = txt(el)
                continue
            if "bg-light" not in classes:
                continue
            row = el.find("div", class_="row")
            cols = row.find_all("div", recursive=False)
            res = [to_int(td.get_text()) for td in cols[3].find_all("td")]
            if len(res) < 4:
                res = [None] * 4
            coll = el.find("div", class_="collapse")
            duels = []
            if coll:
                for li in coll.select("ul > li.list-group-item"):
                    d = parse_duel(li)
                    if d:
                        duels.append(d)
            mid = coll["id"].replace("collapse", "") if coll else None
            day["matches"].append({
                "id": mid,
                "no": to_int(txt(cols[0])),
                "time": txt(cols[1]),
                "venue": venue,
                "home": txt(cols[2]),
                "away": txt(cols[4]),
                "home_total": res[0], "home_points": res[1],
                "away_points": res[2], "away_total": res[3],
                "played": res[1] is not None and res[2] is not None,
                "duels": duels,
            })
        days.append(day)
    return days


# ---------------------------------------------------------------- Vereine/Kader
def parse_club(html):
    soup = BeautifulSoup(html, "lxml")
    start = soup.find(string=re.compile("TYPO3SEARCH_begin"))
    info = {"name": None, "verband": None, "website": None, "roster": []}
    # Personen-Links enthalten Jahrgang, Nationalität, Team
    for a in soup.select('a[href*="/person/person/"]'):
        href = a["href"]
        pid = re.search(r"/person/person/([0-9A-F-]+)", href).group(1)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
        g = lambda k: (q.get(f"tx_piidata_persondetail[{k}]") or [None])[0]  # noqa: E731
        info["roster"].append({
            "person_id": pid, "display": txt(a), "jahrgang": to_int(g("jahrgang")),
            "nation": g("nationalitaet"), "team": g("team"), "verein": g("verein"),
            "liga": g("liga"),
        })
        info["name"] = info["name"] or g("verein")
    web = soup.find("a", href=re.compile(r"^https?://(?!bundesliga\.dsb|maps\.|www\.openstreetmap|volltreffer)"))
    if web:
        info["website"] = web["href"]
    _ = start
    return info


def parse_setlist(html):
    """Setzliste eines Teams (per AJAX nachgeladen): {Name: Ausländerstatus} für A/EU/AS."""
    soup = BeautifulSoup(html, "lxml")
    out = {}
    for tr in soup.find_all("tr"):
        cells = tr.find_all(["th", "td"])  # Platz, Name, Ausländerstatus, Status, Schnitt, WK …
        badge = tr.find(attrs={"title": "Ausländerstatus"})
        if len(cells) < 3 or not badge or badge.name == "th":
            continue
        code = badge.get_text(strip=True)
        name = cells[1].get_text(" ", strip=True)
        if code in ("A", "EU", "AS") and name:
            out[name] = code
    return out


def normalize(out):
    """Ungespielte Begegnungen leeren und offensichtliche Datums-Tippfehler korrigieren."""
    y0 = int(out["season"][:4])
    for lg in out["leagues"].values():
        for d in lg["matchdays"]:
            if d["date"]:
                dd = dt.date.fromisoformat(d["date"])
                want = y0 if dd.month >= 7 else y0 + 1
                if dd.year != want:
                    d["date_original"] = d["date"]
                    d["date"] = dd.replace(year=want).isoformat()
            for m in d["matches"]:
                if not (m["home_total"] or m["away_total"] or m["home_points"] or m["away_points"]):
                    m["played"] = False
                    m["home_total"] = m["away_total"] = m["home_points"] = m["away_points"] = None
                    m["duels"] = []
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", help="z. B. 2026-27 (sonst aus den Datumsangaben ermittelt)")
    ap.add_argument("--leagues", default=",".join(LEAGUES))
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "seasons"))
    ap.add_argument("--no-clubs", action="store_true", help="Vereinsseiten (Kader) nicht laden")
    args = ap.parse_args()

    leagues_out = {}
    all_dates = []
    for slug in args.leagues.split(","):
        meta = LEAGUES[slug]
        print(f"Lade {meta['name']} …", file=sys.stderr)
        soup = BeautifulSoup(fetch(f"/luftpistole/{slug}"), "lxml")
        table = parse_table(soup)
        days = parse_matchdays(soup)
        all_dates += [d["date"] for d in days if d["date"]]
        clubs = {}
        if not args.no_clubs:
            for row in table:
                if row["club_href"]:
                    try:
                        clubs[row["team"]] = parse_club(fetch(row["club_href"]))
                    except RuntimeError as e:
                        print(f"  {e}", file=sys.stderr)
        foreign = {}
        for row in table:
            if row.get("setlist_url"):
                try:
                    foreign.update(parse_setlist(fetch(row["setlist_url"])))
                except RuntimeError as e:
                    print(f"  {e}", file=sys.stderr)
        leagues_out[slug] = {**meta, "slug": slug, "table": table, "matchdays": days, "clubs": clubs,
                             "foreign": foreign}

    season = args.season
    if not season:
        dates = sorted(dt.date.fromisoformat(d) for d in all_dates)
        # Median gegen Tippfehler wie 28.11.2029 auf der DSB-Seite
        season = season_for(dates[len(dates) // 2]) if dates else season_for(dt.date.today())
    out = {
        "season": season,
        "scraped_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "source": BASE + "/luftpistole",
        "leagues": leagues_out,
    }
    normalize(out)
    path = Path(args.out) / f"{season}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(m["duels"]) for l in leagues_out.values() for d in l["matchdays"] for m in d["matches"])
    print(f"Gespeichert: {path} ({n} Einzelduelle)", file=sys.stderr)


if __name__ == "__main__":
    main()
