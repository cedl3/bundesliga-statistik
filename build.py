#!/usr/bin/env python3
"""Erzeugt die statische Website aus data/seasons/*.json nach site/.

Aufruf: python3 build.py
"""
import difflib
import json
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path

from html import escape

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "seasons"
OUT = ROOT / "site"
MIN_VALID = 300      # Ergebnisse darunter (Abbruch, Nichtantritt) zählen nicht in Schnitte
MIN_DUELS_LIFE = 30  # Mindestduelle für ewige Bestenliste
MIN_DUELS_SEASON = 5  # „Ungeschlagen“, Saisons ohne Niederlage
MIN_DUELS_AVG = 3     # Bester Schnitt einer Saison
REC_AVG_N = 25        # Länge „Bester ewiger Schnitt“ (gleich hoch wie Siegesserien-Kachel)


# ---------------------------------------------------------------- Helpers
def slugify(s):
    s = s.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "x"


def _raw_person_key(name):
    n = re.sub(r"\s+", " ", name.strip())
    n = re.sub(r"\s*,\s*", ", ", n)
    return slugify(n)


# Schütz*innen, die unter mehreren Schreibweisen/Namen auftauchen (data/schuetzen_alias.json)
_PALIAS_FILE = Path(__file__).resolve().parent / "data" / "schuetzen_alias.json"
PERSON_ALIAS, PERSON_DISPLAY = {}, set()
if _PALIAS_FILE.exists():
    _pa = json.loads(_PALIAS_FILE.read_text(encoding="utf-8"))
    for _g in _pa["gruppen"]:
        for _n in _g:
            PERSON_ALIAS[_raw_person_key(_n)] = _raw_person_key(_g[0])
    PERSON_DISPLAY = set(_pa.get("anzeigen", []))
TEAM_ALL_NAMES = {}  # Vereinsschlüssel -> alle je genutzten Namen (für die Suche)
FOREIGN = {}  # (saison, person_key) -> A/EU/AS, wird in main() gefüllt
PLACEHOLDER_NAMES = {"-", "–", "angetreten", "nicht angetreten"}


def person_key(name):
    k = _raw_person_key(name)
    return PERSON_ALIAS.get(k, k)


def base_key(k):
    """Vereinsschlüssel ohne Teamnummer (II, 2 …)."""
    return re.sub(r"-(i{1,3}|[1-3])$", "", k)


def _cp(s):
    return re.sub(r"(ii|2|i|1)$", "", re.sub(r"[^a-z0-9]", "", slugify(s)))


def host_side(m):
    """Welches Team richtet aus: 'home'/'away', 'neutral' (anderer Verein) oder None (keine Angabe)."""
    v = m.get("venue")
    if not v:
        return None
    vb, vc = base_key(team_key(v)), _cp(v)
    hit = []
    for side in ("home", "away"):
        tb, tc = base_key(team_key(m[side])), _cp(m[side])
        if tb == vb or tc == vc or difflib.SequenceMatcher(None, tc, vc).ratio() >= 0.85:
            hit.append(side)
    return hit[0] if len(hit) == 1 else "neutral"


def is_placeholder(name):
    return not name or name.strip().lower() in PLACEHOLDER_NAMES


_ALIAS_FILE = Path(__file__).resolve().parent / "data" / "vereine_alias.json"
TEAM_ALIAS = json.loads(_ALIAS_FILE.read_text(encoding="utf-8"))["alias"] if _ALIAS_FILE.exists() else {}


def team_key(name):
    n = name.lower()
    n = re.sub(r"\be\.\s*v\.?", "", n)
    n = re.sub(r"\bv\.\s*", "von ", n)
    n = n.replace("-", " ")
    k = slugify(n)
    return TEAM_ALIAS.get(k, k)


def de(x, nd=1):
    if x is None:
        return "–"
    s = f"{x:,.{nd}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def de_date(iso):
    if not iso:
        return ""
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def avg(vals):
    vals = [v for v in vals if v is not None and v >= MIN_VALID]
    return sum(vals) / len(vals) if vals else None


def longest_streak(results):
    """results: Liste von (bool, record) chronologisch -> (länge, start_rec, end_rec, aktuell)."""
    best, cur, start, bstart, bend = 0, 0, None, None, None
    for win, rec in results:
        if win:
            cur += 1
            if cur == 1:
                start = rec
            if cur > best:
                best, bstart, bend = cur, start, rec
        else:
            cur = 0
    return best, bstart, bend, cur


# ---------------------------------------------------------------- Laden
def load():
    seasons = []
    for f in sorted(DATA.glob("*.json")):
        seasons.append(json.loads(f.read_text(encoding="utf-8")))
    # Zusammengeführte Vereine überall mit dem aktuellsten Namen anzeigen
    latest = {}
    for sd in seasons:
        for lg in sd["leagues"].values():
            for d in lg["matchdays"]:
                for m in d["matches"]:
                    for side in ("home", "away"):
                        latest[team_key(m[side])] = m[side]
                        TEAM_ALL_NAMES.setdefault(team_key(m[side]), set()).add(m[side])
            for r in lg.get("table") or []:
                latest.setdefault(team_key(r["team"]), r["team"])
    for sd in seasons:
        for lg in sd["leagues"].values():
            for d in lg["matchdays"]:
                for m in d["matches"]:
                    for side in ("home", "away"):
                        m[side] = latest[team_key(m[side])]
            for r in lg.get("table") or []:
                r["team"] = latest.get(team_key(r["team"]), r["team"])
    return seasons


def order_table(rows, games, fallback):
    """Tabellenreihenfolge: 1. Teampunkte, 2. Einzelpunkte, 3. direkter Vergleich.

    rows: {key: Zeile mit pts/ind}, games: [(heim, gast, heimpunkte, gastpunkte)] der ausgetragenen Begegnungen.
    Der direkte Vergleich zählt nur die Begegnungen der punktgleichen Teams untereinander (Team-, dann Einzelpunkte).
    fallback(key) entscheidet erst, wenn auch der gleich ist. Gleiche Logik in templates/app.js (Saisonprognose).
    """
    def split(keys, score):
        groups = defaultdict(list)
        for k in keys:
            groups[score(k)].append(k)
        return [groups[s] for s in sorted(groups, reverse=True)]

    def direct(keys):
        if len(keys) == 1:
            return keys
        d = {k: [0, 0] for k in keys}
        for h, a, hp, ap in games:
            if h in d and a in d:
                d[h][0] += (hp > ap) - (hp < ap); d[h][1] += hp - ap
                d[a][0] += (ap > hp) - (ap < hp); d[a][1] += ap - hp
        parts = split(keys, lambda k: tuple(d[k]))
        if len(parts) == 1:
            return sorted(keys, key=fallback)
        return [k for p in parts for k in direct(p)]  # Rest-Gleichstände erneut nur untereinander vergleichen

    def total(k):
        p, i = rows[k]["pts"], rows[k]["ind"]
        return p[0], -p[1], i[0] - i[1]

    return [k for g in split(rows, total) for k in direct(g)]


def played_games(matchdays):
    return [(team_key(m["home"]), team_key(m["away"]), m["home_points"] or 0, m["away_points"] or 0)
            for d in matchdays for m in d["matches"] if m["played"]]


def compute_table(lg):
    t = {}
    for d in lg["matchdays"]:
        for m in d["matches"]:
            for side in ("home", "away"):  # nach Vereinsschlüssel, damit Schreibvarianten eine Zeile bilden
                t.setdefault(team_key(m[side]), {"team": m[side], "ind": [0, 0], "pts": [0, 0], "rings": 0, "n": 0})["team"] = m[side]
            if not m["played"]:
                continue
            h, a = t[team_key(m["home"])], t[team_key(m["away"])]
            hp, ap = m["home_points"] or 0, m["away_points"] or 0
            h["ind"][0] += hp; h["ind"][1] += ap
            a["ind"][0] += ap; a["ind"][1] += hp
            hw = 2 if hp > ap else 0
            aw = 2 if ap > hp else 0
            h["pts"][0] += hw; h["pts"][1] += aw
            a["pts"][0] += aw; a["pts"][1] += hw
            h["n"] += 1; a["n"] += 1
            h["rings"] += m["home_total"] or 0
            a["rings"] += m["away_total"] or 0
    rows = [t[k] for k in order_table(t, played_games(lg["matchdays"]), lambda k: -t[k]["rings"])]
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def build_model(seasons):
    duels = []       # eine Zeile pro Schütze und Duell
    matches = []     # eine Zeile pro Begegnung
    team_names = {}  # key -> letzter Name
    roster = {}      # person_key -> Kaderinfo (live)
    league_tables = {}
    foreign = {}     # (saison, person_key) -> A/EU/AS laut Setzliste
    seq = 0
    for si, sd in enumerate(seasons):
        s = sd["season"]
        for slug, lg in sd["leagues"].items():
            for fname, code in (lg.get("foreign") or {}).items():
                if "," not in fname and " " in fname.strip():  # "Vorname Nachname"
                    parts = fname.split()
                    fname = f"{parts[-1]}, {' '.join(parts[:-1])}"
                foreign[(s, person_key(fname))] = code
            table = compute_table(lg)
            if lg.get("table"):  # Punkte der DSB-Live-Tabelle bevorzugen, Reihenfolge nach order_table
                live = {team_key(r["team"]): r for r in lg["table"]}
                for r in table:
                    lr = live.get(team_key(r["team"]))
                    if lr and lr["team_points"][0] is not None:
                        r["pts"] = lr["team_points"]
                        r["ind"] = lr["ind_points"]
                by_key = {team_key(r["team"]): r for r in table}
                dsb_rank = {k: live[k]["rank"] if k in live else len(table) + r["rank"] for k, r in by_key.items()}
                table = [by_key[k] for k in order_table(by_key, played_games(lg["matchdays"]), dsb_rank.get)]
                for i, r in enumerate(table, 1):
                    r["rank"] = i
            for r in table:
                r["key"] = team_key(r["team"])
            league_tables[(s, slug)] = {**{k: lg[k] for k in ("name", "tier", "group", "slug")},
                                        "season": s, "table": table, "matchdays": lg["matchdays"]}
            for club_team, club in (lg.get("clubs") or {}).items():
                for p in club.get("roster", []):
                    parts = p["display"].split()
                    roster.setdefault(slugify(p["display"]), {**p, "club_team": club_team, "website": club.get("website")})
            for d in lg["matchdays"]:
                for m in d["matches"]:
                    seq += 1
                    hk, ak = team_key(m["home"]), team_key(m["away"])
                    team_names[hk] = m["home"]
                    team_names[ak] = m["away"]
                    hs = host_side(m)
                    m["anchor"] = f"wk{d['day']}-{hk}-{ak}"
                    mrec = {"seq": seq, "season": s, "si": si, "league": slug, "league_name": lg["name"],
                            "tier": lg["tier"], "group": lg["group"], "day": d["day"], "date": d["date"],
                            **{k: m[k] for k in ("home", "away", "home_total", "away_total",
                                                  "home_points", "away_points", "played", "duels")},
                            "hk": hk, "ak": ak, "time": m.get("time"), "venue": m.get("venue"), "hs": hs,
                            "anchor": m["anchor"]}
                    matches.append(mrec)
                    for du in m["duels"]:
                        for side, other, tk, ok, tn, on in (("home", "away", hk, ak, m["home"], m["away"]),
                                                            ("away", "home", ak, hk, m["away"], m["home"])):
                            me, op = du[side], du[other]
                            if is_placeholder(me["name"]):
                                continue
                            if is_placeholder(op["name"]):
                                op = {**op, "name": None}
                            duels.append({
                                "seq": seq, "season": s, "si": si, "league": slug, "league_name": lg["name"],
                                "tier": lg["tier"], "group": lg["group"], "day": d["day"], "date": d["date"],
                                "pos": du["pos"], "name": me["name"], "pk": person_key(me["name"]),
                                "team": tn, "tk": tk, "opp_team": on, "otk": ok,
                                "opp": op["name"], "opk": person_key(op["name"]) if op["name"] else None,
                                "total": me["total"], "opp_total": op["total"],
                                "win": me["point"] == 1, "point": me["point"],
                                "shootoff": me["shootoff"], "opp_shootoff": op["shootoff"],
                                "series": me["series"], "home": side == "home",
                                "ha": None if hs is None else ("H" if hs == side else "A"),
                                "vh": hs == other,
                                "anchor": m["anchor"],
                            })
    return duels, matches, team_names, roster, league_tables, foreign


