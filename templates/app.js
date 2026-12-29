// Tooltips für Diagrammpunkte
const tip = document.getElementById('tip');
document.addEventListener('mouseover', e => {
  const t = e.target.closest('[data-tip]');
  if (!t) { tip.hidden = true; return; }
  tip.textContent = t.dataset.tip; tip.hidden = false;
});
document.addEventListener('mousemove', e => { tip.style.left = (e.clientX + 12) + 'px'; tip.style.top = (e.clientY - 28) + 'px'; });
// Suchfeld, Liga-Auswahl und „nur aktuelle Saison“ filtern Tabellenzeilen gemeinsam
const applyFilter = sel => {
  const q = (document.querySelector(`input[data-filter="${sel}"]`) || {value: ''}).value.toLowerCase().trim();
  const lg = (document.querySelector(`select.lsel[data-target="${sel}"]`) || {value: ''}).value;
  const cur = (document.querySelector(`input.lcur[data-target="${sel}"]`) || {checked: false}).checked;
  const ss = (document.querySelector(`select.ssel[data-target="${sel}"]`) || {value: ''}).value;
  document.querySelectorAll(sel + ' tbody tr').forEach(r => {
    const set = ((cur ? r.dataset.lgcur : r.dataset.lg) || '').split(' ').filter(Boolean);
    let show = !q || r.textContent.toLowerCase().includes(q);
    if (show && lg) show = set.includes(lg);
    if (show && cur && !lg) show = set.length > 0;
    if (show && ss) show = r.dataset.season === ss;
    r.hidden = !show;
  });
};
document.querySelectorAll('input[data-filter]').forEach(inp => inp.addEventListener('input', () => applyFilter(inp.dataset.filter)));
document.querySelectorAll('select.lsel, input.lcur, select.ssel').forEach(el => el.addEventListener('change', () => applyFilter(el.dataset.target)));
// Auswahl der Rekord-Liga
document.querySelectorAll('.tsel.recsw').forEach(g => {
  g.addEventListener('click', e => { const b = e.target.closest('button[data-id]'); if (!b) return;
    g.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
    document.querySelectorAll('.recset').forEach(r => r.hidden = r.dataset.id !== b.dataset.id); });
});
// Sortierbare Tabellen
const val = td => { const t = td.textContent.trim(); const m = t.replace(/\./g,'').replace(',', '.').match(/^-?\d+(\.\d+)?/); return m ? parseFloat(m[0]) : t.toLowerCase(); };
document.querySelectorAll('table.sortable').forEach(tbl => {
  [...tbl.tHead.rows[tbl.tHead.rows.length - 1].cells].forEach((th, i) => {
    th.classList.add('sort');
    th.addEventListener('click', () => {
      const body = tbl.tBodies[0], dir = th.dataset.dir === 'desc' ? 1 : -1; th.dataset.dir = dir === 1 ? 'asc' : 'desc';
      [...body.rows].sort((a, b) => { const x = val(a.cells[i]), y = val(b.cells[i]); return (x > y ? 1 : x < y ? -1 : 0) * dir; }).forEach(r => body.appendChild(r));
    });
  });
});
// Saisonauswahl für Histogramme
document.querySelectorAll('select.hsel').forEach(sel => {
  const box = document.getElementById(sel.dataset.target);
  sel.addEventListener('change', () => box.querySelectorAll('.hgroup').forEach(g => g.hidden = g.dataset.i !== sel.value));
});
// Saisonprognose („Was wäre wenn“)
document.querySelectorAll('#prog').forEach(box => {
  const D = JSON.parse(box.querySelector('#prog-data').textContent);
  const name = {}; D.rows.forEach(r => name[r.k] = r.t);
  const opts = ['', '5:0', '4:1', '3:2', '2:3', '1:4', '0:5'];
  const list = box.querySelector('.pmatches');
  let day = null;
  D.open.forEach((m, i) => {
    if (m.d !== day) { day = m.d; const h = document.createElement('div'); h.className = 'daylabel muted small'; h.textContent = m.d + '. WK'; list.appendChild(h); }
    const row = document.createElement('div'); row.className = 'pm';
    row.innerHTML = `<span>${name[m.h] || m.h}</span><select data-i="${i}">${opts.map(o => `<option>${o}</option>`).join('')}</select><span>${name[m.a] || m.a}</span>`;
    list.appendChild(row);
  });
  // Reihenfolge wie order_table in build.py: Teampunkte, Einzelpunkte, direkter Vergleich (sonst bisherige Reihenfolge)
  const cmp = (x, y) => { for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return y[i] - x[i]; return 0; };
  const split = (keys, score) => {
    const out = [];
    [...keys].sort((x, y) => cmp(score(x), score(y))).forEach(k => {
      const g = out[out.length - 1];
      if (g && !cmp(score(g[0]), score(k))) g.push(k); else out.push([k]);
    });
    return out;
  };
  const direct = (keys, games) => {
    if (keys.length === 1) return keys;
    const d = {}; keys.forEach(k => d[k] = [0, 0]);
    games.forEach(([h, a, hp, ap]) => {
      if (!d[h] || !d[a]) return;
      const w = Math.sign(hp - ap);
      d[h][0] += w; d[h][1] += hp - ap; d[a][0] -= w; d[a][1] -= hp - ap;
    });
    const parts = split(keys, k => d[k]);
    return parts.length === 1 ? [...keys].sort((x, y) => base[x] - base[y]) : parts.flatMap(p => direct(p, games));
  };
  const base = {}; D.rows.forEach((r, i) => base[r.k] = i + 1);
  const calc = () => {
    const games = [...D.games], t = {}; D.rows.forEach(r => t[r.k] = {k: r.k, p: [...r.p], i: [...r.i]});
    box.querySelectorAll('select[data-i]').forEach(sel => {
      if (!sel.value) return;
      const m = D.open[+sel.dataset.i], [h, a] = sel.value.split(':').map(Number), H = t[m.h], A = t[m.a];
      if (!H || !A) return;
      games.push([m.h, m.a, h, a]);
      H.i[0] += h; H.i[1] += a; A.i[0] += a; A.i[1] += h;
      if (h > a) { H.p[0] += 2; A.p[1] += 2; } else { A.p[0] += 2; H.p[1] += 2; }
    });
    const rows = split(Object.keys(t), k => [t[k].p[0], -t[k].p[1], t[k].i[0] - t[k].i[1]]).flatMap(g => direct(g, games)).map(k => t[k]);
    box.querySelector('.ptable').innerHTML = rows.map((r, i) => {
      const d = base[r.k] - (i + 1);
      return `<tr><td class="num">${i + 1}</td><td>${name[r.k]}</td><td class="num">${r.i[0]}:${r.i[1]}</td><td class="num strong">${r.p[0]}:${r.p[1]}</td><td class="num ${d > 0 ? 'pos' : d < 0 ? 'neg' : 'muted'}">${d > 0 ? '+' + d : d < 0 ? d : '–'}</td></tr>`;
    }).join('');
  };
  box.addEventListener('change', calc);
  box.querySelector('[data-act="reset"]').addEventListener('click', () => { box.querySelectorAll('select[data-i]').forEach(s => s.value = ''); calc(); });
  // Automatische Prognose nur mit ?prognose in der Adresse
  if (/[?&]prognose\b/.test(location.search)) box.querySelectorAll('[data-act="tip"], .ptipnote, .pavg').forEach(el => el.hidden = false);
  box.querySelector('[data-act="tip"]').addEventListener('click', () => {
    box.querySelectorAll('select[data-i]').forEach(sel => {
      const m = D.open[+sel.dataset.i], ah = D.avg[m.h], aa = D.avg[m.a];
      if (ah == null || aa == null) return;
      const d = ah - aa, ad = Math.abs(d);
      const w = ad >= 20 ? 5 : ad >= 8 ? 4 : 3;
      sel.value = d >= 0 ? `${w}:${5 - w}` : `${5 - w}:${w}`;
    });
    calc();
  });
  calc();
});
// Sprung zu einem Wettkampf (#wk…): aufklappen und kurz hervorheben
const openAnchor = () => {
  const id = decodeURIComponent(location.hash.slice(1));
  if (!id) return;
  const el = document.getElementById(id);
  if (!el || !el.matches('details.match')) return;
  el.open = true;
  el.classList.remove('hl'); void el.offsetWidth; el.classList.add('hl');
  el.scrollIntoView({block: 'center'});
};
window.addEventListener('hashchange', openAnchor);
openAnchor();
// Sprachumschalter Deutsch/Englisch: übersetzt feste Texte im Browser, Namen bleiben unverändert
const I18N = [
  ['Zwei Teams oder zwei Schütz*innen gegenüberstellen: links und rechts suchen und auswählen.', 'Compare two teams or two shooters: search and select on the left and right.'],
  ['Alle Werte ohne Bundesliga-Finale, dort liegen nur einzelne Jahre vor.', 'All figures exclude the Bundesliga final, for which only some years are available.'],
  ['Team oder Name suchen', 'Search team or name'], ['Team suchen', 'Search team'], ['Schütz*in suchen', 'Search shooter'], ['Auswahl entfernen', 'Remove selection'],
  ['Jetzt auf der anderen Seite ein Team auswählen.', 'Now select a team on the other side.'], ['Jetzt auf der anderen Seite eine*n Schütz*in auswählen.', 'Now select a shooter on the other side.'],
  ['Die Daten konnten nicht geladen werden. Bitte Seite neu laden.', 'The data could not be loaded. Please reload the page.'],
  ['Die beiden Teams sind in dieser Auswahl noch nicht aufeinandergetroffen.', 'The two teams have not met in this selection.'],
  ['Die beiden sind in dieser Auswahl noch nicht gegeneinander angetreten.', 'The two have not competed against each other in this selection.'],
  ['Gegen diese Schütz*innen gab es die meisten Duelle.', 'Most duels were against these shooters.'], ['Gegen diese Teams gab es die meisten Begegnungen.', 'Most matches were against these teams.'],
  ['Zum Vergleichen antippen.', 'Tap to compare.'], ['Häufigste Gegner*innen', 'Most frequent opponents'], ['Häufigste Gegner', 'Most frequent opponents'],
  ['Der bessere Wert ist hervorgehoben.', 'The better value is highlighted.'], ['Statistik im Vergleich', 'Statistics compared'],
  ['Beste Platzierung 1. BL', 'Best placing 1st BL'],  ['Herkunft', 'Origin'], ['Alle Länder mit Namen', 'All countries with names'], ['Land antippen für die Anzahl.', 'Tap a country for the count.'], ['Ohne Angabe', 'Not specified'], ['Auf der Karte zu klein', 'Too small for the map'], ['Länder', 'countries'], ['Land', 'Country'],
  ['Teamtreue', 'Club loyalty'], ['Meiste Saisons für denselben Verein.', 'Most seasons for the same club.'], ['am Stück', 'in a row'], ['Konstanz', 'Consistency'], ['Geringste Streuung der Einzelergebnisse (Standardabweichung in Ringen)', 'Lowest spread of individual results (standard deviation in rings)'], ['heute', 'today'],
  ['Finalteilnahmen seit', 'Final appearances since'], ['Finalteilnahme', 'final appearance'],
  ['Hinweis:', 'Note:'], ['fehlen die Ergebnisse noch. Sie werden ergänzt, sobald die Daten vorliegen.', 'results are still missing. They will be added once the data is available.'], ['Für die Finals', 'For the finals'],
  ['Bundesliga-Finale', 'Bundesliga final'], ['Deutscher Meister', 'German champion'], ['Deutsche Meistertitel', 'German titles'], ['Finalteilnahmen', 'Final appearances'], ['Beste Platzierung', 'Best placing'], ['Antritte im Finale', 'Appearances in finals'], ['Schnitt im Finale', 'Average in finals'], ['Bestes Finalergebnis', 'Best final result'], ['Viertelfinale', 'Quarter-final'], ['Halbfinale', 'Semi-final'], ['Bronzefinale', 'Bronze final'], ['Finale', 'Final'],
  ['Rückblick Wettkampfwochenende', 'Competition weekend review'],
  ['Zum ganzen Rückblick mit Überraschungen, Stechen und allen Bestleistungen', 'Full review with upsets, shoot-offs and all personal bests'],
  ['Tabelle nach dem Wochenende', 'Table after the weekend'], ['Veränderung gegenüber dem Stand vor dem Wochenende', 'Change compared to before the weekend'],
  ['Bester Schnitt des Wochenendes', 'Best average of the weekend'],
  ['Mindestens 2 Antritte, alle Ligen.', 'At least 2 appearances, all leagues.'],
  ['An diesem Wochenende hatte niemand 2 Antritte.', 'Nobody had 2 appearances this weekend.'],
  ['Top-Einzelergebnisse', 'Top individual results'],
  ['Größte Überraschungen', 'Biggest upsets'],
  ['Teams: Sieg gegen ein Team, das vor dem Wettkampf mindestens 3 Plätze besser stand.', 'Teams: win against a team ranked at least 3 places higher before the match.'],
  ['Sieg mit dem größten Rückstand im ewigen Schnitt der', 'Wins with the largest career-average deficit in the'], ['vor dem Duell (beide mindestens 5 Antritte dort).', 'before the duel (both at least 5 appearances there).'],
  ['Keine Überraschungen, die Favorit*innen haben gewonnen.', 'No upsets, the favourites won.'],
  ['Neue persönliche Bestleistungen', 'New personal bests'],
  ['Besser als jedes frühere Ergebnis, mindestens 5 Antritte zuvor.', 'Better than every earlier result, at least 5 previous appearances.'],
  ['Kein Duell ging ins Stechen.', 'No duel went to a shoot-off.'],
  ['Erster Bundesliga-Antritt', 'Bundesliga debut'],
  ['Ohne Datum in den Daten und deshalb hier nicht enthalten', 'No date in the data, therefore not included'],
  ['Tabellenplatz nach jedem Wettkampftag', 'Table position after each matchday'],
  ['Linie oder Punkt antippen für Details', 'Tap a line or point for details'],
  ['Saisonverlauf', 'Season progression'],
  ['Name oder Verein suchen', 'Search name or club'],
  ['Wettkampfwochenende wählen', 'Choose competition weekend'],
  ['Vorheriges Wettkampfwochenende', 'Previous competition weekend'], ['Nächstes Wettkampfwochenende', 'Next competition weekend'],
  ['← zurück', '← back'], ['weiter →', 'next →'],
  ['Topergebnis', 'Top result'], ['Rückblick', 'Review'], ['Keine.', 'None.'],
  ['Freitag', 'Friday'], ['Samstag', 'Saturday'], ['Sonntag', 'Sunday'], ['Montag', 'Monday'], ['Dienstag', 'Tuesday'], ['Mittwoch', 'Wednesday'], ['Donnerstag', 'Thursday'],
  ['Duelle, Ø', 'duels, Ø'], ['Ringe.', 'rings.'], ['früher', 'formerly'], ['Platz', 'Place'],
  ['gegen Ausrichter', 'vs. host'], ['gegen andere Gäste', 'vs. other guests'],
  ['nur 1. BL', '1st BL only'], ['nur 2. BL', '2nd BL only'],
  // ganze Sätze und lange Wendungen zuerst
  ['Tabellen, Ergebnisse und Statistiken der DSB-Bundesliga.', 'Tables, results and statistics of the DSB Bundesliga.'],
  ['Ausgetragen bis einschließlich', 'Completed up to and including'],
  ['Begegnung anklicken für Vorschau, direkten Vergleich und Bilanz der Schütz*innen.', 'Click a match for a preview, head-to-head record and shooter records.'],
  ['Bester Schnitt aus den letzten 3 Antritten dieser Saison.', 'Best average over the last 3 appearances this season.'],
  ['Bester Schnitt aus den letzten 3 Antritten, alle Ligen.', 'Best average over the last 3 appearances, all leagues.'],
  ['Was wäre wenn? Ergebnisse der offenen Begegnungen auswählen, die Tabelle rechnet sofort mit. Bei Gleichstand der Punkte entscheiden die Einzelpunkte, danach der direkte Vergleich.', 'What if? Pick results for the open matches and the table updates instantly. Ties on points are decided by individual points, then by the head-to-head result.'],
  ['„Prognose eintragen“ setzt für jede Begegnung einen Tipp nach dem Ø Teamergebnis der Saison: Der höhere Schnitt gewinnt, unter 8 Ringen Abstand 3:2, ab 8 Ringen 4:1, ab 20 Ringen 5:0.', '“Fill in forecast” sets a pick for every match from the season’s average team score: the higher average wins, 3:2 below 8 rings difference, 4:1 from 8 rings, 5:0 from 20 rings.'],
  ['(Grundlage der Prognose)', '(basis of the forecast)'],
  ['Teamergebnisse, in denen ein Einzelergebnis unter', 'Team scores that include an individual score below'],
  ['Ringen steckt (Abbruch oder Nichtantritt), zählen nicht.', 'rings (retirement or no-show) are not counted.'],
  [', nicht gezählt, weil', ', not counted because'],
  ['das Teamergebnis unter', 'the team score is below'],
  ['Ringe hat', 'rings'],
  ['Die beiden Teams sind seit 2010/11 noch nicht aufeinandergetroffen.', 'The two teams have not met since 2010/11.'],
  ['Alle Einzelduelle zwischen Schütz*innen beider Kader seit 2010/11, auch für frühere Vereine.', 'All individual duels between shooters of both squads since 2010/11, including for former clubs.'],
  ['Direkte Duelle zwischen den aktuellen Schütz*innen', 'Head-to-head duels between current shooters'],
  ['Vergangene Duelle im direkten Vergleich', 'Past head-to-head duels'],
  ['Direkter Vergleich seit 2010/11', 'Head-to-head since 2010/11'],
  ['Noch kein Einzelduell gegen', 'No individual duel yet against'],
  ['Keine Schütz*innen in dieser Saison.', 'No shooters this season.'],
  ['Keine Einzelergebnisse im Archiv.', 'No individual scores in the archive.'],
  ['Durchschnitt pro Einzelergebnis in der 1. Bundesliga. 2020/21 fiel aus.', 'Average per individual score in the 1st Bundesliga. 2020/21 was cancelled.'],
  ['„Meister“ = Tabellenerster nach der Vorrunde (das Bundesligafinale ist nicht enthalten). Bei der laufenden Saison steht der aktuelle Tabellenerste, kursiv und grau hinterlegt.', '“Champion” = table leader after the regular season (the Bundesliga final is not included). For the current season the current leader is shown in italics on grey.'],
  ['Summe der Team- und Einzelpunkte seit', 'Sum of team and individual points since'],
  [', seitdem es 12 Teams gibt. „Erster“ = Platz 1 nach der Vorrunde (abgeschlossene Saisons).', ', since the league has had 12 teams. “First” = 1st place after the regular season (completed seasons).'],
  ['Einzelduelle am Stück gewonnen, auch über Saisons hinweg.', 'Individual duels won in a row, also across seasons.'],
  ['Einzelduelle bzw. Wettkämpfe am Stück gewonnen, auch über Saisons hinweg. Serie = Siege am Stück, Saisons = von bis (genaue Wettkämpfe im Tooltip).', 'Individual duels or matches won in a row, also across seasons. Streak = wins in a row, Seasons = from–to (exact matches in the tooltip).'],
  ['Antr. = Antritte, Ø = Schnitt.', 'App. = appearances, Ø = average.'],
  ['Summe der Punkte seit', 'Sum of points since'],
  ['S = Saisons, TP = Teampunkte, EP = Einzelpunkte, ★ = Platz 1 nach der Vorrunde (abgeschlossene Saisons).', 'S = seasons, TP = team points, EP = individual points, ★ = 1st place after the regular season (completed seasons).'],
  ['Antr.', 'App.'], ['Serie', 'Streak'],
  ['Meiste Siege in knappen Duellen (höchstens 2 Ringe Unterschied), bei Gleichstand die bessere Quote', 'Most wins in close duels (2 rings or less apart), ties broken by win rate'],
  ['Meiste gewonnene Stechen, bei Gleichstand die bessere Quote', 'Most shoot-offs won, ties broken by win rate'],
  ['Bilanz und Schnitt je Position, alle Saisons. Hervorgehoben: stärkste Position.', 'Record and average per position, all seasons. Highlighted: strongest position.'],
  ['Nicht enthalten, weil für diese Saisons keine Angabe zum Ausrichter vorliegt:', 'Not included because no host information is available for these seasons:'],
  ['Schütz*innen werden über den Namen zusammengeführt. Abweichende Schreibweisen im Archiv können zu getrennten Profilen führen.', 'Shooters are matched by name. Different spellings in the archive can lead to separate profiles.'],
  ['Saison davor / danach: Schnitt in der letzten Saison beim alten und in der ersten beim neuen Verein. Gesamt: alle Antritte für den jeweiligen Verein.', 'Season before / after: average in the last season at the old club and the first at the new one. Total: all appearances for each club.'],
  ['Wer ist wohin gewechselt, und wie lief es beim neuen Verein? Verglichen wird zweifach: der Schnitt der letzten Saison beim alten Verein mit dem der ersten Saison beim neuen, und der Schnitt über alle Antritte für den alten mit dem für den neuen Verein.', 'Who moved where, and how did it go at the new club? Two comparisons: the average of the last season at the old club vs. the first season at the new one, and the average over all appearances for the old vs. the new club.'],
  ['Als Wechsel zählt nur, wer in zwei direkt aufeinanderfolgenden Saisons für verschiedene Vereine angetreten ist. Wer eine Saison pausiert hat, taucht hier nicht auf. Ausnahme: 2020/21 fiel wegen Corona aus, deshalb gilt 2019/20 → 2021/22 als aufeinanderfolgend. Wechsel zwischen Teams desselben Vereins (z. B. II → I) zählen nicht.', 'Only shooters who competed for different clubs in two directly consecutive seasons count as a transfer. Anyone who paused for a season is not listed. Exception: 2020/21 was cancelled due to Covid, so 2019/20 → 2021/22 counts as consecutive. Moves between teams of the same club (e.g. II → I) do not count.'],
  ['Die Liga-Auswahl zeigt alle Schütz*innen, die je in dieser Liga angetreten sind, mit Häkchen nur die der laufenden Saison.', 'The league filter shows all shooters who ever competed in that league; tick the box for the current season only.'],
  ['Die Liga-Auswahl zeigt alle Vereine, die je in dieser Liga angetreten sind, mit Häkchen nur die der laufenden Saison. Vereinsnamen werden über die Saisons hinweg zusammengeführt, wenn sie sich nur in der Schreibweise unterscheiden oder der Verein umbenannt wurde.', 'The league filter shows all clubs that ever competed in that league; tick the box for the current season only. Club names are merged across seasons when only the spelling differs or the club was renamed.'],
  ['Für diese Saison liegen keine Daten beider Gruppen vor.', 'No data for both groups this season.'],
  ['Inoffizielle Auswertung, Stand', 'Unofficial statistics, as of'],
  ['Schnitte ohne Ergebnisse unter', 'Averages exclude scores below'],
  ['Ringen (Abbruch/Nichtantritt).', 'rings (retirement/no-show).'],
  ['und DSB-Bundesliga-Archiv', 'and DSB Bundesliga archive'],
  ['im Vergleich zum ewigen Schnitt (blaue Linie), nach Saisons getrennt.', 'compared with the career average (blue line), split by season.'],
  ['Ergebnisse der letzten', 'Scores of the last'],
  ['Antritte (orange)', 'appearances (orange)'],
  ['Rekorde und ewige Bestenlisten', 'Records and all-time lists'],
  ['Ewige Tabelle 1. Bundesliga', 'All-time table 1st Bundesliga'],
  ['Bester ewiger Schnitt', 'Best career average'],
  ['Alle Schütz*innen des Vereins', 'All shooters of the club'],
  ['Gesamt alter / neuer Verein', 'Total old / new club'],
  ['Saison davor / danach', 'Season before / after'],
  ['Saisonbestleistungen Einzel', 'Season best individual scores'],
  ['Nord gegen Süd über die Jahre', 'North vs. South over the years'],
  ['Anstehende Wettkämpfe', 'Upcoming matchdays'],
  ['Frühere Begegnungen', 'Earlier matches'],
  ['Frühere Partien', 'Earlier matches'],
  ['Höchste Einzelergebnisse', 'Highest individual scores'],
  ['Höchste Teamergebnisse', 'Highest team scores'],
  ['Höchstes Teamergebnis', 'Highest team score'],
  ['Beste Einzelergebnisse', 'Best individual scores'],
  ['Beste Teamergebnisse', 'Best team scores'],
  ['Bestes Teamergebnis', 'Best team score'],
  ['Bestes Einzelergebnis', 'Best individual score'],
  ['Ø Teamergebnis pro Saison', 'Ø team score per season'],
  ['Ø Teamergebnis', 'Ø team score'],
  ['Längste Siegesserien', 'Longest winning streaks'],
  ['Längste Siegesserie', 'Longest winning streak'],
  ['Aktuelle Siegesserie', 'Current winning streak'],
  ['Bilanz nach Position', 'Record by position'],
  ['Schnitt pro Saison', 'Average per season'],
  ['Schnitt = Teamergebnis.', 'Average = team score.'],
  ['Knappe Duelle (höchstens 2 Ringe Unterschied)', 'Close duels (2 rings or less apart)'],
  ['Knappe Duelle', 'Close duels'],
  ['Ringe Unterschied', 'rings difference'],
  ['Stechkönig*innen', 'Shoot-off kings and queens'],
  ['Beste Siegquote', 'Best win rate'],
  ['Meiste Antritte', 'Most appearances'],
  ['Meiste Siege', 'Most wins'],
  ['Meiste', 'Most'],
  ['Heißeste Hand', 'Hottest hand'],
  ['Saisonprognose', 'Season forecast'],
  ['Prognose eintragen', 'Fill in forecast'],
  ['Zurücksetzen', 'Reset'],
  ['Heim und Auswärts', 'Home and away'],
  ['(Verein ist Ausrichter)', '(club is host)'],
  ['Vereinswechsel', 'Transfers'],
  ['Zu- und Abgänge', 'Arrivals and departures'],
  ['Zugänge', 'Arrivals'], ['Abgänge', 'Departures'],
  ['Ergebnisverteilung', 'Score distribution'],
  ['Als Tabelle', 'As table'],
  ['häufigster Bereich', 'most frequent range'],
  ['Platzierungen', 'Standings history'],
  ['Nervenstärke', 'Nerves'],
  ['Ewiger Schnitt', 'Career average'],
  ['Bestleistung', 'Personal best'],
  ['Siege:Niederlagen', 'Wins:Losses'],
  ['Siege am Stück', 'Wins in a row'],
  ['Siege in Folge', 'wins in a row'],
  ['ohne Niederlage', 'unbeaten'],
  ['Erster nach der Vorrunde', 'first after the regular season'],
  ['Saisons 1. BL', 'seasons 1st BL'],
  ['Erstes', 'First'],
  ['Zum Club', 'To Club'], ['Bestes', 'Best'], ['Anzahl', 'Count'], ['sortiert nach', 'sorted by'],
  ['Bester Schnitt', 'Best average'],
  ['Alle Duelle', 'All duels'],
  ['Alle Ergebnisse', 'All results'],
  ['Alle Saisons', 'All seasons'],
  ['Alle Ligen', 'All leagues'],
  ['nur aktuelle Saison', 'current season only'],
  ['Name oder Verein suchen', 'Search name or club'],
  ['Verein suchen', 'Search club'],
  ['Liga wählen', 'Choose league'],
  ['Saison wählen', 'Choose season'],
  ['Ausländerstatus laut Setzliste', 'Foreign player status per ranking list'],
  ['Die Serie ist noch nicht gerissen', 'The streak is still alive'],
  ['Veränderung gegenüber aktuellem Platz', 'Change from current position'],
  ['Zum Wettkampf', 'Go to match'],
  ['Zum Profil', 'Go to profile'],
  ['läuft noch', 'ongoing'], ['noch laufend', 'ongoing'], ['läuft', 'ongoing'],
  ['letzte Wettkämpfe', 'recent matches'],
  ['damals für', 'then for'],
  ['kein Duell', 'no duel'],
  ['Ungeschlagen', 'Unbeaten'],
  ['Mindestens', 'At least'], ['mindestens', 'at least'],
  ['Rekorde', 'Records'], ['Aktuelle Saison', 'Current season'], ['Aktuelle Liga', 'Current league'], ['Aktuell:', 'Current:'], ['Aktuell', 'Current'],
  ['Wechsel', 'Transfers'],
  ['Schütz*innen', 'Shooters'], ['Gegner*in', 'Opponent'], ['Gegner', 'Opponent'],
  ['Vereine', 'Clubs'], ['Verein', 'Club'],
  ['Meister Nord', 'Champion North'], ['Meister Süd', 'Champion South'],
  ['Schnitt Nord', 'Average North'], ['Schnitt Süd', 'Average South'],
  ['Nord gegen Süd', 'North vs. South'],
  ['Teampkt.', 'Team pts'], ['Einzelpkt.', 'Ind. pts'], ['Teampunkte', 'Team points'], ['Einzelpunkte', 'Individual points'],
  ['Wettkampftag', 'matchday'], ['Wettkämpfe', 'matches'], ['Wettkampf', 'matchday'],
  ['Begegnungen', 'matches'], ['Saisons', 'seasons'], ['Saison', 'season'],
  ['Antritte', 'appearances'], ['Antritt', 'appearance'],
  ['Ergebnisse', 'scores'], ['Ergebnis', 'score'],
  ['Setzliste', 'Ranking list'], ['Position', 'Position'], ['Pos.', 'Pos.'],
  ['Tabelle', 'Table'], ['Punkte', 'points'], ['Einzel', 'Ind.'], ['Platz', 'Place'], ['Pl.', 'Pl.'],
  ['Zeitraum', 'Period'], ['Bilanz', 'Record'], ['Schnitt', 'Average'], ['Median', 'Median'],
  ['Stechen', 'shoot-offs'], ['Siege', 'wins'], ['Erster', 'First'],
  ['Heim', 'Home'], ['Auswärts', 'Away'], ['Vorher', 'Before'], ['Danach', 'After'], ['Alt', 'Old'], ['Neu', 'New'],
  ['Von', 'From'], ['Nach', 'To'], ['Letzte 3', 'Last 3'], ['letzte 3', 'last 3'],
  ['Teams', 'Teams'], ['Liga:', 'League:'], ['Liga', 'League'], ['Ringe', 'rings'], ['Formkurve', 'Form'],
  ['Name', 'Name'], ['Gesamt', 'Total'], ['Statistik', 'Statistics'], ['Luftpistole', 'Air Pistol'],
  ['Daten:', 'Data:'], ['seit', 'since'], ['davon', 'of which'], ['im Archiv', 'in the archive'],
  ['in der 1. Bundesliga', 'in the 1st Bundesliga'],
  ['Nord', 'North'], ['Südwest', 'Southwest'], ['Süd', 'South'], ['Ost', 'East'], ['West', 'West'],
  ['WK gezählt', 'matches counted'], ['Nicht gezählt', 'Not counted'], ['WK mit Ergebnis unter', 'match(es) with a score below'],
  ['ohne', 'excluding'], ['gegen', 'vs.'], ['gg.', 'vs.'], ['bis', 'to'], ['und', 'and'], ['nur', 'only'],
  ['WK', 'MD'], ['S:N', 'W:L'], ['Best', 'Best'],
  ['Direkte Duelle', 'Head-to-head duels'], ['Direkter Vergleich', 'Head-to-head'], ['Vergleich', 'Compare'], ['Siegquote', 'Win rate'], ['Links', 'Left'], ['Rechts', 'Right'], ['zuletzt', 'most recently'], ['Unentschieden', 'draws'], ['Duelle', 'duels'], ['Duell', 'duel'],
];
const L_ = 'A-Za-zÄÖÜäöüß';
const I18N_RE = I18N.map(([de, en]) => {
  const esc = de.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pre = new RegExp('^[' + L_ + ']').test(de) ? '(^|[^' + L_ + '])' : '()';
  const post = new RegExp('[' + L_ + ']$').test(de) ? '(?![' + L_ + '])' : '';
  return [new RegExp(pre + esc + post, 'g'), en];
});
const trText = t => I18N_RE.reduce((out, [re, en]) => out.replace(re, (m, p, off) => {
  const lead = !out.slice(0, off + p.length).trim();
  return p + (lead && /^[a-z]/.test(en) && /^[A-ZÄÖÜ]/.test(m.slice(p.length)) ? en[0].toUpperCase() + en.slice(1) : en);
}), t);
const SKIP = el => el.closest('a[href*="schuetze/"], a[href*="verein/"], script, style, .pm span, .ptable td:nth-child(2), .team') || (el.closest('h1') && /\/(schuetze|verein)\//.test(location.pathname));
const ORIG = new WeakMap();
const applyLang = lang => {
  document.documentElement.lang = lang;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walker.nextNode())) {
    if (!n.nodeValue.trim() || SKIP(n.parentElement)) continue;
    if (!ORIG.has(n)) ORIG.set(n, n.nodeValue);
    n.nodeValue = lang === 'en' ? trText(ORIG.get(n)) : ORIG.get(n);
  }
  document.querySelectorAll('[title], [placeholder], [aria-label], [data-tip]').forEach(el => {
    if (SKIP(el) && !el.matches('a.rl')) return;
    ['title', 'placeholder', 'aria-label', 'data-tip'].forEach(a => {
      if (!el.hasAttribute(a)) return;
      const k = 'orig' + a.replace(/-/g, '');
      if (!(k in el.dataset)) el.dataset[k] = el.getAttribute(a);
      el.setAttribute(a, lang === 'en' ? trText(el.dataset[k]) : el.dataset[k]);
    });
  });
  const b = document.querySelector('.langbtn');
  if (b) { b.textContent = lang === 'en' ? 'Deutsch' : 'English'; b.title = lang === 'en' ? 'Auf Deutsch anzeigen' : 'Show in English'; }
};
const langBtn = document.querySelector('.langbtn');
let LANG = localStorage.getItem('lang') || 'de';
if (langBtn) langBtn.addEventListener('click', () => { LANG = LANG === 'en' ? 'de' : 'en'; localStorage.setItem('lang', LANG); applyLang(LANG); });
if (LANG === 'en') applyLang('en');
// Prognose-Tabelle wird neu gezeichnet: danach erneut übersetzen
document.addEventListener('change', () => { if (LANG === 'en') setTimeout(() => applyLang('en'), 0); });
// Gekürzte Spaltennamen: voller Text beim Drüberfahren
document.querySelectorAll('table.data th').forEach(th => { if (!th.title && th.textContent.trim()) th.title = th.textContent.trim(); });
// Umschalter Gesamt / nur 1. BL / nur 2. BL (Profile und Vereine)
document.querySelectorAll('.tsel').forEach(g => g.addEventListener('click', e => {
  const b = e.target.closest('button[data-v]'); if (!b) return;
  g.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('.tview').forEach(v => v.hidden = v.dataset.v !== b.dataset.v);
  document.querySelectorAll('.tonly').forEach(v => v.hidden = !v.dataset.vs.split(' ').includes(b.dataset.v));
  document.querySelector('main').classList.toggle('finmode', b.dataset.v === 'fin');
}));

