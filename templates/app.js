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
  document.querySelectorAll(sel + ' tbody tr').forEach(r => {
    const set = ((cur ? r.dataset.lgcur : r.dataset.lg) || '').split(' ').filter(Boolean);
    let show = !q || r.textContent.toLowerCase().includes(q);
    if (show && lg) show = set.includes(lg);
    if (show && cur && !lg) show = set.length > 0;
    r.hidden = !show;
  });
};
document.querySelectorAll('input[data-filter]').forEach(inp => inp.addEventListener('input', () => applyFilter(inp.dataset.filter)));
document.querySelectorAll('select.lsel, input.lcur').forEach(el => el.addEventListener('change', () => applyFilter(el.dataset.target)));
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