# ---------------------------------------------------------------- Statistiken
def shooter_stats(dl):
    dl = sorted(dl, key=lambda r: r["seq"])
    vals = [r["total"] for r in dl]
    wins = sum(r["win"] for r in dl)
    streak, s0, s1, cur = longest_streak([(r["win"], r) for r in dl])
    so = [r for r in dl if r["shootoff"] is not None or r["opp_shootoff"] is not None]
    close = [r for r in dl if r["total"] and r["opp_total"] and r["total"] >= MIN_VALID and r["opp_total"] >= MIN_VALID
             and abs(r["total"] - r["opp_total"]) <= 2]
    best = max(dl, key=lambda r: r["total"] or 0)
    valid = [v for v in vals if v and v >= MIN_VALID]
    return {
        "n": len(dl), "wins": wins, "losses": len(dl) - wins,
        "winpct": 100 * wins / len(dl) if dl else 0,
        "avg": avg(vals), "best": best["total"], "best_rec": best,
        "worst": min(valid) if valid else None,
        "n390": sum(1 for v in vals if v and v >= 390), "n380": sum(1 for v in vals if v and v >= 380), "n385": sum(1 for v in vals if v and v >= 385),
        "streak": streak, "streak_from": s0, "streak_to": s1, "cur_streak": cur,
        "streak_running": streak > 0 and cur == streak,
        "so_n": len(so), "so_w": sum(r["win"] for r in so),
        "close_n": len(close), "close_w": sum(r["win"] for r in close),
        "first": dl[0]["season"], "last": dl[-1]["season"],
        "seasons": sorted({r["season"] for r in dl}),
    }


