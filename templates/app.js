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
document.querySelectorAll('select.recsel').forEach(sel => {
  sel.addEventListener('change', () => document.querySelectorAll('.recset').forEach(g => g.hidden = g.dataset.id !== sel.value));
});
// Sortierbare Tabellen
const val = td => { const t = td.textContent.trim(); const m = t.replace(/\./g,'').replace(',', '.').match(/^-?\d+(\.\d+)?/); return m ? parseFloat(m[0]) : t.toLowerCase(); };
document.querySelectorAll('table.sortable').forEach(tbl => {
  tbl.querySelectorAll('th').forEach((th, i) => {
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
  const base = {}; D.rows.forEach((r, i) => base[r.k] = i + 1);
  const calc = () => {
    const t = {}; D.rows.forEach(r => t[r.k] = {k: r.k, p: [...r.p], i: [...r.i], r: r.r || 0});
    box.querySelectorAll('select[data-i]').forEach(sel => {
      if (!sel.value) return;
      const m = D.open[+sel.dataset.i], [h, a] = sel.value.split(':').map(Number), H = t[m.h], A = t[m.a];
      if (!H || !A) return;
      H.i[0] += h; H.i[1] += a; A.i[0] += a; A.i[1] += h;
      if (h > a) { H.p[0] += 2; A.p[1] += 2; } else { A.p[0] += 2; H.p[1] += 2; }
    });
    const rows = Object.values(t).sort((x, y) => (y.p[0] - x.p[0]) || (x.p[1] - y.p[1]) || ((y.i[0] - y.i[1]) - (x.i[0] - x.i[1])) || (y.r - x.r));
    box.querySelector('.ptable').innerHTML = rows.map((r, i) => {
      const d = base[r.k] - (i + 1);
      return `<tr><td class="num">${i + 1}</td><td>${name[r.k]}</td><td class="num">${r.i[0]}:${r.i[1]}</td><td class="num strong">${r.p[0]}:${r.p[1]}</td><td class="num ${d > 0 ? 'pos' : d < 0 ? 'neg' : 'muted'}">${d > 0 ? '+' + d : d < 0 ? d : '–'}</td></tr>`;
    }).join('');
  };
  box.addEventListener('change', calc);
  box.querySelector('[data-act="reset"]').addEventListener('click', () => { box.querySelectorAll('select[data-i]').forEach(s => s.value = ''); calc(); });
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
