# LP-Bundesliga Statistik

Statische Statistik-Website zur DSB-Bundesliga Luftpistole (1. und 2. Bundesliga, seit 2010/11).

## Ablauf

```bash
pip install -r requirements.txt                   # pdftotext (poppler-utils) wird fürs Archiv gebraucht
python3 scraper/scrape.py                         # laufende Saison von bundesliga.dsb.de -> data/seasons/<saison>.json
python3 scraper/import_archive.py archiv --download   # einmalig: Archiv-ZIPs 2010/11–2025/26 laden und einlesen
python3 scraper/import_hosts.py archiv            # einmalig: Ausrichter je Begegnung aus den Terminplänen (wkpl.pdf)
python3 build.py                                  # erzeugt site/ (reines HTML/CSS/JS, kein Server nötig)
```

`site/index.html` direkt im Browser öffnen oder den Ordner auf einen beliebigen Webspace bzw. GitHub Pages legen.

## Hinweise

- Die DSB-Seite zeigt nur die laufende Saison; ältere Saisons kommen aus dem Archiv (PDF bzw. Excel).
- Schützen werden über den Namen zusammengeführt („Nachname, Vorname“). Abweichende Schreibweisen ergeben getrennte Profile.
- Vereine werden über einen normalisierten Namen zusammengeführt („v.“ = „von“, Bindestriche, „e.V.“).
- Heim/Auswärts: Heim ist, wenn der eigene Verein den Wettkampftag ausrichtet. Ohne Ausrichter-Angabe (u. a. 2025/26, Teile von 2015/16–2023/24) wird die Begegnung nicht gezählt und auf der Seite als fehlend markiert.
- Schnitte ignorieren Ergebnisse unter 300 Ringen (Abbruch/Nichtantritt).
- Reihenfolge in allen Tabellen: 1. Teampunkte, 2. Einzelpunkte, 3. direkter Vergleich.
- Tabellen der Archivsaisons werden aus den Begegnungen berechnet (ohne Strafpunkte, ohne Bundesligafinale).
- Bekannte Lücken im Archiv: 2020/21 (Corona, keine Saison), einige 2. BL-Begegnungen und der 2. Wettkampftag 1. BL Süd 2024/25 ohne Einzelergebnisse.

## Hosting (GitHub Pages)

Die Seite wird automatisch von GitHub Actions gebaut (`.github/workflows/website.yml`), `site/` wird nicht eingecheckt.

- **Änderungen veröffentlichen:** Code, Vorlagen oder Daten ändern und nach `main` pushen. Ein paar Minuten später ist die neue Version online.
- **Automatische Aktualisierung:** Samstags und sonntags um 21 Uhr (MEZ) sowie montags und mittwochs früh holt der Job die laufende Saison von bundesliga.dsb.de. Nur wenn es neue Ergebnisse gibt, werden die Daten committet und die Seite neu veröffentlicht.
- **Manuell aktualisieren:** Im Repository unter *Actions → Website aktualisieren und veröffentlichen → Run workflow*.
- **Neue Saison:** Der Scraper erkennt die Saison selbst und legt `data/seasons/<saison>.json` an. Für die Spieltermine `data/termine.json` ergänzen.

## Hinweise
- Sprachumschalter: Button „English“ oben rechts übersetzt die festen Texte im Browser (Auswahl wird gespeichert).
- Automatische Saisonprognose: Button „Prognose eintragen“ erscheint nur mit `?prognose` in der Adresse einer Ligaseite der laufenden Saison.
- Jedes Ergebnis verlinkt auf die Ligaseite mit Anker `#wk<Tag>-<Heim>-<Gast>`; die Begegnung klappt dort auf.

- Fehlende Ausrichter der 1. BL (z. B. 2025/26) leitet `python3 -I scraper/infer_hosts.py <saison>` aus dem Ablauf der Wochenenden ab.