def make_person(pk, dl, seasons_list):
    dl.sort(key=lambda r: r["seq"])
    # Anzeigename: zuletzt genutzte Schreibweise (bei mehreren in derselben Saison die häufigste)
    names = defaultdict(lambda: [0, ""])
    for r in dl:
        names[r["name"]][0] += 1
        names[r["name"]][1] = max(names[r["name"]][1], r["season"])
    st = shooter_stats(dl)
    st["pk"] = pk
    fixed = [n for n in names if n in PERSON_DISPLAY]
    st["name"] = fixed[0] if fixed else max(names, key=lambda n: (names[n][1], names[n][0]))
    st["alt_names"] = sorted(n for n in names if n != st["name"])
    st["teams"] = list(dict.fromkeys(r["team"] for r in reversed(dl)))
    st["team_keys"] = list(dict.fromkeys(r["tk"] for r in reversed(dl)))
    st["last_team"] = dl[-1]["team"]
    st["last_tk"] = dl[-1]["tk"]
    st["tier1_n"] = sum(1 for r in dl if r["tier"] == 1)
    st["tier1_avg"] = avg([r["total"] for r in dl if r["tier"] == 1])
    per = defaultdict(list)
    for r in dl:
        per[(r["season"], r["league"])].append(r)
    st["per_season"] = []
    for (s, lgs), rl in sorted(per.items()):
        ss = shooter_stats(rl)
        ss.update(season=s, league=lgs, league_name=rl[0]["league_name"], team=rl[-1]["team"], tk=rl[-1]["tk"],
                  foreign=FOREIGN.get((s, pk)))
        st["per_season"].append(ss)
    # Schwelle passend zum Niveau: nächste 5er-Marke über dem eigenen Schnitt
    a = st["avg"] or 0
    st["thr"] = int(a // 5) * 5 + 5
    st["n_thr"] = sum(1 for r in dl if (r["total"] or 0) >= st["thr"])
    st["n_thr2"] = sum(1 for r in dl if (r["total"] or 0) >= st["thr"] + 5)
    st["leagues_all"] = sorted({r["league"] for r in dl})
    st["leagues_cur"] = sorted({r["league"] for r in dl if r["si"] == len(seasons_list) - 1})
    st["foreign"] = FOREIGN.get((dl[-1]["season"], pk))
    st["duels"] = dl
    st["pos"] = pos_split(dl)
    st["ha"] = ha_split(dl, lambda r: r["league_name"])
    st["badges"] = person_badges(dl)

    return st


def build_stats(duels, matches, team_names, league_tables, seasons_list):
    by_person = defaultdict(list)
    for r in duels:
        by_person[r["pk"]].append(r)
    persons = {}
    for pk, dl in by_person.items():
        st = make_person(pk, dl, seasons_list)
        persons[pk] = st
    return persons


def season_summary(season, duels, matches, persons, season_ids_last=None):
    sd = [r for r in duels if r["season"] == season]
    sm = [m for m in matches if m["season"] == season and m["played"]]
    out = {"season": season, "groups": []}
    # Nord/Süd-Vergleich 1. BL
    for grp in ("Nord", "Süd"):
        g = [r for r in sd if r["tier"] == 1 and r["group"] == grp]
        gm = [m for m in sm if m["tier"] == 1 and m["group"] == grp]
        if not g:
            continue
        totals = [m["home_total"] for m in gm if m["home_total"]] + [m["away_total"] for m in gm if m["away_total"]]
        totals = [t for t in totals if t >= 5 * MIN_VALID]
        best = max(g, key=lambda r: r["total"] or 0)
        bestteam = max(gm, key=lambda m: max(m["home_total"] or 0, m["away_total"] or 0)) if gm else None
        so = [r for r in g if r["home"] and (r["shootoff"] is not None or r["opp_shootoff"] is not None)]
        homewins = sum(1 for m in gm if (m["home_points"] or 0) > (m["away_points"] or 0))
        out["groups"].append({
            "group": grp, "duels": len(g) // 2, "matches": len(gm), "avg": avg([r["total"] for r in g]),
            "team_avg": sum(totals) / len(totals) if totals else None,
            "n390": sum(1 for r in g if (r["total"] or 0) >= 390),
            "n385": sum(1 for r in g if (r["total"] or 0) >= 385),
            "best": best, "best_team": bestteam,
            "best_team_total": max(bestteam["home_total"] or 0, bestteam["away_total"] or 0) if bestteam else None,
            "best_team_name": (bestteam["home"] if (bestteam["home_total"] or 0) >= (bestteam["away_total"] or 0) else bestteam["away"]) if bestteam else None,
            "shootoffs": len(so),
            "home_pct": 100 * homewins / len(gm) if gm else None,
            "clean": sum(1 for m in gm if {m["home_points"], m["away_points"]} == {5, 0}),
        })
    # Bestleistungen
    valid = [r for r in sd if r["total"]]
    out["top_results"] = sorted(valid, key=lambda r: (-r["total"], r["seq"]))[:15]
    teamres = []
    for m in sm:
        for side, tk in (("home", "hk"), ("away", "ak")):
            if m[f"{side}_total"]:
                teamres.append({"team": m[side], "tk": m[tk], "total": m[f"{side}_total"], "m": m,
                                "opp": m["away" if side == "home" else "home"]})
    out["top_teams"] = sorted(teamres, key=lambda r: -r["total"])[:10]
    per = defaultdict(list)
    for r in sd:
        per[r["pk"]].append(r)
    rows = []
    for pk, rl in per.items():
        st = shooter_stats(rl)
        if st["n"] >= MIN_DUELS_AVG and st["avg"]:
            rows.append({**st, "pk": pk, "name": persons[pk]["name"], "team": rl[-1]["team"], "tk": rl[-1]["tk"],
                         "league_name": rl[-1]["league_name"], "tier": rl[-1]["tier"]})
    out["top_avg"] = sorted([r for r in rows if r["tier"] == 1], key=lambda r: -r["avg"])[:20]
    out["top_avg_2"] = sorted([r for r in rows if r["tier"] == 2], key=lambda r: -r["avg"])[:10]
    out["unbeaten"] = sorted([r for r in rows if r["losses"] == 0 and r["n"] >= MIN_DUELS_SEASON], key=lambda r: -r["n"])
    for r in rows:
        r["streak_running"] = r["streak_running"] and season == season_ids_last
    out["top_streak"] = sorted(rows, key=lambda r: (-r["streak"], -r["avg"]))[:10]
    return out


def team_streaks(matches):
    by_team = defaultdict(list)
    for m in sorted(matches, key=lambda m: m["seq"]):
        if not m["played"]:
            continue
        hw = (m["home_points"] or 0) > (m["away_points"] or 0)
        by_team[m["hk"]].append((hw, m))
        by_team[m["ak"]].append((not hw, m))
    out = []
    for tk, res in by_team.items():
        n, s0, s1, cur = longest_streak(res)
        out.append({"tk": tk, "streak": n, "from": s0, "to": s1, "cur": cur, "running": n > 0 and cur == n})
    return sorted(out, key=lambda r: -r["streak"])


def mini(dl):
    """Kurzbilanz einer Teilmenge von Duellen."""
    w = sum(r["win"] for r in dl)
    return {"n": len(dl), "w": w, "l": len(dl) - w, "pct": 100 * w / len(dl) if dl else None,
            "avg": avg([r["total"] for r in dl])}


def ha_split(dl, label):
    """Heim/Auswärts-Bilanz und Saisons ohne Ausrichter-Angabe."""
    missing = sorted({(r["season"], label(r)) for r in dl if r["ha"] is None})
    return {"H": mini([r for r in dl if r["ha"] == "H"]), "A": mini([r for r in dl if r["ha"] == "A"]),
            "AH": mini([r for r in dl if r["ha"] == "A" and r["vh"]]),
            "AO": mini([r for r in dl if r["ha"] == "A" and not r["vh"]]),
            "missing": missing}


def pos_split(dl):
    return [{"pos": i, **mini([r for r in dl if r["pos"] == i])} for i in range(1, 6)]


def _when(r):
    return f"{r['season'][:4]}/{r['season'][5:]}, {r['day']}. WK"


def person_badges(dl):
    """Meilensteine einer Schütz*in. Einzelereignisse verlinken auf den Wettkampf, Zeiträume haben einen Tooltip."""
    out, n, w, first = [], 0, 0, {}
    stk = cur = 0
    start = None
    for r in dl:
        n += 1
        w += r["win"]
        if n in (50, 100, 150, 200, 250, 300):
            out.append({"label": f"{n} Antritte", "tip": _when(r), "kind": "n"})
        if r["win"] and w in (50, 100, 150, 200):
            out.append({"label": f"{w} Siege", "tip": _when(r), "kind": "w"})
        for thr in (390, 395):
            if (r["total"] or 0) >= thr and thr not in first:
                first[thr] = 1
                out.append({"label": f"Club {thr}+", "tip": f"Erstes {thr}+: {_when(r)}, {r['total']} Ringe",
                            "href": f"club-{thr}.html#{r['pk']}", "kind": "r"})
        if r["win"]:
            cur += 1
            if cur == 1:
                start = r
        else:
            cur = 0
        if cur > stk:
            stk = cur
            if cur in (10, 15, 20):
                out.append({"label": f"{cur} Siege in Folge", "tip": f"{_when(start)} bis {_when(r)}", "kind": "s"})
    by = defaultdict(list)
    for r in dl:
        by[r["season"]].append(r)
    clean = [f"{s_[:4]}/{s_[5:]}" for s_, rl in sorted(by.items())
             if len(rl) >= MIN_DUELS_SEASON and all(r["win"] for r in rl)]
    if clean:
        out.append({"label": ("Saison" if len(clean) == 1 else f"{len(clean)} Saisons") + " ohne Niederlage",
                    "tip": ", ".join(clean), "kind": "u"})
    # je Art nur den höchsten Meilenstein zeigen
    keep = {}
    for b in out:
        if b["kind"] in ("n", "w", "s"):
            keep[b["kind"]] = b
    res = [b for b in out if b["kind"] not in ("n", "w", "s")] + list(keep.values())
    order = {"n": 0, "w": 1, "s": 2, "r": 3, "u": 4}
    return sorted(res, key=lambda b: order[b["kind"]])


def team_badges(tk, matches, history, current):
    out = []
    played = sorted([m for m in matches if m["played"]], key=lambda m: m["seq"])
    n = w = 0
    best = {}
    for m in played:
        n += 1
        sd = team_side_raw(m, tk)
        won = (sd[1] or 0) > (sd[2] or 0)
        w += won
        if n in (50, 100, 150, 200, 250):
            best["n"] = {"label": f"{n} Wettkämpfe", "tip": _when(m)}
        if won and w in (25, 50, 100, 150, 200):
            best["w"] = {"label": f"{w} Siege", "tip": _when(m)}
        for thr in (1900, 1925, 1950):
            if (sd[0] or 0) >= thr and f"r{thr}" not in best:
                best[f"r{thr}"] = {"label": f"Club {thr}+", "tip": f"Erstes {thr}+: {_when(m)}, {sd[0]} Ringe",
                                   "href": f"club-{thr}.html#{tk}"}
    out += [best[k] for k in ("n", "w") if k in best]
    rr = [k for k in ("r1950", "r1925", "r1900") if k in best]
    if rr:
        out.append(best[rr[0]])
    titles = [h for h in history if h["tier"] == 1 and h["rank"] == 1 and h["season"] != current]
    if titles:
        out.append({"label": f"{len(titles)}× Erster nach der Vorrunde",
                    "tip": ", ".join(f"{h['season'][:4]}/{h['season'][5:]}" for h in sorted(titles, key=lambda h: h["season"]))})
    t1 = sum(1 for h in history if h["tier"] == 1)
    for k in (15, 10, 5):
        if t1 >= k:
            out.append({"label": f"{k}+ Saisons 1. BL", "tip": f"{t1} Saisons in der 1. Bundesliga"})
            break
    return out


def team_side_raw(m, tk):
    home = m["hk"] == tk
    return ((m["home_total"] if home else m["away_total"]), (m["home_points"] if home else m["away_points"]),
            (m["away_points"] if home else m["home_points"]))


def team_season_avg(tk, ms):
    """Ø Teamergebnis aus Begegnungen ms. Teamergebnisse mit einem Einzelergebnis unter MIN_VALID zählen nicht."""
    used, skipped = [], []
    for m in sorted(ms, key=lambda m: m["seq"]):
        if not m["played"] or tk not in (m["hk"], m["ak"]):
            continue
        side = "home" if m["hk"] == tk else "away"
        tot = m[f"{side}_total"]
        opp = m["away" if side == "home" else "home"]
        if not tot:
            continue
        low = [d[side] for d in m["duels"] if d[side]["total"] is not None and d[side]["total"] < MIN_VALID
               and not is_placeholder(d[side]["name"])]
        if low:
            skipped.append({"m": m, "total": tot, "opp": opp, "low": low})
        elif tot >= 5 * MIN_VALID:
            used.append(tot)
        else:
            skipped.append({"m": m, "total": tot, "opp": opp, "low": []})
    return {"avg": sum(used) / len(used) if used else None, "n": len(used), "skipped": skipped}


def transfers(persons, season_ids):
    """Vereinswechsel zwischen zwei direkt aufeinanderfolgenden Saisons (2020/21 fiel aus, zählt nicht als Pause)."""
    idx = {s_: i for i, s_ in enumerate(season_ids)}
    out = []
    for pk, p in persons.items():
        by = defaultdict(list)
        for r in p["duels"]:
            by[r["season"]].append(r)
        prev = None
        for s_ in sorted(by):
            rl = by[s_]
            cnt = defaultdict(int)
            for r in rl:
                cnt[r["tk"]] += 1
            tk = max(cnt, key=lambda k: (cnt[k], k))
            if prev and base_key(prev[1]) != base_key(tk) and idx[s_] - idx[prev[0]] == 1:
                before = [r for r in by[prev[0]] if r["tk"] == prev[1]]
                after = [r for r in rl if r["tk"] == tk]
                a0, a1 = avg([r["total"] for r in before]), avg([r["total"] for r in after])
                old_all = [r for r in p["duels"] if base_key(r["tk"]) == base_key(prev[1])]
                new_all = [r for r in p["duels"] if base_key(r["tk"]) == base_key(tk)]
                g0, g1 = avg([r["total"] for r in old_all]), avg([r["total"] for r in new_all])
                out.append({"pk": pk, "season": s_, "from_season": prev[0], "from_tk": prev[1], "to_tk": tk,
                            "from_league": before[-1]["league_name"], "to_league": after[-1]["league_name"],
                            "from_tier": before[-1]["tier"], "to_tier": after[-1]["tier"],
                            "before": mini(before), "after": mini(after),
                            "diff": (a1 - a0) if (a0 and a1) else None,
                            "old_all": mini(old_all), "new_all": mini(new_all),
                            "diff_all": (g1 - g0) if (g0 and g1) else None})
            prev = (s_, tk)
    return sorted(out, key=lambda t: (t["season"], persons[t["pk"]]["name"].lower()), reverse=False)


def hot_hand(duels, season, persons, k=3):
    """Bester Schnitt über die letzten k Antritte der Saison (mind. k Antritte)."""
    per = defaultdict(list)
    for r in duels:
        if r["season"] == season:
            per[r["pk"]].append(r)
    rows = []
    for pk, rl in per.items():
        rl.sort(key=lambda r: r["seq"])
        last = [r for r in rl if r["total"] and r["total"] >= MIN_VALID][-k:]
        if len(last) < k:
            continue
        rows.append({"pk": pk, "name": persons[pk]["name"], "tk": rl[-1]["tk"], "team": rl[-1]["team"],
                     "league_name": rl[-1]["league_name"], "last": [r["total"] for r in last], "last_recs": last,
                     "avg_last": sum(r["total"] for r in last) / k,
                     "avg_season": avg([r["total"] for r in rl])})
    return sorted(rows, key=lambda r: -r["avg_last"])[:10]


# ---------------------------------------------------------------- Charts (SVG)
def line_chart(series, labels, width=720, height=260, ylabel="", fmt=lambda v: de(v, 1), every=None, blocks=None):
    """series: [(name, css_var, [werte|None], opts?)]. opts: points=False (nur Linie, kein Tooltip),
    end_label="Ø …" (Beschriftung rechts am Linienende), tips=[…] (Zusatz je Punkt im Tooltip).
    blocks: je Punkt eine Gruppenbeschriftung (z. B. Saison); dann Trennlinien und eine Beschriftung je Block."""
    import math
    vals = [v for sr in series for v in sr[2] if v is not None]
    if not vals:
        return ""
    lo, hi = min(vals), max(vals)
    pad = max(1.0, (hi - lo) * 0.15)
    lo, hi = lo - pad, hi + pad
    has_end = any((sr[3] if len(sr) > 3 else {}).get("end_label") for sr in series)
    L, R, T, B = 48, (62 if has_end else 16), 16, 34
    W, H = width - L - R, height - T - B
    n = len(labels)
    x = lambda i: L + (W * i / (n - 1) if n > 1 else W / 2)  # noqa: E731
    y = lambda v: T + H - (v - lo) / (hi - lo) * H  # noqa: E731
    parts = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{ylabel}">']
    step = 10 ** math.floor(math.log10(max(hi - lo, 1e-9)))
    if (hi - lo) / step < 4:
        step /= 2
    v = math.ceil(lo / step) * step
    while v <= hi:
        parts.append(f'<line class="grid" x1="{L}" x2="{L + W}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                     f'<text class="axis" x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{fmt(v) if step < 1 else de(v, 0)}</text>')
        v += step
    if blocks:
        # Saisonblöcke: Trennlinie beim Wechsel, Beschriftung mittig unter dem Block
        start = 0
        for i in range(1, n + 1):
            if i == n or blocks[i] != blocks[start]:
                cx = (x(start) + x(i - 1)) / 2
                parts.append(f'<text class="axis" x="{cx:.1f}" y="{height - 10}" text-anchor="middle">{blocks[start]}</text>')
                if i < n:
                    xs = (x(i - 1) + x(i)) / 2
                    parts.append(f'<line class="sep" x1="{xs:.1f}" x2="{xs:.1f}" y1="{T}" y2="{T + H + 6}"/>')
                start = i
    else:
        every = every or max(1, math.ceil(n / 10))
        for i, lab in enumerate(labels):
            if i % every == 0 or i == n - 1:
                parts.append(f'<text class="axis" x="{x(i):.1f}" y="{height - 10}" text-anchor="middle">{lab}</text>')
    for sr in series:
        name, var, vs = sr[0], sr[1], sr[2]
        opts = sr[3] if len(sr) > 3 else {}
        segs, cur = [], []
        for i, v in enumerate(vs):
            if v is None:
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append(f"{x(i):.1f},{y(v):.1f}")
        if cur:
            segs.append(cur)
        for sg in segs:
            parts.append(f'<polyline fill="none" stroke="var({var})" stroke-width="2" points="{" ".join(sg)}"/>')
        if opts.get("end_label"):
            last = max(i for i, v in enumerate(vs) if v is not None)
            parts.append(f'<text class="axis endlab" x="{x(last) + 6:.1f}" y="{y(vs[last]) + 4:.1f}" '
                         f'fill="var({var})">{opts["end_label"]}</text>')
        if opts.get("points", True):
            for i, v in enumerate(vs):
                if v is not None:
                    tip = f"{name + ' · ' if len(series) > 1 else ''}{labels[i]}: {fmt(v)}{opts['tips'][i] if opts.get('tips') else ''}"
                    parts.append(f'<circle class="pt" cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="var({var})" '
                                 f'stroke="var(--surface)" stroke-width="2" data-tip="{tip}"/>')
    parts.append("</svg>")
    return "".join(parts)


def histogram_block(groups, hid, title="Ergebnisverteilung"):
    """groups: Liste (label, [ringe]) – erste Gruppe wird angezeigt. 5er-Schritte, Achse je Gruppe."""
    groups = [(lab, [v for v in vals if v and v >= MIN_VALID]) for lab, vals in groups]
    groups = [(lab, vals) for lab, vals in groups if vals]
    if not groups:
        return ""
    width, L, R, T = 720, 40, 8, 14

    def bins_for(vals):  # x-Achse je Saison an deren Wertebereich angepasst
        lo, hi = (min(vals) // 5) * 5, (max(vals) // 5) * 5
        if hi - lo < 30:  # mindestens 7 Klassen, damit kleine Stichproben lesbar bleiben
            pad = 30 - (hi - lo)
            hi = min(hi + (pad // 10) * 5 + (5 if pad % 10 else 0), 400)
            lo = hi - 30
        return list(range(lo, hi + 5, 5))
    out = [f'<div class="hist" id="{hid}">']
    if len(groups) > 1:
        out.append(f'<select class="hsel" aria-label="Saison wählen" data-target="{hid}">' +
                   "".join(f'<option value="{i}">{lab}</option>' for i, (lab, _) in enumerate(groups)) + "</select>")
    import math
    for gi, (lab, vals) in enumerate(groups):
        bins = bins_for(vals)
        B = 26 if (width - L - R) / len(bins) >= 52 else 48
        height = 190 + B
        W, H = width - L - R, height - T - B
        bw = W / len(bins)
        counts = [sum(1 for v in vals if b <= v < b + 5) for b in bins]
        mx = max(counts)
        step = 1
        for k in range(0, 6):
            for f in (1, 2, 5):
                if mx / (f * 10 ** k) <= 5:
                    step = f * 10 ** k
                    break
            else:
                continue
            break
        top = math.ceil(mx / step) * step
        y = lambda c: T + H - c / top * H  # noqa: E731
        svg = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{title} {lab}">']
        c = 0
        while c <= top:
            svg.append(f'<line class="grid" x1="{L}" x2="{L + W}" y1="{y(c):.1f}" y2="{y(c):.1f}"/>'
                       f'<text class="axis" x="{L - 6}" y="{y(c) + 4:.1f}" text-anchor="end">{c}</text>')
            c += step
        n = len(vals)
        for i, (b, cnt) in enumerate(zip(bins, counts)):
            x0 = L + i * bw + 1
            w = max(bw - 2, 1)
            tip = f"{b}–{b + 4} Ringe: {cnt} Ergebnis{'se' if cnt != 1 else ''} ({de(100 * cnt / n, 0)} %)"
            if cnt:
                h = T + H - y(cnt)
                r = min(4, w / 2, h)
                yt = y(cnt)
                svg.append(f'<path class="bar" d="M{x0:.1f},{T + H} V{yt + r:.1f} Q{x0:.1f},{yt:.1f} {x0 + r:.1f},{yt:.1f} '
                           f'H{x0 + w - r:.1f} Q{x0 + w:.1f},{yt:.1f} {x0 + w:.1f},{yt + r:.1f} V{T + H} Z"/>')
            svg.append(f'<rect class="hit" x="{L + i * bw:.1f}" y="{T}" width="{bw:.1f}" height="{H}" data-tip="{tip}"/>')
            cx = L + i * bw + bw / 2
            if bw >= 52:
                svg.append(f'<text class="axis" x="{cx:.1f}" y="{T + H + 16}" text-anchor="middle">{b}–{b + 4}</text>')
            else:  # schmale Balken: Beschriftung schräg
                svg.append(f'<text class="axis" x="{cx:.1f}" y="{T + H + 12}" text-anchor="end" '
                           f'transform="rotate(-40 {cx:.1f} {T + H + 12})">{b}–{b + 4}</text>')
        svg.append('</svg>')
        mean = sum(vals) / n
        srt = sorted(vals)
        med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
        rows = "".join(f"<tr><td>{b}–{b + 4}</td><td class='num'>{cnt}</td><td class='num'>{de(100 * cnt / n, 1)} %</td></tr>"
                       for b, cnt in zip(bins, counts) if cnt)
        out.append(f'<div class="hgroup" data-i="{gi}"{" hidden" if gi else ""}>'
                   f'<p class="small muted">{n} Ergebnisse · Schnitt {de(mean, 2)} · Median {de(med, 1)} · '
                   f'häufigster Bereich {bins[counts.index(mx)]}–{bins[counts.index(mx)] + 4}</p>'
                   + "".join(svg) +
                   f'<details><summary class="small">Als Tabelle</summary><table class="data"><thead><tr><th>Ringe</th>'
                   f'<th class="num">Anzahl</th><th class="num">Anteil</th></tr></thead><tbody>{rows}</tbody></table></details></div>')
    out.append("</div>")
    return "".join(out)


def season_groups(recs, season_ids):
    """Alle Saisons + jede Saison einzeln (neueste zuerst)."""
    by = defaultdict(list)
    for r in recs:
        by[r["season"]].append(r["total"])
    groups = []
    if len(by) > 1:
        groups.append(("Alle Saisons", [r["total"] for r in recs]))
    for s in reversed(season_ids):
        if s in by:
            groups.append((f"Saison {s[:4]}/{s[5:]}", by[s]))
    return groups


def team_side(m, tk):
    """Werte einer Begegnung aus Sicht von Team tk."""
    home = m["hk"] == tk
    return {"total": m["home_total"] if home else m["away_total"],
            "points": m["home_points"] if home else m["away_points"],
            "opp_points": m["away_points"] if home else m["home_points"],
            "opp_total": m["away_total"] if home else m["home_total"]}


def preview(m, matches, duels, teams_by_key, current, table_by_key):
    """Vorschau für eine anstehende Begegnung: direkter Vergleich, Form, Schützen."""
    a, b = m["hk"], m["ak"]
    h2h = sorted([x for x in matches if x["played"] and {x["hk"], x["ak"]} == {a, b}],
                 key=lambda x: -x["seq"])
    def agg(tk):
        sides = [team_side(x, tk) for x in h2h]
        tot = [sd["total"] for sd in sides if sd["total"] and sd["total"] >= 5 * MIN_VALID]
        return {"wins": sum(1 for sd in sides if (sd["points"] or 0) > (sd["opp_points"] or 0)),
                "ind": sum(sd["points"] or 0 for sd in sides),
                "avg": sum(tot) / len(tot) if tot else None, "best": max(tot) if tot else None}
    def form(tk):
        ms = sorted([x for x in matches if x["played"] and x["season"] == current and tk in (x["hk"], x["ak"])],
                    key=lambda x: -x["seq"])[:5]
        out = []
        for x in ms:
            sd = team_side(x, tk)
            out.append({"win": (sd["points"] or 0) > (sd["opp_points"] or 0),
                        "tip": f"{x['day']}. WK: {x['home']} {x['home_points']}:{x['away_points']} {x['away']}"})
        return list(reversed(out))
    def season_avg(tk):
        return avg([r["total"] for r in duels if r["tk"] == tk and r["season"] == current])
    def shooters(tk, otk):
        t = teams_by_key.get(tk)
        if not t:
            return []
        rows = []
        for sh in t["shooters_current"]:
            vs = [r for r in sh["_recs"] if r["otk"] == otk]
            vs.sort(key=lambda r: -r["seq"])
            rows.append({"pk": sh["pk"], "name": sh["name"], "tk": tk, "cur": sh["cur"], "vs": vs, "_all": sh["_recs"],
                         "vs_w": sum(r["win"] for r in vs), "vs_avg": avg([r["total"] for r in vs])})
        return rows
    shA, shB = shooters(a, b), shooters(b, a)
    # Direkte Duelle zwischen Schützen beider aktueller Kader (egal für welchen Verein damals)
    pairs = []
    pkB = {x["pk"] for x in shB}
    for x in shA:
        recs = [r for r in x["_all"] if r["opk"] in pkB]
        by = defaultdict(list)
        for r in recs:
            by[r["opk"]].append(r)
        for opk, rl in by.items():
            rl.sort(key=lambda r: -r["seq"])
            pairs.append({"a": x["pk"], "b": opk, "n": len(rl), "w": sum(r["win"] for r in rl), "recs": rl})
    pairs.sort(key=lambda p: (-p["n"], p["a"]))
    return {"m": m, "h2h": h2h, "A": agg(a), "B": agg(b), "pairs": pairs,
            "formA": form(a), "formB": form(b), "avgA": season_avg(a), "avgB": season_avg(b),
            "tabA": table_by_key.get(a), "tabB": table_by_key.get(b),
            "shA": shA, "shB": shB}


# ---------------------------------------------------------------- Rendern
# ---------------------------------------------------------------- Saisonverlauf
def rank_progress(lt):
    """Tabellenplatz jedes Vereins nach jedem ausgetragenen Wettkampftag. -> (tage, {tk: [platz|None]}, {tk: [punkte]})"""
    days = [d for d in lt["matchdays"] if any(m["played"] for m in d["matches"])]
    keys = [r["key"] for r in lt["table"]]
    ranks = {k: [] for k in keys}
    pts = {k: [] for k in keys}
    for i in range(len(days)):
        tab = compute_table({"matchdays": lt["matchdays"][:lt["matchdays"].index(days[i]) + 1]})
        if i == len(days) - 1:  # letzter Stand = angezeigte Tabelle (Live-Tabelle hat Vorrang)
            tab = lt["table"]
        by = {team_key(r["team"]): r for r in tab}
        for k in keys:
            r = by.get(k)
            ranks[k].append(r["rank"] if r and r["n"] else None)
            pts[k].append(f'{r["pts"][0]}:{r["pts"][1]}' if r else "")
    return [d["day"] for d in days], ranks, pts


def table_after(lt, day):
    """Tabelle nach dem Wettkampftag `day` (letzter Stand = angezeigte Tabelle)."""
    days = [d for d in lt["matchdays"] if any(m["played"] for m in d["matches"])]
    if days and days[-1]["day"] == day:
        return lt["table"]
    idx = next(i for i, d in enumerate(lt["matchdays"]) if d["day"] == day)
    tab = compute_table({"matchdays": lt["matchdays"][:idx + 1]})
    for r in tab:
        r["key"] = team_key(r["team"])
    return tab


def rank_chart(lt, hl=None, width=720):
    """Saisonverlauf als Platzierungsdiagramm. hl: Vereinsschlüssel, der hervorgehoben wird."""
    days, ranks, pts = rank_progress(lt)
    if len(days) < 2:
        return ""
    n = len(ranks)
    names = {r["key"]: r["team"] for r in lt["table"]}
    short = lambda s: s if len(s) <= 26 else s[:25] + "…"  # noqa: E731
    L, R, T, B = 34, 200, 14, 30
    rowh = 26
    H = rowh * (n - 1)
    height = T + H + B
    W = width - L - R
    x = lambda i: L + W * i / (len(days) - 1)  # noqa: E731
    y = lambda rk: T + rowh * (rk - 1)  # noqa: E731
    out = [f'<svg class="chart bump{" hl" if hl else ""}" viewBox="0 0 {width} {height}" role="img" '
           f'aria-label="Tabellenplatz nach jedem Wettkampftag" style="max-height:{height}px">']
    for rk in range(1, n + 1):
        out.append(f'<line class="grid" x1="{L}" x2="{L + W}" y1="{y(rk)}" y2="{y(rk)}"/>'
                   f'<text class="axis" x="{L - 8}" y="{y(rk) + 4}" text-anchor="end">{rk}.</text>')
    for i, d in enumerate(days):
        out.append(f'<text class="axis" x="{x(i):.1f}" y="{height - 8}" text-anchor="middle">{d}. WK</text>')
    order = sorted(ranks, key=lambda k: (k == hl, -(ranks[k][-1] or 99)))  # Hervorgehobenes zuletzt (oben)
    for k in order:
        rs = ranks[k]
        pts_xy = [(x(i), y(r)) for i, r in enumerate(rs) if r]
        cls = "bl on" if k == hl else "bl"
        pl = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts_xy)
        out.append(f'<g class="{cls}"><polyline class="hl" points="{pl}"/><polyline points="{pl}"/>')
        for i, r in enumerate(rs):
            if r:
                out.append(f'<circle cx="{x(i):.1f}" cy="{y(r):.1f}" r="4" '
                           f'data-tip="{names[k]} · {days[i]}. WK: Platz {r} ({pts[k][i]} Punkte)"/>')
        last = rs[-1] or next(r for r in reversed(rs) if r)
        out.append(f'<text class="endlab" x="{x(len(days) - 1) + 10:.1f}" y="{y(last) + 4}">{escape(short(names[k]))}</text></g>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------- Rückblick Wettkampfwochenende
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def weekend_reviews(duels, matches, league_tables, persons):
    """Je Saison die Wettkampfwochenenden (Fr bis Mo = ein Wochenende), aufgeteilt nach Kalendertag."""
    import datetime as dt
    # Vorwerte je Person: ewiger Schnitt, Antritte und Bestleistung vor dem jeweiligen Duell
    acc = {}
    for r in sorted(duels, key=lambda r: r["seq"]):
        a = acc.setdefault(r["pk"], [0, 0, 0])
        r["prior_n"], r["prior_avg"], r["prior_max"] = a[1], (a[0] / a[1] if a[1] else None), a[2]
        if r["total"] and r["total"] >= MIN_VALID:
            a[0] += r["total"]; a[1] += 1
        a[2] = max(a[2], r["total"] or 0)
        b = acc.setdefault((r["pk"], r["tier"]), [0, 0])  # ewiger Schnitt nur in der Liga (1. oder 2. BL) des Duells
        r["prior_tn"], r["prior_tavg"] = b[1], (b[0] / b[1] if b[1] else None)
        if r["total"] and r["total"] >= MIN_VALID:
            b[0] += r["total"]; b[1] += 1
    prior_of = {(r["seq"], r["pk"]): r for r in duels}
    # Tabellenplatz vor jedem Wettkampftag
    rank_before = {}
    for (s, slug), lt in league_tables.items():
        days, ranks, _ = rank_progress(lt)
        for i, d in enumerate(days):
            for k, rs in ranks.items():
                rank_before[(s, slug, d, k)] = rs[i - 1] if i else None
    by_match = defaultdict(list)
    for r in duels:
        by_match[r["seq"]].append(r)
    groups = defaultdict(lambda: defaultdict(list))  # saison -> wochenende -> begegnungen
    undated = defaultdict(set)
    for m in matches:
        if not m["played"]:
            continue
        if not m["date"]:
            undated[m["season"]].add(m["league_name"])
            continue
        d = dt.date.fromisoformat(m["date"])
        wk = (d - dt.timedelta(days=4)).isocalendar()[:2]
        groups[m["season"]][wk].append(m)
    out = []
    for s in sorted(groups):
        for wk in sorted(groups[s]):
            ms = sorted(groups[s][wk], key=lambda m: m["seq"])
            dates = sorted({m["date"] for m in ms})
            we = {"season": s, "dates": dates, "days": [], "undated": sorted(undated.get(s, []))}
            def build_view(ms):
                v = {"days": []}
                # 1. BL: zwei Tage (je WK-Nummer ein Tag), 2. BL: immer ein Tag
                blocks = []
                t1 = [m for m in ms if m["tier"] == 1]
                t1_days = sorted({m["day"] for m in t1})
                for i, dn in enumerate(t1_days):
                    dm = [m for m in t1 if m["day"] == dn]
                    ds = sorted({m["date"] for m in dm})
                    same = len({m["date"] for m in t1}) < len(t1_days)  # Archiv: beide Tage mit gleichem Datum
                    title = (f"{i + 1}. Tag" if same and len(t1_days) > 1 else
                             f"{WEEKDAYS[dt.date.fromisoformat(ds[0]).weekday()]}, {de_date(ds[0])}")
                    blocks.append(("1. Bundesliga", title, dm))
                t2 = [m for m in ms if m["tier"] == 2]
                if t2:
                    ds = sorted({m["date"] for m in t2})
                    title = " / ".join(f"{WEEKDAYS[dt.date.fromisoformat(x).weekday()]}, {de_date(x)}" for x in ds)
                    blocks.append(("2. Bundesliga", title, t2))
                for tier_name, title, dm in blocks:
                    date = dm[0]["date"]
                    wd = title
                    dd = [r for m in dm for r in by_match[m["seq"]]]
                    leagues = []
                    for m in dm:
                        lab = (m["league_name"], m["league"], m["day"])
                        if lab not in leagues:
                            leagues.append(lab)
                    leagues.sort(key=lambda l: (l[1][0], "nord" not in l[1], l[1], l[2]))
                    team_res = []
                    for m in dm:
                        for side, tk, tot, opp in (("home", m["hk"], m["home_total"], m["away"]),
                                                   ("away", m["ak"], m["away_total"], m["home"])):
                            if tot:
                                team_res.append({"tk": tk, "team": m[side], "total": tot, "opp": opp, "m": m})
                    upsets = []
                    for r in dd:
                        if not r["win"] or not r["opk"]:
                            continue
                        o = prior_of.get((r["seq"], r["opk"]))
                        if o and r["prior_tn"] >= 5 and o["prior_tn"] >= 5 and o["prior_tavg"] - r["prior_tavg"] >= 2:
                            upsets.append({"r": r, "o": o, "gap": o["prior_tavg"] - r["prior_tavg"]})
                    upsets.sort(key=lambda u: -u["gap"])
                    tups = []
                    for m in dm:
                        if m["home_points"] == m["away_points"]:
                            continue
                        wk_, lk = (m["hk"], m["ak"]) if m["home_points"] > m["away_points"] else (m["ak"], m["hk"])
                        rw, rl = rank_before.get((s, m["league"], m["day"], wk_)), rank_before.get((s, m["league"], m["day"], lk))
                        if rw and rl and rw - rl >= 3:
                            tups.append({"m": m, "wk": wk_, "lk": lk, "rw": rw, "rl": rl, "gap": rw - rl})
                    tups.sort(key=lambda u: -u["gap"])
                    pbs = sorted([r for r in dd if r["prior_n"] >= 5 and (r["total"] or 0) > r["prior_max"]],
                                 key=lambda r: (-r["total"], r["seq"]))
                    debut = sorted([r for r in dd if r["prior_n"] == 0 and r["prior_max"] == 0], key=lambda r: -(r["total"] or 0))
                    so = [r for r in dd if r["shootoff"] is not None and r["win"]]
                    v["days"].append({
                        "date": date, "weekday": wd, "tier_name": tier_name, "leagues": leagues,
                        "top": sorted([r for r in dd if r["total"]], key=lambda r: (-r["total"], r["seq"]))[:5],
                        "teams": sorted(team_res, key=lambda r: -r["total"])[:3],
                        "upsets": upsets[:3], "team_upsets": tups[:3], "pbs": pbs, "debut": debut, "shootoffs": so,
                        "n_duels": len(dd) // 2, "avg": avg([r["total"] for r in dd if r["total"] and r["total"] >= MIN_VALID]),
                    })
                # Wochenendwertung: bester Schnitt (mind. 2 Antritte am Wochenende)
                wd_all = defaultdict(list)
                for m in ms:
                    for r in by_match[m["seq"]]:
                        wd_all[r["pk"]].append(r)
                best = []
                for pk, rl in wd_all.items():
                    vals = [r["total"] for r in rl if r["total"] and r["total"] >= MIN_VALID]
                    if len(rl) >= 2 and len(vals) == len(rl):
                        best.append({"pk": pk, "n": len(rl), "avg": sum(vals) / len(vals), "w": sum(r["win"] for r in rl),
                                     "tk": rl[-1]["tk"], "team": rl[-1]["team"]})
                v["best_avg"] = sorted(best, key=lambda b: -b["avg"])[:5]
                # Tabellenspitze nach dem Wochenende (je Liga, die angetreten ist)
                leads = []
                for slug in dict.fromkeys(m["league"] for m in sorted(ms, key=lambda m: (m["tier"], m["group"] != "Nord", m["league"]))):
                    lt = league_tables[(s, slug)]
                    days, ranks, pts = rank_progress(lt)
                    lastday = max(m["day"] for m in ms if m["league"] == slug)
                    i = days.index(lastday)
                    firstday = min(m["day"] for m in ms if m["league"] == slug)
                    j = days.index(firstday) - 1  # Stand vor dem Wochenende
                    for r in table_after(lt, lastday):
                        if not r["n"]:
                            continue
                        k = r["key"]
                        before = ranks[k][j] if j >= 0 and k in ranks else None
                        leads.append({"league": slug, "league_name": lt["name"], "tk": k, "team": r["team"], "day": lastday,
                                      "rank": r["rank"], "n": r["n"], "ind": r["ind"], "pts": r["pts"],
                                      "chg": (before - r["rank"]) if before else None})
                v["leads"] = leads
                v["pbs_all"] = list({r["pk"]: r for r in sorted((r for dd in v["days"] for r in dd["pbs"]),
                                                                  key=lambda r: (r["total"], -r["seq"]))}.values())[::-1]
                v["wks"] = sorted({m["day"] for m in ms})
                v["vdates"] = sorted({m["date"] for m in ms})
                return v
            we["views"] = [{"id": "all", "label": "Gesamt", "tier": ms[0]["tier"], **build_view(ms)}]
            slugs = sorted({m["league"] for m in ms}, key=lambda x: (x[0], "nord" not in x, x))
            if True:
                for slug in slugs:
                    lt = league_tables[(s, slug)]
                    we["views"].append({"id": slug, "label": lt["name"].replace("Bundesliga", "BL"), "tier": lt["tier"],
                                        **build_view([m for m in ms if m["league"] == slug])})
            we.update({k: we["views"][0][k] for k in ("days", "best_avg", "leads", "pbs_all")})
            out.append(we)
    for i, we in enumerate(out):
        we["id"] = f'{we["season"]}-{sum(1 for w in out[:i] if w["season"] == we["season"]) + 1}'
    for i, we in enumerate(out):
        we["prev"] = out[i - 1]["id"] if i else None
        we["next"] = out[i + 1]["id"] if i + 1 < len(out) else None
        d0, d1 = we["dates"][0], we["dates"][-1]
        we["label"] = de_date(d0) if d0 == d1 else f"{de_date(d0)[:6]} bis {de_date(d1)}"
    # Seiten je Liga und Wettkampfwochenende (Liga zuerst, dann Wochenende)
    by_sl = defaultdict(list)
    for we in out:
        for vw in we["views"][1:]:
            by_sl[(we["season"], vw["id"])].append((we, vw))
    for (s, slug), lst in by_sl.items():
        for n, (we, vw) in enumerate(lst, 1):
            d0, d1 = vw["vdates"][0], vw["vdates"][-1]
            vw.update(n=n, page=f"{s}-{slug}-{n}", season=s, lname=league_tables[(s, slug)]["name"],
                      wklabel=("WK " if len(vw["wks"]) == 1 else "WK ") + " + ".join(str(d) for d in vw["wks"]),
                      dlabel=de_date(d0) if d0 == d1 else f"{de_date(d0)[:6]} bis {de_date(d1)}")
            vw["label_full"] = f'{n}. Wochenende · {vw["wklabel"]} · {vw["dlabel"]}'
        for i, (we, vw) in enumerate(lst):
            vw["prev"] = lst[i - 1][1]["page"] if i else None
            vw["next"] = lst[i + 1][1]["page"] if i + 1 < len(lst) else None
    for we in out:
        we["link"] = we["views"][1]["page"]
    return out, by_sl


# ---------------------------------------------------------------- Suche
def search_index(persons, team_list):
    norm = lambda s: re.sub(r"[^a-z0-9 ]", " ", unicodedata.normalize("NFKD", s.lower().replace("ß", "ss"))  # noqa: E731
                            .encode("ascii", "ignore").decode())
    items = []
    for t in team_list:
        names = sorted(TEAM_ALL_NAMES.get(t["key"], set()) - {t["name"]})
        items.append([t["name"], f'verein/{t["key"]}.html', 1,
                      (t["current"]["league_name"] if t.get("current") else "Verein") + (f' · früher {names[0]}' if names else ""),
                      " ".join(norm(n) for n in [t["name"], *names]), 10000 + t["n"]])
    for p in persons.values():
        items.append([p["name"], f'schuetze/{p["pk"]}.html', 0, f'{p["last_team"]} · {p["n"]} Antritte',
                      " ".join(norm(n) for n in [p["name"], *p.get("alt_names", [])]), p["n"]])
    return items


# ---------------------------------------------------------------- Vergleichsseite
def _lshort(r):
    return f"{r['tier']}. BL {r['group']}"


def write_compare(kind, key, data):
    """Daten für vergleich.html, eine Datei je Team/Person. Als Skript statt JSON, damit es auch ohne Server (file://) lädt."""
    ref = f"{kind}/{key}"
    f = OUT / "vergleich" / f"{ref}.js"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"(window.CMP=window.CMP||{{}})[{json.dumps(ref)}]=" +
                 json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";", encoding="utf-8")


def _r(x, nd=2):
    return None if x is None else round(x, nd)


def _top(vs, own, name, won):
    """Vorschläge: häufigste Gegner, bei Gleichstand das jüngste Duell zuerst. vs-Listen sind neueste zuerst."""
    rows = sorted(((k, rl) for k, rl in vs.items() if k != own), key=lambda x: (x[1][0]["s"], x[1][0]["d"]), reverse=True)
    rows.sort(key=lambda x: -len(x[1]))
    return [[k, name(k), len(rl), sum(1 for r in rl if won(r))] for k, rl in rows[:10]]


def compare_person(p, views, cur_tier, current, persons):
    """views: Ansichten aus dem Profil (id, tier, v). Ein-Liga-Profile bekommen die Liga-Ansicht als Verweis auf „all“."""
    def view(v, tier):
        by = defaultdict(list)
        for r in v["duels"]:
            by[r["season"]].append(r)
        return {"n": v["n"], "w": v["wins"], "avg": _r(v["avg"]), "best": v["best"] or None,
                "streak": v["streak"], "cur": v["cur_streak"] if tier in (None, cur_tier) else None,
                "n380": v["n380"], "n390": v["n390"], "so": [v["so_w"], v["so_n"]], "close": [v["close_w"], v["close_n"]],
                "seasons": {s: {"avg": _r(avg([r["total"] for r in rl])), "n": len(rl), "w": sum(r["win"] for r in rl)}
                            for s, rl in by.items()}}
    out = {vw["id"]: view(vw["v"], vw["tier"]) for vw in views}
    if len(out) == 1:
        out[f"t{p['duels'][0]['tier']}"] = "all"
    vs = defaultdict(list)
    for r in reversed(p["duels"]):
        if r["opk"]:
            vs[r["opk"]].append({"s": r["season"], "l": r["league"], "ln": _lshort(r), "t": r["tier"], "d": r["day"], "dt": r["date"],
                                 "x": r["anchor"], "a": r["total"], "b": r["opp_total"], "sa": r["shootoff"], "sb": r["opp_shootoff"],
                                 "w": bool(r["win"]), "ta": r["team"], "tb": r["opp_team"]})
    return {"name": p["name"], "sub": p["last_team"], "active": p["last"] == current, "views": out, "vs": vs,
            "top": _top(vs, p["pk"], lambda k: persons[k]["name"], lambda r: r["w"])}


def compare_team(t, current, team_names):
    def view(v, tier):
        ms = [m for m in v["matches"] if m["played"]]
        seasons = {}
        for h in t["history"]:
            sm = [m for m in ms if m["season"] == h["season"] and m["league"] == h["league"]]
            if sm:
                seasons[h["season"]] = {"avg": _r(team_season_avg(t["key"], sm)["avg"], 1), "rank": h["rank"], "ln": _lshort(sm[0]), "tier": h["tier"]}
        t1 = [h for h in t["history"] if h["tier"] == 1]
        done1 = [h["rank"] for h in t1 if h["season"] != current]
        d = {"n": v["n"], "w": v["w"], "avg": _r(v["avg_all"]["avg"], 1), "best": v["best_total"][0] if v["best_total"] else None,
             "streak": v["streak"]["streak"] if v["streak"] else 0, "nseasons": len({m["season"] for m in ms}), "seasons": seasons}
        if tier != 2:
            d.update(t1=len(t1), top1=min(done1) if done1 else None, finals=len(t["final_apps"]), titles=len(t["titles"]))
        return d
    tiers = sorted({m["tier"] for m in t["matches"] if m["played"]})
    out = {vw["id"]: view(vw["v"], vw["tier"]) for vw in t["views"]}
    if len(out) == 1 and tiers:
        out[f"t{tiers[0]}"] = "all"
    vs = defaultdict(list)
    for m in sorted(t["matches"], key=lambda m: -m["seq"]):
        if m["played"]:
            sd = team_side(m, t["key"])
            vs[m["ak"] if m["hk"] == t["key"] else m["hk"]].append(
                {"s": m["season"], "l": m["league"], "ln": _lshort(m), "t": m["tier"], "d": m["day"], "dt": m["date"], "x": m["anchor"],
                 "a": sd["total"], "b": sd["opp_total"], "pa": sd["points"] or 0, "pb": sd["opp_points"] or 0})
    return {"name": t["name"], "sub": t["current"]["league_name"] if t["current"] else "", "active": bool(t["current"]), "views": out, "vs": vs,
            "top": _top(vs, t["key"], lambda k: team_names[k], lambda r: r["pa"] > r["pb"])}


# ---------------------------------------------------------------- Bundesliga-Finale
FIN_ROUNDS = [("viertel", "Viertelfinale"), ("halb", "Halbfinale"), ("bronze", "Bronzefinale"), ("gold", "Finale")]


def load_finals(team_names):
    p = ROOT / "data" / "finals.json"
    if not p.exists():
        return {}
    out = {}
    rname = dict(FIN_ROUNDS)
    for s, f in sorted(json.loads(p.read_text(encoding="utf-8")).items()):
        ms = sorted(f["matches"], key=lambda m: [k for k, _ in FIN_ROUNDS].index(m["round"]))
        for m in ms:
            m["hk"], m["ak"] = team_key(m["home"]), team_key(m["away"])
            m["home"], m["away"] = team_names.get(m["hk"], m["home"]), team_names.get(m["ak"], m["away"])
            m.update(played=True, season=s, round_name=rname[m["round"]], anchor=f'{m["round"]}-{m["hk"]}-{m["ak"]}')
            for du in m["duels"]:
                for side in ("home", "away"):
                    du[side].setdefault("shootoff", None)
                    du[side]["series"] = None
        places = {}
        for m in ms:
            win, lose = (m["hk"], m["ak"]) if m["home_points"] > m["away_points"] else (m["ak"], m["hk"])
            if m["round"] == "gold":
                places[win], places[lose] = 1, 2
            elif m["round"] == "bronze":
                places[win], places[lose] = 3, 4
            elif m["round"] == "halb":
                places.setdefault(lose, 3)
            else:
                places.setdefault(lose, 5)
        names = {m["hk"]: m["home"] for m in ms} | {m["ak"]: m["away"] for m in ms}
        f.update(matches=ms, rounds=[(k, n, [m for m in ms if m["round"] == k]) for k, n in FIN_ROUNDS],
                 places=sorted(({"tk": k, "team": names[k], "place": v} for k, v in places.items()), key=lambda x: (x["place"], x["team"])))
        out[s] = f
    return out


# ---------------------------------------------------------------- Herkunft (Weltkarte)
NATION_ISO = {
    "Deutschland": "276", "Aserbaidschan": "031", "Belgien": "056", "Bulgarien": "100", "Dänemark": "208",
    "Finnland": "246", "Frankreich": "250", "Griechenland": "300", "Indien": "356", "Iran": "364", "Israel": "376",
    "Italien": "380", "Kirgisistan": "417", "Kolumbien": "170", "Kroatien": "191", "Mexiko": "484", "Mongolei": "496",
    "Niederlande": "528", "Norwegen": "578", "Polen": "616", "Rumänien": "642", "Russland": "643", "Schweden": "752",
    "Schweiz": "756", "Serbien": "688", "Spanien": "724", "Tschechien": "203", "Türkei": "792", "Ukraine": "804",
    "Ungarn": "348", "Vereinigtes Königreich": "826", "Ägypten": "818", "Österreich": "040", "Wallis und Futuna": "876",
    "Slowenien": "705", "Slowakei": "703", "Litauen": "440", "Lettland": "428", "Estland": "233", "Luxemburg": "442",
    "Portugal": "620", "Irland": "372", "Kasachstan": "398", "Usbekistan": "860", "Belarus": "112", "Weißrussland": "112",
    "Vereinigte Staaten": "840", "USA": "840", "Kanada": "124", "Brasilien": "076", "Argentinien": "032", "China": "156",
    "Japan": "392", "Südkorea": "410", "Korea, Republik": "410", "Australien": "036", "Neuseeland": "554",
    "Georgien": "268", "Armenien": "051", "Moldau": "498", "Bosnien und Herzegowina": "070", "Montenegro": "499",
    "Nordmazedonien": "807", "Albanien": "008", "Zypern": "196", "Malta": "470", "Island": "352", "Vietnam": "704",
    "Thailand": "764", "Singapur": "702", "Malaysia": "458", "Indonesien": "360", "Südafrika": "710", "Tunesien": "788",
    "Marokko": "504", "Algerien": "012", "Venezuela": "862", "Peru": "604", "Chile": "152", "Kuba": "192",
}


def world_map(counts):
    """counts: {iso: (name, n)} -> SVG mit eingefärbten Ländern (Stufen) und Tooltip."""
    shapes = json.loads((ROOT / "data" / "world_110m.json").read_text(encoding="utf-8"))
    steps = [(1, "--m1"), (2, "--m2"), (5, "--m3"), (10, "--m4"), (50, "--m5")]
    out = ['<svg class="chart worldmap" viewBox="0 0 960 470" role="img" aria-label="Herkunftsländer der Schütz*innen">']
    for sh in shapes:
        c = counts.get(sh.get("id"))
        if c:
            var = [v for lo, v in steps if c[1] >= lo][-1]
            out.append(f'<path d="{sh["d"]}" class="on" style="fill:var({var})" data-tip="{escape(c[0])}: {c[1]}"/>')
        else:
            out.append(f'<path d="{sh["d"]}"/>')
    out.append("</svg>")
    return "".join(out)


def main():
    seasons = load()
    season_ids = [s["season"] for s in seasons]
    current = season_ids[-1]
    duels, matches, team_names, roster, league_tables, foreign = build_model(seasons)
    FOREIGN.update(foreign)
    persons = build_stats(duels, matches, team_names, league_tables, season_ids)
    finals = load_finals(team_names)
    _cp_file = ROOT / "data" / "finals_champions.json"
    champions = {}
    for cs, c in (json.loads(_cp_file.read_text(encoding="utf-8"))["champions"].items() if _cp_file.exists() else []):
        ck = team_key(c["team"])
        champions[cs] = {"season": cs, "tk": ck, "team": team_names.get(ck, c["team"]), "link": ck in team_names,
                         "place": c["place"], "has": False}
    for cs, f in finals.items():
        w = f["places"][0]
        champions[cs] = {"season": cs, "tk": w["tk"], "team": w["team"], "link": True, "place": f["place"], "has": True}
    champions = dict(sorted(champions.items()))
    for p in persons.values():
        p["finals"] = []
    for s, f in finals.items():
        for m in f["matches"]:
            for du in m["duels"]:
                for side, other, tk, ok, tn, on in (("home", "away", m["hk"], m["ak"], m["home"], m["away"]),
                                                    ("away", "home", m["ak"], m["hk"], m["away"], m["home"])):
                    pk = person_key(du[side]["name"])
                    if pk in persons:
                        persons[pk]["finals"].append({
                            "season": s, "round": m["round"], "round_name": m["round_name"], "anchor": m["anchor"],
                            "tk": tk, "team": tn, "otk": ok, "opp_team": on, "opk": person_key(du[other]["name"]),
                            "total": du[side]["total"], "opp_total": du[other]["total"], "point": du[side]["point"],
                            "opp_point": du[other]["point"]})
    for p in persons.values():
        fv = [r["total"] for r in p["finals"] if r["total"] >= MIN_VALID]
        p["finals_sum"] = {"n": len(p["finals"]), "w": sum(r["point"] == 1 for r in p["finals"]),
                           "l": sum(r["opp_point"] == 1 for r in p["finals"]), "avg": sum(fv) / len(fv) if fv else None}

    # Vereine
    teams = defaultdict(lambda: {"matches": [], "history": []})
    for m in matches:
        teams[m["hk"]]["matches"].append(m)
        teams[m["ak"]]["matches"].append(m)
    for (s, slug), lt in league_tables.items():
        for r in lt["table"]:
            teams[r["key"]]["history"].append({"season": s, "league": slug, "league_name": lt["name"],
                                               "tier": lt["tier"], "rank": r["rank"], "pts": r["pts"],
                                               "ind": r["ind"], "n_teams": len(lt["table"])})
    tstreaks = {t["tk"]: t for t in team_streaks(matches)}
    team_list = []

    def team_view(tk, tm, tduels):
        """Kennzahlen eines Vereins für eine Teilmenge der Begegnungen (z. B. nur 1. BL)."""
        played = [m for m in tm if m["played"]]
        v = {"key": tk, "matches": tm, "n": len(played)}
        v["w"] = sum(1 for m in played if (team_side_raw(m, tk)[1] or 0) > (team_side_raw(m, tk)[2] or 0))
        totals = [(team_side_raw(m, tk)[0], m) for m in played]
        totals = [(x, m) for x, m in totals if x]
        v["best_total"] = max(totals, key=lambda x: x[0]) if totals else None
        st = next((x for x in team_streaks(tm) if x["tk"] == tk), None)
        if st:
            st["running"] = st["running"] and st["to"]["season"] == current
        v["streak"] = st
        sh = defaultdict(list)
        for r in tduels:
            sh[r["pk"]].append(r)
        v["shooters"] = sorted(({**shooter_stats(rl), "pk": pk, "name": persons[pk]["name"]} for pk, rl in sh.items()),
                               key=lambda r: (-r["n"], -(r["avg"] or 0)))
        v["pos_all"] = pos_split(tduels)
        hm, miss = {"H": [], "A": []}, set()
        for m in played:
            side = "home" if m["hk"] == tk else "away"
            if m["hs"] is None:
                miss.add((m["season"], m["league_name"]))
                continue
            tot, pts, opts = team_side_raw(m, tk)
            hm["H" if m["hs"] == side else "A"].append({"win": (pts or 0) > (opts or 0), "total": tot,
                                                       "vh": m["hs"] not in (side, "neutral")})
        hm["AH"] = [x for x in hm["A"] if x["vh"]]
        hm["AO"] = [x for x in hm["A"] if not x["vh"]]
        v["ha"] = {k: {**mini([{"win": x["win"], "total": None} for x in vv]),
                       "avg": (lambda tt: sum(tt) / len(tt) if tt else None)(
                           [x["total"] for x in vv if x["total"] and x["total"] >= 5 * MIN_VALID])}
                   for k, vv in hm.items()}
        v["ha"]["missing"] = sorted(miss)
        v["duels"] = tduels
        v["avg_all"] = team_season_avg(tk, tm)
        v["only_cur"] = all(m["season"] == current for m in played)
        return v
    for tk, t in teams.items():
        t["key"] = tk
        t["name"] = team_names.get(tk, tk)
        t["history"].sort(key=lambda h: h["season"], reverse=True)
        t["current"] = next((h for h in t["history"] if h["season"] == current), None)
        t["streak"] = tstreaks.get(tk)
        if t["streak"]:
            t["streak"]["running"] = t["streak"]["running"] and t["streak"]["to"]["season"] == current
        t["leagues_all"] = sorted({h["league"] for h in t["history"]})
        t["leagues_cur"] = [t["current"]["league"]] if t["current"] else []
        played = [m for m in t["matches"] if m["played"]]
        t["n"] = len(played)
        t["w"] = sum(1 for m in played if (m["home_points"] if m["hk"] == tk else m["away_points"]) >
                     (m["away_points"] if m["hk"] == tk else m["home_points"]))
        totals = [(m["home_total"] if m["hk"] == tk else m["away_total"], m) for m in played]
        totals = [(v, m) for v, m in totals if v]
        t["best_total"] = max(totals, key=lambda x: x[0]) if totals else None
        t["tier1_seasons"] = sum(1 for h in t["history"] if h["tier"] == 1)
        sh = defaultdict(list)
        for r in duels:
            if r["tk"] == tk:
                sh[r["pk"]].append(r)
        t["shooters"] = sorted(({**shooter_stats(rl), "pk": pk, "name": persons[pk]["name"]} for pk, rl in sh.items()),
                               key=lambda r: (-r["n"], -(r["avg"] or 0)))
        t["shooters_current"] = [s for s in t["shooters"] if current in s["seasons"]]
        for s in t["shooters_current"]:
            s["cur"] = shooter_stats([r for r in sh[s["pk"]] if r["season"] == current])
            s["foreign"] = foreign.get((current, s["pk"]))
            s["_recs"] = persons[s["pk"]]["duels"]
        t["shooters_current"].sort(key=lambda s: -(s["cur"]["avg"] or 0))
        # Setzliste: Ergebnis je Wettkampf der laufenden Saison
        if t["current"]:
            lt = league_tables[(current, t["current"]["league"])]
            t["cur_days"] = [d["day"] for d in lt["matchdays"]]
            for s in t["shooters_current"]:
                s["wk"] = {}
                for r in sh[s["pk"]]:
                    if r["season"] == current:
                        s["wk"].setdefault(r["day"], r)
        tduels = [r for r in duels if r["tk"] == tk]
        t["pos_all"] = pos_split(tduels)
        t["pos_cur"] = pos_split([r for r in tduels if r["season"] == current])
        # Heim/Auswärts auf Teamebene (Begegnungen)
        hm = {"H": [], "A": []}
        miss = set()
        for m in played:
            side = "home" if m["hk"] == tk else "away"
            if m["hs"] is None:
                miss.add((m["season"], m["league_name"]))
                continue
            tot, pts, opts = team_side_raw(m, tk)
            hm["H" if m["hs"] == side else "A"].append({"win": (pts or 0) > (opts or 0), "total": tot,
                                                       "vh": m["hs"] not in (side, "neutral")})
        hm["AH"] = [x for x in hm["A"] if x["vh"]]
        hm["AO"] = [x for x in hm["A"] if not x["vh"]]
        t["ha"] = {k: {**mini([{"win": x["win"], "total": None} for x in v]),
                       "avg": (lambda tt: sum(tt) / len(tt) if tt else None)(
                           [x["total"] for x in v if x["total"] and x["total"] >= 5 * MIN_VALID])}
                   for k, v in hm.items()}
        t["ha"]["missing"] = sorted(miss)
        t["badges"] = team_badges(tk, t["matches"], t["history"], current)
        t["finals"] = []
        for fs, f in finals.items():
            pl = next((x["place"] for x in f["places"] if x["tk"] == tk), None)
            if pl:
                t["finals"].append({"season": fs, "place": pl, "matches": [m for m in f["matches"] if tk in (m["hk"], m["ak"])]})
        # Finalteilnahme = Platz 1-4 einer 1.-BL-Gruppe nach der Vorrunde (abgeschlossene Saisons)
        t["final_apps"] = sorted(h["season"] for h in t["history"] if h["tier"] == 1 and h["rank"] <= 4 and h["season"] != current)
        if t["final_apps"]:
            n = len(t["final_apps"])
            t["badges"] = [{"label": "Finalteilnahme" if n == 1 else f"{n} Finalteilnahmen",
                            "tip": "Bundesliga-Finale (Top 4 nach der Vorrunde): " + ", ".join(x[:4] + "/" + x[5:] for x in t["final_apps"]),
                            "href": "finale/index.html"}] + t["badges"]
        t["titles"] = [c["season"] for c in champions.values() if c["tk"] == tk]
        if t["titles"]:
            t["badges"] = [{"label": ("" if len(t["titles"]) == 1 else f'{len(t["titles"])}× ') + "Deutscher Meister",
                            "tip": "Bundesliga-Finale gewonnen: " + ", ".join(x[:4] + "/" + x[5:] for x in t["titles"]),
                            "href": "finale/index.html"}] + t["badges"]
        t["cur_avg"] = team_season_avg(tk, [m for m in t["matches"] if m["season"] == current]) if t["current"] else None
        t["avg_all"] = team_season_avg(tk, t["matches"])
        t["only_cur"] = all(m["season"] == current for m in played)
        t["views"] = [{"id": "all", "label": "Gesamt", "tier": None, "v": t, "badges": t["badges"]}]
        tiers = sorted({m["tier"] for m in played})
        if len(tiers) > 1:
            for tier in tiers:
                t["views"].append({"id": f"t{tier}", "label": f"nur {tier}. BL", "tier": tier,
                                   "v": team_view(tk, [m for m in t["matches"] if m["tier"] == tier],
                                                  [r for r in tduels if r["tier"] == tier]),
                                   "badges": ([b for b in t["badges"] if "Deutscher Meister" in b["label"] or "Finalteilnahme" in b["label"]] if tier == 1 else []) +
                                             team_badges(tk, [m for m in t["matches"] if m["tier"] == tier],
                                                         [h for h in t["history"] if h["tier"] == tier], current)})
        if len(t["views"]) > 1:
            ct = t["current"]["tier"] if t["current"] else max(played, key=lambda m: m["seq"])["tier"]
            t["views"] = sorted(t["views"][1:], key=lambda v: v["tier"] != ct) + t["views"][:1]
        team_list.append(t)
    team_list.sort(key=lambda t: t["name"].lower())

    # Rekorde: gesamt und je Liga
    for p in persons.values():
        p["streak_running"] = p["streak_running"] and p["last"] == current

    def records(dsub, msub, avg_tier1, min_pct=50):
        per = defaultdict(list)
        for r in dsub:
            per[r["pk"]].append(r)
        pl = []
        for pk, rl in per.items():
            st = shooter_stats(rl)
            st.update(pk=pk, name=persons[pk]["name"])
            st["streak_running"] = st["streak_running"] and rl[-1]["season"] == current
            if avg_tier1:
                st["avg_n"] = sum(1 for r in rl if r["tier"] == 1)
                st["avg_v"] = avg([r["total"] for r in rl if r["tier"] == 1])
            else:
                st["avg_n"], st["avg_v"] = st["n"], st["avg"]
            pl.append(st)
        tstr = team_streaks(msub)
        for t in tstr:
            t["running"] = t["running"] and t["to"]["season"] == current
        teamres = []
        for m in msub:
            if m["played"] and m["duels"]:
                for side, k in (("home", "hk"), ("away", "ak")):
                    if m[f"{side}_total"]:
                        teamres.append({"team": m[side], "tk": m[k], "total": m[f"{side}_total"], "m": m})
        # Teamtreue: Saisons für denselben Verein (und längste ununterbrochene Folge)
        pt = defaultdict(list)
        for r in dsub:
            pt[(r["pk"], r["tk"])].append(r)
        loyal = []
        for (pk, tk), rl in pt.items():
            sis = sorted({r["si"] for r in rl})
            run = best = 1
            for a, b in zip(sis, sis[1:]):
                run = run + 1 if b == a + 1 else 1
                best = max(best, run)
            loyal.append({"pk": pk, "tk": tk, "seasons": len(sis), "run": best, "n": len(rl),
                          "first": season_ids[sis[0]], "last": season_ids[sis[-1]], "active": season_ids[sis[-1]] == current})
        loyal.sort(key=lambda x: (-x["seasons"], -x["run"], -x["n"]))
        # Konstanz: geringste Streuung (Standardabweichung) der gültigen Einzelergebnisse
        min_steady = MIN_DUELS_LIFE if min_pct >= 50 else min_pct
        steady = []
        for pk, rl in per.items():
            v = [r["total"] for r in rl if r["total"] and r["total"] >= MIN_VALID]
            if len(v) >= min_steady:
                mu = sum(v) / len(v)
                steady.append({"pk": pk, "n": len(v), "avg": mu, "sd": (sum((x - mu) ** 2 for x in v) / len(v)) ** 0.5})
        steady.sort(key=lambda x: x["sd"])
        return {
            "loyal": loyal[:15], "steady": steady[:15], "min_steady": min_steady,
            "avg": sorted([p for p in pl if p["avg_n"] >= MIN_DUELS_LIFE and p["avg_v"]], key=lambda p: -p["avg_v"])[:REC_AVG_N],
            "duels": sorted(pl, key=lambda p: -p["n"])[:10],
            "wins": sorted(pl, key=lambda p: -p["wins"])[:10],
            "streak": sorted(pl, key=lambda p: (-p["streak"], -(p["avg"] or 0)))[:15],
            "n390": sorted([p for p in pl if p["n390"]], key=lambda p: -p["n390"])[:10],
            "n380": sorted([p for p in pl if p["n380"]], key=lambda p: -p["n380"])[:10],
            "min_pct": min_pct,
            "winpct": sorted([p for p in pl if p["n"] >= min_pct], key=lambda p: (-p["winpct"], -p["n"]))[:10],
            "shootoff": sorted([p for p in pl if p["so_n"]], key=lambda p: (-p["so_w"], -p["so_w"] / p["so_n"], p["so_n"]))[:10],
            "close": sorted([p for p in pl if p["close_n"]], key=lambda p: (-p["close_w"], -p["close_w"] / p["close_n"], p["close_n"]))[:10],
            "results": sorted([r for r in dsub if r["total"]], key=lambda r: (-r["total"], r["seq"]))[:15],
            "team_streak": tstr[:10],
            "team_results": sorted(teamres, key=lambda r: (-r["total"], r["m"]["seq"]))[:15],
        }

    plist = list(persons.values())
    league_order = sorted({(r["tier"], r["group"], r["league"], r["league_name"]) for r in duels},
                          key=lambda x: (x[0], x[1] != "Nord", x[2]))
    recsets = [{"id": "gesamt", "label": "Gesamt", "avg_label": "Bester ewiger Schnitt (1. BL)", "tier": 0,
                "eternal": ["Nord", "Süd"],
                "avg_note": f"Mindestens {MIN_DUELS_LIFE} Antritte in der 1. Bundesliga.",
                **records(duels, matches, True)}]
    for tier, grp, slug, lname in league_order:
        recsets.append({"id": slug, "label": lname, "avg_label": "Bester ewiger Schnitt", "tier": tier,
                        "eternal": [grp] if tier == 1 else [],
                        "avg_note": f"Mindestens {MIN_DUELS_LIFE} Antritte in der {lname}.",
                        **records([r for r in duels if r["league"] == slug],
                                  [m for m in matches if m["league"] == slug], False, 14 if tier == 2 else 50)})
    # Ewige Tabellen 1. BL Nord und Süd, erst seit es 12 Teams gibt (2015/16)
    ETERNAL_FROM = "2015-16"
    eternal_tables = []
    for grp in ("Nord", "Süd"):
        eternal = defaultdict(lambda: {"seasons": 0, "pts": 0, "ind": 0, "titles": 0})
        for (s, slug), lt in league_tables.items():
            if lt["tier"] != 1 or lt["group"] != grp or s < ETERNAL_FROM:
                continue
            for r in lt["table"]:
                e = eternal[r["key"]]
                e["seasons"] += 1
                e["pts"] += (r["pts"][0] or 0)
                e["ind"] += (r["ind"][0] or 0)
                e["titles"] += 1 if (r["rank"] == 1 and s != current) else 0
        eternal_tables.append({"group": grp, "since": ETERNAL_FROM,
                               "rows": sorted(({"tk": k, **v} for k, v in eternal.items()),
                                              key=lambda e: (-e["pts"], -e["ind"]))})

    # Vereinswechsel, heißeste Hand
    moves = transfers(persons, season_ids)
    for t in team_list:
        t["moves_in"] = [mv for mv in moves if mv["season"] == current and mv["to_tk"] == t["key"]]
        t["moves_out"] = [mv for mv in moves if mv["season"] == current and mv["from_tk"] == t["key"]]
        for vw in t["views"]:
            vw["moves_in"] = [mv for mv in t["moves_in"] if vw["tier"] in (None, mv["to_tier"])]
            vw["moves_out"] = [mv for mv in t["moves_out"] if vw["tier"] in (None, mv["from_tier"])]
    hot = hot_hand(duels, current, persons)
    # Saisonprognose: Daten für den Tabellenrechner je Liga der laufenden Saison
    def prognosis(lt):
        rows = [{"k": r["key"], "t": r["team"], "p": list(r["pts"]), "i": list(r["ind"]), "r": r.get("rings", 0)}
                for r in lt["table"]]
        savg, info = {}, []
        lm = [m for m in matches if m["season"] == current and m["league"] == lt["slug"]]
        for r in lt["table"]:
            ta = team_season_avg(r["key"], lm)
            savg[r["key"]] = round(ta["avg"], 1) if ta["avg"] else None
            info.append({"tk": r["key"], "team": r["team"], **ta})
        info.sort(key=lambda x: -(x["avg"] or 0))
        open_m = [{"d": m["day"], "h": m["hk"], "a": m["ak"]} for m in lm if not m["played"]]
        return {"data": {"rows": rows, "games": played_games(lt["matchdays"]), "open": open_m, "avg": savg}, "info": info} if open_m else None

    # Saisons
    summaries = {s: season_summary(s, duels, matches, persons, current) for s in season_ids}
    # Nord/Süd-Verlauf
    lab = [s for s in season_ids]
    nord = [next((g["avg"] for g in summaries[s]["groups"] if g["group"] == "Nord"), None) for s in season_ids]
    sued = [next((g["avg"] for g in summaries[s]["groups"] if g["group"] == "Süd"), None) for s in season_ids]
    ns_chart = line_chart([("Nord", "--c-nord", nord), ("Süd", "--c-sued", sued)], [s[2:] for s in lab],
                          ylabel="Durchschnitt Einzelergebnis pro Saison, 1. Bundesliga Nord und Süd")
    ns_rows = list(zip(season_ids, nord, sued))

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    env.filters.update(de=de, date=de_date, pk=person_key, tkey=team_key, tk=lambda k: team_names.get(k, k))
    league_opts = [(slug, lname) for _, _, slug, lname in league_order]
    env.filters.update(lshort=lambda r: f"{r['tier']}. BL {dict(Nord='N', Süd='S', Ost='O', West='W', Südwest='SW').get(r['group'], r['group'])}")
    env.filters.update(isph=is_placeholder,
                       saisons=lambda n: f"{n} Saison" if n == 1 else f"{n} Saisons")
    env.globals.update(league_opts=league_opts, current=current, seasons=season_ids, team_names=team_names, persons=persons,
                       MIN_DUELS_LIFE=MIN_DUELS_LIFE, MIN_DUELS_SEASON=MIN_DUELS_SEASON, MIN_DUELS_AVG=MIN_DUELS_AVG, MIN_VALID=MIN_VALID,
                       generated=seasons[-1].get("scraped_at", "")[:10])
    env.globals["has_finals"] = bool(finals)

    if OUT.exists():
        shutil.rmtree(OUT)
    for sub in ("liga", "saison", "verein", "schuetze"):
        (OUT / sub).mkdir(parents=True)
    shutil.copy(ROOT / "templates" / "style.css", OUT / "style.css")
    shutil.copy(ROOT / "templates" / "app.js", OUT / "app.js")

    def render(tpl, path, **ctx):
        depth = path.count("/")
        html = env.get_template(tpl).render(base="../" * depth, **ctx)
        (OUT / path).write_text(html, encoding="utf-8")

    cur_leagues = [lt for (s, _), lt in league_tables.items() if s == current]
    cur_leagues.sort(key=lambda l: (l["tier"], l["group"] != "Nord", l["slug"]))
    last_day = None
    for lt in cur_leagues:
        if lt["tier"] == 1:
            played_days = [d for d in lt["matchdays"] if any(m["played"] for m in d["matches"])]
            if played_days:
                last_day = max(last_day or 0, played_days[-1]["day"])
    teams_by_key = {t["key"]: t for t in team_list}
    upcoming = {}
    for lt in cur_leagues:
        tab = {r["key"]: r for r in lt["table"]}
        open_m = [m for m in matches if m["season"] == current and m["league"] == lt["slug"] and not m["played"]]
        days = defaultdict(list)
        for m in sorted(open_m, key=lambda m: m["seq"]):
            days[(m["day"], m["date"])].append(preview(m, matches, duels, teams_by_key, current, tab))
        upcoming[lt["slug"]] = [{"day": d, "date": dt, "games": it} for (d, dt), it in sorted(days.items())]
    reviews, review_pages = weekend_reviews(duels, matches, league_tables, persons)
    env.globals["last_review"] = reviews[-1]["link"] if reviews else None
    render("index.html", "index.html", review=reviews[-1] if reviews else None, leagues=cur_leagues, summary=summaries[current], last_day=last_day,
           ns_chart=ns_chart, upcoming=upcoming, hot=hot)

    by_league = defaultdict(list)
    for r in duels:
        by_league[(r["season"], r["league"])].append(r["total"])
    for (s, slug), lt in league_tables.items():
        render("liga.html", f"liga/{s}-{slug}.html", lt=lt, upcoming=upcoming.get(slug) if s == current else None,
               prog=prognosis(lt) if s == current else None, hot=hot_hand([r for r in duels if r["league"] == slug], current, persons) if s == current else None,
               hist=histogram_block([(lt["name"], by_league[(s, slug)])], "h-liga"), bump=rank_chart(lt))
    for s in season_ids:
        lgs = sorted([lt for (ss, _), lt in league_tables.items() if ss == s],
                     key=lambda l: (l["tier"], l["group"] != "Nord", l["slug"]))
        render("saison.html", f"saison/{s}.html", final=finals.get(s), s=s, sm=summaries[s], leagues=lgs, hot=hot if s == current else None,
               review_leagues=sorted(((k[1], league_tables[k]["name"], v) for k, v in review_pages.items() if k[0] == s),
                                     key=lambda x: (x[0][0], "nord" not in x[0], x[0])))
    (OUT / "rueckblick").mkdir(exist_ok=True)
    for (s, slug), lst in review_pages.items():
        sl = sorted((k for k in review_pages if k[0] == s), key=lambda k: (k[1][0], "nord" not in k[1], k[1]))
        for we, vw in lst:
            tabs = []
            for k in sl:
                other = review_pages[k]
                tgt = next((o for w, o in other if w is we), None) or \
                    next((o for w, o in reversed(other) if w["dates"][0] <= we["dates"][0]), other[0][1])
                tabs.append({"label": league_tables[k]["name"].replace("Bundesliga", "BL"), "page": tgt["page"], "on": k[1] == slug})
            render("rueckblick.html", f"rueckblick/{vw['page']}.html", we=we, vw=vw, tabs=tabs, opts=[o for _, o in lst])
    (OUT / "finale").mkdir(exist_ok=True)
    for fs, f in finals.items():
        top = sorted((r for m in f["matches"] for d in m["duels"] for side in ("home", "away")
                      for r in [{"pk": person_key(d[side]["name"]), "total": d[side]["total"], "m": m,
                                 "tk": m["hk"] if side == "home" else m["ak"]}]), key=lambda r: -r["total"])[:5]
        render("finale.html", f"finale/{fs}.html", missing=[x for x in season_ids if x != current and x not in finals], f=f, top=top, all_finals=finals)
    if finals:
        fres = sorted(({"pk": person_key(d[sd]["name"]), "total": d[sd]["total"], "m": m, "s": fs,
                        "tk": m["hk"] if sd == "home" else m["ak"], "team": m["home"] if sd == "home" else m["away"]}
                       for fs, f in finals.items() for m in f["matches"] for d in m["duels"] for sd in ("home", "away")),
                      key=lambda r: (-r["total"], r["s"]))[:10]
        fteam = sorted(({"tk": tk, "team": tn, "total": tot, "m": m, "s": fs, "opp": on}
                        for fs, f in finals.items() for m in f["matches"]
                        for tk, tn, tot, on in ((m["hk"], m["home"], m["home_total"], m["away"]), (m["ak"], m["away"], m["away_total"], m["home"]))),
                       key=lambda r: -r["total"])[:10]
        fmost = sorted((p for p in persons.values() if p["finals"]), key=lambda p: (-p["finals_sum"]["n"], -p["finals_sum"]["w"], -(p["finals_sum"]["avg"] or 0)))[:15]
        render("finals.html", "finale/index.html", champions=champions, ctitles=sorted(((k, [c for c in champions.values() if c["tk"] == k]) for k in {c["tk"] for c in champions.values()}), key=lambda x: (-len(x[1]), x[1][-1]["team"])), missing=[x for x in season_ids if x != current and x not in finals], finals=finals, fres=fres, fteam=fteam, fmost=fmost)
    render("saisons.html", "saisons.html", champs=champions, finals=finals, summaries=summaries, ns_chart=ns_chart, ns_rows=ns_rows,
           champions={s: {lt["group"]: lt["table"][0] for (ss, _), lt in league_tables.items()
                          if ss == s and lt["tier"] == 1 and lt["table"]} for s in season_ids})
    by_team = defaultdict(list)
    for r in duels:
        by_team[r["tk"]].append(r)
    def team_season_chart(tk, ms):
        """Ø Teamergebnis je Saison (Regeln wie team_season_avg), ab 2 Saisons mit Wert."""
        by = defaultdict(list)
        for m in ms:
            by[m["season"]].append(m)
        st = {s: team_season_avg(tk, sm) for s, sm in by.items()}
        have = sorted(s for s, x in st.items() if x["avg"])
        if len(have) < 2:
            return ""
        ss = [s for s in season_ids if have[0] <= s <= have[-1]]
        tips = [f" ({by[s][0]['tier']}. BL, {st[s]['n']} WK)" if s in have else "" for s in ss]
        return line_chart([("Ø Teamergebnis", "--c-nord", [st[s]["avg"] if s in have else None for s in ss], {"tips": tips})],
                          [f"{s[2:4]}/{s[5:]}" for s in ss], ylabel="Ø Teamergebnis pro Saison", every=1)

    for t in team_list:
        for vw in t["views"]:
            vw["chart"] = team_season_chart(t["key"], vw["v"]["matches"])
            vw["hist"] = histogram_block(season_groups(vw["v"].get("duels") or by_team[t["key"]], season_ids),
                                         "h-verein" + ("" if vw["id"] == "all" else vw["id"]))
        bump = rank_chart(league_tables[(current, t["current"]["league"])], hl=t["key"]) if t.get("current") else ""
        render("verein.html", f"verein/{t['key']}.html", t=t, bump=bump)
        write_compare("verein", t["key"], compare_team(t, current, team_names))
    render("vereine.html", "vereine.html", teams=team_list)
    def person_charts(p, hid):
        chart = ""
        if len(p["per_season"]) >= 2:
            ps = defaultdict(list)
            for r in p["duels"]:
                ps[r["season"]].append(r["total"])
            ss = [s for s in season_ids if s >= p["first"] and s <= p["last"]]
            chart = line_chart([("Schnitt", "--c-nord", [avg(ps[s]) if s in ps else None for s in ss])],
                               [f"{s[2:4]}/{s[5:]}" for s in ss], ylabel="Saisondurchschnitt", every=1)
        last = [r for r in p["duels"] if r["total"] and r["total"] >= MIN_VALID][-20:]
        form = ""
        if len(last) >= 5 and p["avg"]:
            form = line_chart([("Ergebnis", "--c-sued", [r["total"] for r in last]),
                               ("Ewiger Schnitt", "--c-nord", [round(p["avg"], 1)] * len(last),
                                {"points": False, "end_label": f"Ø {de(p['avg'], 1)}"})],
                              [f"{r['season'][2:4]}/{r['season'][5:]}, {r['day']}. WK" for r in last],
                              ylabel="Formkurve: Ergebnisse der letzten Antritte",
                              blocks=[f"{r['season'][2:4]}/{r['season'][5:]}" for r in last])
        return {"v": p, "chart": chart, "form": form, "hid": hid,
                "hist": histogram_block(season_groups(p["duels"], season_ids), hid)}

    for p in plist:
        views = [{"id": "all", "label": "Gesamt", "tier": None, "moves": [mv for mv in moves if mv["pk"] == p["pk"]], **person_charts(p, "h-p")}]
        tiers = sorted({r["tier"] for r in p["duels"]})
        if len(tiers) > 1:
            for tier in tiers:
                sub = make_person(p["pk"], [r for r in p["duels"] if r["tier"] == tier], season_ids)
                sub["name"] = p["name"]
                sub["streak_running"] = sub["streak_running"] and sub["last"] == current
                views.append({"id": f"t{tier}", "label": f"nur {tier}. BL", "tier": tier, "moves": transfers({p["pk"]: sub}, season_ids),
                              **person_charts(sub, f"h-p{tier}")})
        cur_tier = p["duels"][-1]["tier"]
        if len(views) > 1:  # Reihenfolge: aktuelle Liga, andere Liga, Gesamt; aktuelle Liga vorausgewählt
            views = sorted(views[1:], key=lambda v: v["tier"] != cur_tier) + views[:1]
        info = roster.get(slugify(" ".join(reversed([x.strip() for x in p["name"].split(",", 1)]))))
        render("schuetze.html", f"schuetze/{p['pk']}.html", p=p, views=views, info=info, cur_tier=cur_tier)
        write_compare("schuetze", p["pk"], compare_person(p, views, cur_tier, current, persons))
    for thr in (390, 395):
        rows = []
        for p in plist:
            hits = [r for r in p["duels"] if (r["total"] or 0) >= thr]
            if hits:
                rows.append({"pk": p["pk"], "n": len(hits), "first": hits[0], "best": max(r["total"] for r in hits),
                             "best_r": max(hits, key=lambda r: (r["total"], -r["seq"]))})
        rows.sort(key=lambda r: (-r["n"], r["first"]["seq"]))
        render("club.html", f"club-{thr}.html", thr=thr, rows=rows, teams=False)
    for thr in (1900, 1925, 1950):
        rows = []
        for t in team_list:
            hits = [(team_side_raw(m, t["key"])[0], m) for m in sorted(t["matches"], key=lambda m: m["seq"])
                    if m["played"] and (team_side_raw(m, t["key"])[0] or 0) >= thr]
            if hits:
                bt, bm = max(hits, key=lambda h: (h[0], -h[1]["seq"]))
                rows.append({"tk": t["key"], "n": len(hits), "first": hits[0][1], "first_total": hits[0][0],
                             "best": bt, "best_m": bm})
        rows.sort(key=lambda r: (-r["n"], r["first"]["seq"]))
        if rows:
            render("club.html", f"club-{thr}.html", thr=thr, rows=rows, teams=True)
    nat = defaultdict(list)
    for p in plist:
        if current in p["seasons"]:
            info = roster.get(slugify(" ".join(reversed([x.strip() for x in p["name"].split(",", 1)]))))
            n = (info or {}).get("nation") or ""
            nat[n if n and not n.startswith("*") else "unbekannt"].append(p)
    nations = sorted(((k, sorted(v, key=lambda p: p["name"])) for k, v in nat.items() if k != "unbekannt"), key=lambda x: (-len(x[1]), x[0]))
    WORLD_IDS = {x.get("id") for x in json.loads((ROOT / "data" / "world_110m.json").read_text(encoding="utf-8"))}
    wmap = world_map({NATION_ISO[k]: (k, len(v)) for k, v in nations if k in NATION_ISO})
    render("schuetzen.html", "schuetzen.html", plist=sorted(plist, key=lambda p: p["name"].lower()), wmap=wmap,
           nations=nations, nat_unknown=len(nat.get("unbekannt", [])), nat_nomap=[k for k, _ in nations if NATION_ISO.get(k) not in WORLD_IDS])
    render("vergleich.html", "vergleich.html")
    render("rekorde.html", "rekorde.html", recsets=recsets, eternal={e["group"]: e for e in eternal_tables})
    render("wechsel.html", "wechsel.html", moves=sorted(moves, key=lambda mv: mv["season"], reverse=True),
           move_seasons=sorted({mv["season"] for mv in moves}, reverse=True))
    (OUT / "search.js").write_text("window.SEARCH=" + json.dumps(search_index(persons, team_list), ensure_ascii=False,
                                                                 separators=(",", ":")) + ";", encoding="utf-8")
    print(f"Fertig: {len(list(OUT.rglob('*.html')))} Seiten in {OUT}")


if __name__ == "__main__":
    main()