// Rückblick: Auswahl des Wettkampfwochenendes
document.querySelectorAll('select.rbsel').forEach(sel => sel.addEventListener('change', () => { location.href = sel.value; }));
// Saisonverlauf: Linie antippen hebt sie hervor (Mobilgeräte ohne Hover)
document.querySelectorAll('svg.bump').forEach(svg => svg.addEventListener('click', e => {
  const g = e.target.closest('g.bl'); if (!g) return;
  const on = !g.classList.contains('pick');
  svg.querySelectorAll('g.bl').forEach(x => x.classList.remove('pick'));
  if (on) { g.classList.add('pick'); g.parentNode.appendChild(g); }
  svg.classList.toggle('picking', on);
}));
// Suche mit Autovervollständigung (Personen und Vereine)
// opts.filter(eintrag) schränkt die Treffer ein, opts.pick(eintrag) ersetzt das Öffnen der Seite
const setupSearch = (box, opts = {}) => {
  const inp = box.querySelector('input'), list = box.querySelector('.gs-list'), base = inp.dataset.base;
  let loaded = false, sel = -1, hits = [];
  const load = () => { if (loaded) return; loaded = true; const sc = document.createElement('script'); sc.src = base + 'search.js'; sc.onload = () => run(); document.head.appendChild(sc); };
  const norm = s => s.toLowerCase().replace(/ß/g, 'ss').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9 ]/g, ' ');
  const alt = s => s.replace(/ae/g, 'a').replace(/oe/g, 'o').replace(/ue/g, 'u');
  const esc = s => s.replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const show = () => {
    list.innerHTML = hits.map((h, i) => `<li${i === sel ? ' class="on"' : ''}><a href="${base}${h[1]}"><span class="gs-n">${esc(h[0])}</span><span class="gs-s">${h[2] ? '<i>Verein</i> ' : ''}${esc(h[3])}</span></a></li>`).join('')
      || (inp.value.trim() ? '<li class="gs-none">Nichts gefunden</li>' : '');
    list.hidden = !list.innerHTML;
    if (LANG === 'en') applyLang('en');
  };
  const run = () => {
    if (!window.SEARCH) return;
    const toks = norm(inp.value).split(' ').filter(Boolean);
    if (!toks.length) { hits = []; sel = -1; show(); return; }
    const res = [];
    for (const it of window.SEARCH) {
      if (opts.filter && !opts.filter(it)) continue;
      if (!it._w) { it._w = it[4].split(' ').filter(Boolean); it._a = it._w.map(alt); }
      let ok = true, exact = 0;
      for (const t of toks) {
        const ta = alt(t);
        const i = it._w.findIndex(w => w.startsWith(t)), j = it._a.findIndex(w => w.startsWith(ta));
        if (i < 0 && j < 0) { ok = false; break; }
        if (it._w[i] === t) exact++;
      }
      if (ok) res.push([exact, it]);
    }
    res.sort((a, b) => b[0] - a[0] || b[1][5] - a[1][5]);
    hits = res.slice(0, 10).map(r => r[1]); sel = hits.length ? 0 : -1; show();
  };
  const choose = it => { hits = []; sel = -1; inp.value = ''; show(); opts.pick(it); };
  if (opts.pick) list.addEventListener('click', e => {
    const li = e.target.closest('li'), i = [...list.children].indexOf(li);
    if (!hits[i] || e.ctrlKey || e.metaKey) return;
    e.preventDefault(); e.stopPropagation(); choose(hits[i]);
  });
  inp.addEventListener('focus', load);
  inp.addEventListener('input', () => { load(); run(); });
  inp.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (hits.length) { sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length; show(); } }
    else if (e.key === 'Enter' && hits[sel]) { if (opts.pick) { e.preventDefault(); choose(hits[sel]); } else location.href = base + hits[sel][1]; }
    else if (e.key === 'Escape') { list.hidden = true; inp.blur(); }
  });
  document.addEventListener('click', e => { if (!box.contains(e.target)) list.hidden = true; });
  inp.addEventListener('focus', () => { if (hits.length) list.hidden = false; });
};
document.querySelectorAll('.gsearch:not(.cmp-s)').forEach(box => setupSearch(box));
// Vergleichsseite: links und rechts je ein Team oder je eine Person. Auswahl steht in der Adresse (#verein/a/b).
document.querySelectorAll('#cmp').forEach(root => {
  const base = root.dataset.base, out = root.querySelector('.cmp-out'), hint = root.querySelector('.cmp-hint');
  const sides = {}; root.querySelectorAll('.cmp-side').forEach(el => sides[el.dataset.side] = el);
  const pick = {a: null, b: null};  // je "verein/<key>" oder "schuetze/<key>"
  const other = s => s === 'a' ? 'b' : 'a', kindOf = ref => ref.split('/')[0];
  const refOf = it => it[1].replace(/\.html$/, '');
  let view = 'all', run = 0;
  const esc = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const num = (v, nd) => v == null ? '–' : v.toLocaleString('de-DE', {minimumFractionDigits: nd, maximumFractionDigits: nd});
  const sf = s => s.slice(0, 4) + '/' + s.slice(5);
  const loads = {};
  const load = ref => loads[ref] = loads[ref] || new Promise((ok, no) => {
    const sc = document.createElement('script');
    sc.src = `${base}vergleich/${ref}.js`;
    sc.onload = () => window.CMP && window.CMP[ref] ? ok(window.CMP[ref]) : no(new Error(ref));
    sc.onerror = () => { delete loads[ref]; no(new Error(ref)); };
    document.head.appendChild(sc);
  });
  const viewOf = (d, id) => d.views[id] === 'all' ? d.views.all : d.views[id];
  const link = (ref, name) => `<a href="${base}${ref}.html">${esc(name)}</a>`;

  const statRows = (kind, x, y) => {
    const pct = v => v.n ? 100 * v.w / v.n : null, rate = r => r && r[1] ? 100 * r[0] / r[1] : null;
    const bil = v => `${v.w}:${v.n - v.w}`, rec = r => r[1] ? `${r[0]}:${r[1] - r[0]} (${num(rate(r), 0)}&nbsp;%)` : '–';
    const pc = v => v == null ? '–' : num(v, 0) + '&nbsp;%', int = v => v == null ? '–' : String(v);
    // [Beschriftung, Wert zum Vergleichen (null = nicht werten), Anzeige, kleiner ist besser]
    const f = kind === 'schuetze' ? [
      ['Ewiger Schnitt', v => v.avg, v => num(v.avg, 2)], ['Bestleistung', v => v.best, v => int(v.best)],
      ['Antritte', null, v => v.n], ['Siege:Niederlagen', null, bil], ['Siegquote', pct, v => pc(pct(v))],
      ['Längste Siegesserie', v => v.streak, v => v.streak], ['Aktuelle Siegesserie', v => v.cur, v => int(v.cur)],
      ['Ergebnisse 380+', v => v.n380, v => v.n380], ['Ergebnisse 390+', v => v.n390, v => v.n390],
      ['Stechen', v => rate(v.so), v => rec(v.so)], ['Knappe Duelle (≤ 2 Ringe)', v => rate(v.close), v => rec(v.close)],
      ['Saisons', null, v => Object.keys(v.seasons).length],
    ] : [
      ['Ø Teamergebnis', v => v.avg, v => num(v.avg, 1)], ['Bestes Teamergebnis', v => v.best, v => int(v.best)],
      ['Wettkämpfe', null, v => v.n], ['Siege:Niederlagen', null, bil], ['Siegquote', pct, v => pc(pct(v))],
      ['Längste Siegesserie', v => v.streak, v => v.streak], ['Saisons', null, v => v.nseasons],
      ...(x.t1 == null || y.t1 == null ? [] : [['Saisons 1. BL', null, v => v.t1],
        ['Beste Platzierung 1. BL', v => v.top1, v => v.top1 == null ? '–' : v.top1 + '.', true],
        ['Finalteilnahmen', v => v.finals, v => v.finals], ['Deutsche Meistertitel', v => v.titles, v => v.titles]]),
    ];
    return f.map(([lab, val, txt, low]) => {
      const p = val && val(x), q = val && val(y), cmp = p == null || q == null ? 0 : (p - q) * (low ? -1 : 1);
      const cell = (v, on) => `<td>${on ? `<span class="bt">${txt(v)}</span>` : txt(v)}</td>`;
      return `<tr>${cell(x, cmp > 0)}<td>${lab}</td>${cell(y, cmp < 0)}</tr>`;
    }).join('');
  };

  const chart = (seasons, A, B, x, y, nd) => {
    const get = v => seasons.map(s => v.seasons[s] ? v.seasons[s].avg : null);
    const series = [[A.name, '--c-nord', get(x)], [B.name, '--c-sued', get(y)]];
    const vals = series.flatMap(s => s[2]).filter(v => v != null);
    if (seasons.length < 2 || !vals.length) return '';
    let lo = Math.min(...vals), hi = Math.max(...vals); const pad = Math.max(1, (hi - lo) * .15); lo -= pad; hi += pad;
    const W = 720, H = 260, L = 48, R = 16, T = 16, B_ = 34, w = W - L - R, h = H - T - B_;
    const px = i => (L + w * i / (seasons.length - 1)).toFixed(1), py = v => (T + h - (v - lo) / (hi - lo) * h).toFixed(1);
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find(s => (hi - lo) / s <= 6) || 1000;
    let g = '';
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) g += `<line class="grid" x1="${L}" x2="${W - R}" y1="${py(v)}" y2="${py(v)}"/><text class="axis" x="${L - 6}" y="${+py(v) + 4}" text-anchor="end">${v}</text>`;
    seasons.forEach((s, i) => { g += `<text class="axis" x="${px(i)}" y="${H - 10}" text-anchor="middle">${s.slice(2, 4)}/${s.slice(5)}</text>`; });
    for (const [, c, vs] of series) {
      let seg = [];
      const flush = () => { if (seg.length > 1) g += `<polyline fill="none" stroke="var(${c})" stroke-width="2" points="${seg.join(' ')}"/>`; seg = []; };
      vs.forEach((v, i) => v == null ? flush() : seg.push(px(i) + ',' + py(v))); flush();
    }
    for (const [name, c, vs] of series) vs.forEach((v, i) => {
      if (v != null) g += `<g data-tip="${esc(name)} · ${sf(seasons[i])}: ${num(v, nd)}"><circle cx="${px(i)}" cy="${py(v)}" r="12" fill="transparent"/><circle class="pt" cx="${px(i)}" cy="${py(v)}" r="4" fill="var(${c})" stroke="var(--surface)" stroke-width="2"/></g>`;
    });
    return `<div class="legend">${series.map(([n, c]) => `<span><i style="background:var(${c})"></i><span class="team">${esc(n)}</span></span>`).join('')}</div><svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Schnitt pro Saison">${g}</svg>`;
  };

  const seasonTable = (kind, seasons, x, y, head) => {
    const cell = (e, o) => {
      if (!e) return '<td class="muted">–</td>';
      const v = num(e.avg, kind === 'verein' ? 1 : 2), better = o && e.avg != null && o.avg != null && e.avg > o.avg;
      const sub = kind === 'verein' ? `Platz ${e.rank} · ${e.ln}` : `${e.n} ${e.n === 1 ? 'Antritt' : 'Antritte'} · ${e.w}:${e.n - e.w}`;
      return `<td>${better ? `<span class="bt">${v}</span>` : v}<br><span class="small muted">${sub}</span></td>`;
    };
    return `<table class="data cmpt">${head}<tbody>${[...seasons].reverse().map(s => `<tr>${cell(x.seasons[s], y.seasons[s])}<td>${sf(s)}</td>${cell(y.seasons[s], x.seasons[s])}</tr>`).join('')}</tbody></table>`;
  };

  const h2h = (kind, rows, head) => {
    const team = kind === 'verein';
    if (!rows.length) return `<p class="muted">${team ? 'Die beiden Teams sind in dieser Auswahl noch nicht aufeinandergetroffen.' : 'Die beiden sind in dieser Auswahl noch nicht gegeneinander angetreten.'}</p>`;
    const wa = r => team ? r.pa > r.pb : r.w, wb = r => team ? r.pb > r.pa : !r.w;
    const a = rows.filter(wa).length, b = rows.filter(wb).length, draw = rows.length - a - b;
    const mean = k => { const v = rows.map(r => r[k]).filter(n => n >= (team ? 1500 : 300)); return v.length ? v.reduce((s, n) => s + n, 0) / v.length : null; };
    const line = (lab, p, q, f) => `<tr><td>${p != null && q != null && p > q ? `<span class="bt">${f(p)}</span>` : f(p)}</td><td>${lab}</td><td>${p != null && q != null && q > p ? `<span class="bt">${f(q)}</span>` : f(q)}</td></tr>`;
    const max = k => Math.max(...rows.map(r => r[k] || 0)) || null, sum = k => rows.reduce((s, r) => s + r[k], 0), int = v => v == null ? '–' : v;
    const so = v => v == null ? '' : `<sup title="Stechen">${v}</sup>`;
    const list = rows.map(r => {
      const href = `${base}liga/${r.s}-${r.l}.html#${r.x}`, res = w => `<span class="res ${w ? 'w' : 'l'}">${w ? 'S' : 'N'}</span>`;
      const mid = `<a class="rl" href="${esc(href)}" title="Zum Wettkampf">${sf(r.s)}, ${r.d}. WK</a><br><span class="small">${r.ln}</span>`;
      return team
        ? `<tr><td><b>${r.pa}</b> ${res(wa(r))}<br><span class="small muted">${int(r.a)}</span></td><td>${mid}</td><td>${res(wb(r))} <b>${r.pb}</b><br><span class="small muted">${int(r.b)}</span></td></tr>`
        : `<tr><td><b>${int(r.a)}</b>${so(r.sa)} ${res(wa(r))}<br><span class="small muted team">${esc(r.ta)}</span></td><td>${mid}</td><td>${res(wb(r))} <b>${int(r.b)}</b>${so(r.sb)}<br><span class="small muted team">${esc(r.tb)}</span></td></tr>`;
    }).join('');
    return `<p class="cmp-big">${a}:${b}</p><p class="small muted" style="text-align:center">${rows.length} ${team ? (rows.length === 1 ? 'Begegnung' : 'Begegnungen') : (rows.length === 1 ? 'Duell' : 'Duelle')}${draw ? ` · ${draw} Unentschieden` : ''}</p>
<table class="data cmpt">${head}<tbody>${line('Siege', a, b, int)}${team ? line('Einzelpunkte', sum('pa'), sum('pb'), int) : ''}${line(team ? 'Ø Teamergebnis' : 'Schnitt', mean('a'), mean('b'), v => num(v, 1))}${line(team ? 'Bestes Teamergebnis' : 'Bestes Ergebnis', max('a'), max('b'), int)}</tbody></table>
<details class="sub"${rows.length <= 10 ? ' open' : ''}><summary>${team ? 'Alle Begegnungen' : 'Alle Duelle'} (${rows.length})</summary><table class="data cmpt"><tbody>${list}</tbody></table></details>`;
  };

  const renderResult = (A, B) => {
    const kind = kindOf(pick.a);
    const both = ['t1', 't2'].filter(t => A.views[t] && B.views[t]);
    // Umschalter nur, wenn eine Liga-Ansicht etwas anderes zeigt als Gesamt
    const ids = both.some(t => A.views[t] !== 'all' || B.views[t] !== 'all') ? ['all', ...both] : ['all'];
    if (!ids.includes(view)) view = 'all';
    const x = viewOf(A, view), y = viewOf(B, view);
    const seasons = [...new Set([...Object.keys(x.seasons), ...Object.keys(y.seasons)])].sort();
    const rows = (A.vs[pick.b.split('/')[1]] || []).filter(r => view === 'all' || 't' + r.t === view);
    const head = `<thead><tr><th>${link(pick.a, A.name)}</th><th></th><th>${link(pick.b, B.name)}</th></tr></thead>`;
    const team = kind === 'verein', title = team ? 'Ø Teamergebnis pro Saison' : 'Schnitt pro Saison';
    out.innerHTML = (ids.length > 1 ? `<div class="tsel cmp-view" role="group" aria-label="Liga">${ids.map(i => `<button type="button" data-id="${i}"${i === view ? ' class="on"' : ''}>${i === 'all' ? 'Gesamt' : `nur ${i[1]}. BL`}</button>`).join('')}</div>` : '')
      + `<div class="grid2"><section class="card"><h2>${team ? 'Direkter Vergleich seit 2010/11' : 'Direkte Duelle'}</h2>${h2h(kind, rows, head)}</section>`
      + `<section class="card"><h2>Statistik im Vergleich</h2><table class="data cmpt">${head}<tbody>${statRows(kind, x, y)}</tbody></table><p class="small muted">Der bessere Wert ist hervorgehoben.</p></section></div>`
      + `<section class="card"><h2>${title}</h2>${chart(seasons, A, B, x, y, team ? 1 : 2)}<details class="sub"><summary>Als Tabelle</summary>${seasonTable(kind, seasons, x, y, head)}</details></section>`;
  };

  // Nur eine Seite gewählt: häufigste Gegner*innen als Vorschläge, Antippen wählt sie für die andere Seite
  const suggest = (ref, d) => {
    const kind = kindOf(ref), team = kind === 'verein';
    if (!d.top.length) return '';
    return `<section class="card cmp-top"><h2>${team ? 'Häufigste Gegner' : 'Häufigste Gegner*innen'}</h2><p class="small muted">${team ? 'Gegen diese Teams gab es die meisten Begegnungen.' : 'Gegen diese Schütz*innen gab es die meisten Duelle.'} Zum Vergleichen antippen.</p>`
      + `<table class="data"><thead><tr><th>Name</th><th class="num">${team ? 'Begegnungen' : 'Duelle'}</th><th class="num">Bilanz</th></tr></thead><tbody>`
      + d.top.map(([k, name, n, w]) => `<tr data-ref="${kind}/${k}"><td><button type="button" class="team">${esc(name)}</button></td><td class="num">${n}</td><td class="num">${w}:${n - w}</td></tr>`).join('') + '</tbody></table></section>';
  };

  const update = async () => {
    const my = ++run;
    history.replaceState(null, '', pick.a || pick.b ? `#${kindOf(pick.a || pick.b)}/${pick.a ? pick.a.split('/')[1] : ''}/${pick.b ? pick.b.split('/')[1] : ''}` : location.pathname + location.search);
    let D;
    try { D = await Promise.all(['a', 'b'].map(s => pick[s] ? load(pick[s]) : null)); }
    catch (e) { if (my === run) { out.innerHTML = ''; hint.textContent = 'Die Daten konnten nicht geladen werden. Bitte Seite neu laden.'; if (LANG === 'en') applyLang('en'); } return; }
    if (my !== run) return;
    ['a', 'b'].forEach((s, i) => {
      const d = D[i], sel = sides[s].querySelector('.cmp-sel'), box = sides[s].querySelector('.gsearch'), inp = box.querySelector('input'), o = pick[other(s)];
      box.hidden = !!d; sel.hidden = !d;
      sel.innerHTML = d ? `<div><b>${link(pick[s], d.name)}</b><span class="small muted">${d.sub ? (d.active || kindOf(pick[s]) === 'verein' ? '' : 'zuletzt ') + `<span class="${kindOf(pick[s]) === 'verein' ? '' : 'team'}">${esc(d.sub)}</span>` : ''}</span></div><button type="button" class="cmp-x" title="Auswahl entfernen" aria-label="Auswahl entfernen">×</button>` : '';
      const text = !o ? 'Team oder Name suchen' : kindOf(o) === 'verein' ? 'Team suchen' : 'Schütz*in suchen';
      inp.placeholder = text; inp.setAttribute('aria-label', text);
      delete inp.dataset.origplaceholder; delete inp.dataset.origarialabel;
    });
    const one = pick.a || pick.b;
    hint.textContent = one && !(pick.a && pick.b) ? (kindOf(one) === 'verein' ? 'Jetzt auf der anderen Seite ein Team auswählen.' : 'Jetzt auf der anderen Seite eine*n Schütz*in auswählen.') : '';
    if (D[0] && D[1]) renderResult(D[0], D[1]); else out.innerHTML = one ? suggest(one, D[0] || D[1]) : '';
    if (LANG === 'en') applyLang('en');
  };

  const fromHash = () => {
    const m = decodeURIComponent(location.hash).match(/^#(verein|schuetze)\/([a-z0-9-]*)(?:\/([a-z0-9-]*))?$/);
    pick.a = m && m[2] ? `${m[1]}/${m[2]}` : null;
    pick.b = m && m[3] && m[3] !== m[2] ? `${m[1]}/${m[3]}` : null;
    view = 'all'; update();
  };
  ['a', 'b'].forEach(s => {
    setupSearch(sides[s].querySelector('.gsearch'), {
      filter: it => { const o = pick[other(s)]; return !o || (kindOf(refOf(it)) === kindOf(o) && refOf(it) !== o); },
      pick: it => {
        pick[s] = refOf(it); view = 'all';
        // Auf Touchgeräten nicht fokussieren, sonst verdeckt die Tastatur die Vorschläge
        update().then(() => { if (!pick[other(s)] && matchMedia('(hover: hover)').matches) sides[other(s)].querySelector('input').focus(); });
      },
    });
    sides[s].addEventListener('click', e => {
      if (!e.target.closest('.cmp-x')) return;
      pick[s] = null; view = 'all';
      update().then(() => sides[s].querySelector('input').focus());
    });
  });
  out.addEventListener('click', e => {
    const tr = e.target.closest('.cmp-top tr[data-ref]'); if (!tr) return;
    pick[pick.a ? 'b' : 'a'] = tr.dataset.ref; view = 'all'; update().then(() => window.scrollTo(0, 0));
  });
  out.addEventListener('click', e => { const b = e.target.closest('.cmp-view button'); if (b) { view = b.dataset.id; update(); } });
  window.addEventListener('hashchange', fromHash);
  fromHash();
});
