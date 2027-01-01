"""HTML report: CMHC MLI cash-cap screen (analysis/mli_screen.py).

One row per CMHC-eligible listing (5+ residential units). Click a row for the detail:
affordability by unit type, ad vs normalized NOI, the four loan limits and which one
binds, premium, debt service, and every assumed input. Three views: listings that fit
the cash cap (ranked by normalized cap rate, then max affordable price), listings that
fit at MLI Standard terms but whose affordability tier can't be verified, and all
screened listings.
"""
import json as _json
import tempfile
import webbrowser
from datetime import datetime


def _slim(r: dict) -> dict:
    """The JSON-safe subset of a screen result the page needs."""
    keys = ("address", "city", "province", "type", "status", "units", "asking", "flag",
            "cash_flag", "reason", "flags", "assumptions", "market", "affordability",
            "terms", "gross", "other_income", "vacancy", "egi", "expenses",
            "expense_lines", "noi", "cap_rate", "ad_noi", "ad_cap_rate", "loan",
            "cash_required", "max_price", "asking_fits", "cash_cap")
    return {k: r.get(k) for k in keys}


class MLIScreenReportGenerator:

    @staticmethod
    def page_data(screen: dict) -> dict:
        """The screened rows and the order of each view (indexes into ``rows``)."""
        results = [r for r in screen["results"]
                   if r.get("flag") not in ("NOT_ELIGIBLE",)]
        idx = {id(r): i for i, r in enumerate(results)}   # addresses can repeat
        return {
            "rows": [_slim(r) for r in results],
            "ranked": [idx[id(r)] for r in screen["ranked"] if id(r) in idx],
            "ranked_unv": [idx[id(r)] for r in screen["ranked_unverifiable"] if id(r) in idx],
            "counts": screen["counts"],
        }

    def render(self, screen: dict, income_meta: dict = None, cfg: dict = None) -> str:
        data = self.page_data(screen)
        data_json = _json.dumps(data, default=str).replace("</", "<\\/")
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        cfg = cfg or {}
        cash_cap = cfg.get("cash_cap", 0)
        if income_meta:
            income_note = (f"Median renter income: {income_meta.get('file')} · data year "
                           f"{income_meta.get('data_year') or 'not stated'} · imported "
                           f"{income_meta.get('imported_at')} · {income_meta.get('centres')} centres.")
        else:
            income_note = ("⚠ No CMHC median renter income data imported — every affordability "
                           "tier is UNVERIFIABLE and listings run at MLI Standard terms "
                           "(85% LTV, 40 yr). Import the XLSX from CMHC's MLI Select page with "
                           "scripts/import_median_renter_income.py to unlock Select tiers.")
        not_eligible = screen["counts"].get("NOT_ELIGIBLE", 0)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CMHC MLI Cash-Cap Screen</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet">
<style>
  :root {{ --ink:#0f0f0f; --paper:#f5f0e8; --cream:#ede8dc; --rule:#c8bfaa; --gold:#b8960c;
           --green:#2d6a4f; --red:#8b1a1a; --amber:#c17f24; --muted:#6b6355; --mono:'DM Mono', monospace; }}
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ background:var(--paper); color:var(--ink); font-family:'DM Sans',sans-serif; font-size:14px; line-height:1.5; }}
  header {{ background:var(--cream); border-bottom:3px double var(--rule); padding:2rem 2.5rem 1.5rem; }}
  header h1 {{ font-family:'DM Serif Display',serif; font-size:2.4rem; letter-spacing:-0.02em; line-height:1; }}
  header h1 em {{ font-style:italic; color:var(--gold); }}
  .header-meta {{ font-family:var(--mono); font-size:11px; color:var(--muted); margin-top:.4rem; letter-spacing:.08em; text-transform:uppercase; }}
  .note {{ font-family:var(--mono); font-size:11.5px; color:var(--muted); margin-top:.8rem; line-height:1.6; max-width:96ch; border-left:3px solid var(--gold); padding-left:.7rem; }}
  .note.warn {{ border-left-color:var(--red); color:var(--red); }}
  .tabs {{ display:flex; gap:.4rem; margin-top:1.2rem; flex-wrap:wrap; }}
  .tabs button {{ font-family:var(--mono); font-size:11px; text-transform:uppercase; letter-spacing:.07em; padding:.45rem 1rem; cursor:pointer; border:1px solid var(--rule); border-radius:2px; background:transparent; color:var(--muted); }}
  .tabs button.on {{ background:var(--ink); color:var(--paper); border-color:var(--ink); }}
  .page-wrap {{ max-width:1500px; margin:0 auto; padding:2rem 2.5rem; }}
  .count {{ font-family:var(--mono); font-size:11px; color:var(--muted); margin-bottom:.8rem; }}
  table {{ width:100%; border-collapse:collapse; background:var(--cream); font-size:13px; }}
  th, td {{ padding:.5rem .55rem; border-bottom:1px solid var(--rule); text-align:right; white-space:nowrap; vertical-align:middle; }}
  th {{ font-family:var(--mono); font-size:10px; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); }}
  th:first-child, td:first-child {{ text-align:left; white-space:normal; }}
  td.num {{ font-family:var(--mono); }}
  td.addr {{ font-weight:500; }}
  tr.row {{ cursor:pointer; }}
  tr.row:hover td {{ background:#fffdf5; }}
  .good {{ color:var(--green); }} .fair {{ color:var(--amber); }} .poor {{ color:var(--red); }}
  .flag {{ font-family:var(--mono); font-size:10px; padding:.1rem .4rem; border-radius:2px; border:1px solid currentColor; }}
  tr.detail td {{ background:var(--paper); text-align:left; white-space:normal; padding:1rem 1.2rem; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:1rem 2rem; }}
  .grid h4 {{ font-family:var(--mono); font-size:10px; text-transform:uppercase; letter-spacing:.08em; color:var(--muted); border-bottom:1px solid var(--rule); margin-bottom:.35rem; }}
  .kv {{ display:flex; justify-content:space-between; gap:1rem; font-size:12.5px; }}
  .kv span:last-child {{ font-family:var(--mono); text-align:right; }}
  .kv.bind span {{ font-weight:600; color:var(--ink); }}
  .tags {{ margin-top:.6rem; display:flex; gap:.35rem; flex-wrap:wrap; }}
  .tag {{ font-family:var(--mono); font-size:10px; background:var(--cream); border:1px solid var(--rule); padding:.05rem .4rem; border-radius:2px; }}
  .empty {{ text-align:center; color:var(--muted); padding:2rem; }}
</style>
</head>
<body>
<header>
  <h1>CMHC MLI <em>Cash-Cap Screen</em></h1>
  <div class="header-meta">Existing 5+ unit rentals · cash cap ${cash_cap:,.0f} · {stamp}</div>
  <div class="note">Max loan = the lowest of tier LTV × price, tier LTV × lending value (normalized NOI ÷ lending
  cap rate), the DCR limit, and the net-worth limit. The CMHC premium is added on top; debt service is on loan +
  premium. Cash required = price − loan + closing costs. Ranked by normalized cap rate, then max affordable price.
  {not_eligible} listings under 5 units or not CMHC-eligible are left out. Click a row for detail and every assumed input.</div>
  <div class="note{'' if income_meta else ' warn'}">{income_note}</div>
  <div class="tabs" id="tabs">
    <button data-v="ranked" class="on">Fits cash cap</button>
    <button data-v="ranked_unv">Fits at MLI Standard (tier unverifiable)</button>
    <button data-v="all">All screened</button>
  </div>
</header>
<div class="page-wrap">
  <div class="count" id="count"></div>
  <table>
    <thead><tr>
      <th>Address</th><th>City</th><th>Units</th><th>Asking</th><th>Tier</th><th>% Afford.</th>
      <th>Ad cap</th><th>Norm. cap</th><th>Norm. NOI</th><th>Binds</th><th>Eff. LTV</th>
      <th>Total loan</th><th>DCR</th><th>Cash @ asking</th><th>Max price</th><th>Flag</th>
    </tr></thead>
    <tbody id="tbody"></tbody>
  </table>
</div>
<script>
const D = {data_json};
const BIND = {{ltv_price:'LTV × price', ltv_lending_value:'LTV × lending value', dcr:'DCR', net_worth:'Net worth'}};
let view = 'ranked', open = null;
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}})[c]);
const $ = n => (n == null || isNaN(n)) ? '\\u2014' : (n < 0 ? '-$' : '$') + Math.abs(Math.round(n)).toLocaleString('en-CA');
const pct = (n, d=1) => (n == null || isNaN(n)) ? '\\u2014' : n.toFixed(d) + '%';
const flagCls = f => f === 'FITS_CASH_CAP' ? 'good' : f === 'UNVERIFIABLE' ? 'fair' : 'poor';
function rowsFor(v) {{
  if (v === 'ranked') return D.ranked.map(i => D.rows[i]);
  if (v === 'ranked_unv') return D.ranked_unv.map(i => D.rows[i]);
  return D.rows.slice().sort((a, b) => (b.cap_rate || -1e9) - (a.cap_rate || -1e9));
}}
function kv(k, v, cls='') {{ return `<div class="kv ${{cls}}"><span>${{esc(k)}}</span><span>${{v}}</span></div>`; }}
function fmtAssume(a) {{
  let v = a.value;
  if (typeof v === 'number') v = v < 1 ? (v * 100).toFixed(2).replace(/\\.?0+$/, '') + '%' : $(v);
  return kv(a.name, esc(v) + (a.note ? ` <span style="color:var(--muted)">· ${{esc(a.note)}}</span>` : ''));
}}
function detail(r) {{
  if (!r.loan) return `<div>${{esc(r.reason || r.flag)}}</div>`;
  const a = r.affordability || {{}}, L = r.loan, m = r.market;
  let aff = m ? kv('Market', esc(m.centre) + ' · ' + esc(m.level) + ' · ' + esc(m.data_year || '?'))
              : kv('Market', 'no income data');
  aff += kv('Affordable rent ≤', a.threshold ? $(a.threshold) + '/mo' : '\\u2014');
  (a.by_type || []).forEach(u => aff += kv(`${{u.label}} × ${{u.count}}`,
      `${{$(u.monthly)}}/mo <span class="${{u.affordable ? 'good' : 'poor'}}">${{u.affordable ? 'affordable' : 'over'}}</span>`));
  aff += kv('Units at/below', a.affordable_units != null ? `${{a.affordable_units}} of ${{a.units}} (${{pct(a.affordable_share * 100, 0)}})` : '\\u2014');
  aff += kv('Tier', esc(r.terms.tier) + ` · ${{(r.terms.max_ltv*100).toFixed(0)}}% / ${{r.terms.amort_years}} yr`);
  if (a.both_ways) {{
    const w = a.both_ways;
    aff += kv('Vacant counted affordable', `${{w.vacant_affordable.affordable_units}} units · ${{w.vacant_affordable.points ?? 'Standard'}} pts`);
    aff += kv('Vacant not affordable', `${{w.vacant_not_affordable.affordable_units}} units · ${{w.vacant_not_affordable.points ?? 'Standard'}} pts`);
  }}
  if (!a.verifiable) aff += kv('Unverifiable', esc(a.reason));
  let noi = kv('Gross income', $(r.gross)) + kv('Vacancy', '−' + $(r.vacancy)) + kv('EGI', $(r.egi));
  Object.entries(r.expense_lines || {{}}).forEach(([k, v]) => noi += kv(k, '−' + $(v)));
  noi += kv('Normalized NOI', $(r.noi)) + kv('Normalized cap rate', pct(r.cap_rate, 2));
  noi += kv('Ad NOI / cap', r.ad_noi ? $(r.ad_noi) + ' · ' + pct(r.ad_cap_rate, 2) : 'not stated in ad');
  let loan = '';
  Object.entries(L.limits).forEach(([k, v]) => loan += kv(BIND[k], $(v), k === L.binding ? 'bind' : ''));
  loan += kv('Binding limit', BIND[L.binding]) + kv('Lending value', $(L.lending_value));
  loan += kv('Base loan', $(L.base_loan)) + kv('Effective LTV', pct(L.effective_ltv * 100));
  loan += kv('Premium', pct(L.premium_rate * 100, 2) + ' · ' + $(L.premium));
  loan += kv('Total loan', $(L.total_loan)) + kv('Annual debt service', $(L.annual_debt_service));
  loan += kv('DCR', L.dcr ? L.dcr.toFixed(2) : '\\u2014');
  let cash = kv('Cash @ asking', $(r.cash_required)) + kv('Cash cap', $(r.cash_cap));
  cash += kv('Asking price', `${{$(r.asking)}} <span class="${{r.asking_fits ? 'good' : 'poor'}}">${{r.asking_fits ? 'affordable' : 'not affordable'}}</span>`);
  cash += kv('Max affordable price', $(r.max_price));
  const asm = (r.assumptions || []).map(fmtAssume).join('');
  const tags = (r.flags || []).map(f => `<span class="tag">${{esc(f)}}</span>`).join('');
  return `<div class="grid"><div><h4>A · Affordability</h4>${{aff}}</div><div><h4>B · Normalized NOI</h4>${{noi}}</div>
    <div><h4>C · Loan</h4>${{loan}}</div><div><h4>D · Cash</h4>${{cash}}</div><div><h4>Assumed inputs</h4>${{asm}}</div></div>
    <div class="tags">${{tags}}</div>`;
}}
function render() {{
  const rows = rowsFor(view);
  document.getElementById('tbody').innerHTML = rows.length ? rows.map((r, i) => {{
    const a = r.affordability || {{}}, L = r.loan || {{}};
    const tr = `<tr class="row" data-i="${{i}}">
      <td class="addr">${{esc(r.address)}}</td><td>${{esc(r.city)}}</td><td class="num">${{r.units ?? ''}}</td>
      <td class="num">${{$(r.asking)}}</td><td>${{esc(r.terms ? r.terms.tier : '\\u2014')}}</td>
      <td class="num">${{a.affordable_share != null ? pct(a.affordable_share * 100, 0) : '\\u2014'}}</td>
      <td class="num">${{r.ad_cap_rate != null ? pct(r.ad_cap_rate, 2) : '\\u2014'}}</td>
      <td class="num">${{pct(r.cap_rate, 2)}}</td><td class="num">${{$(r.noi)}}</td>
      <td>${{L.binding ? BIND[L.binding] : '\\u2014'}}</td>
      <td class="num">${{L.effective_ltv != null ? pct(L.effective_ltv * 100) : '\\u2014'}}</td>
      <td class="num">${{$(L.total_loan)}}</td><td class="num">${{L.dcr ? L.dcr.toFixed(2) : '\\u2014'}}</td>
      <td class="num ${{r.asking_fits ? 'good' : 'poor'}}">${{$(r.cash_required)}}</td>
      <td class="num">${{$(r.max_price)}}</td>
      <td><span class="flag ${{flagCls(r.flag)}}">${{esc(r.flag)}}</span></td></tr>`;
    return tr + (open === i ? `<tr class="detail"><td colspan="16">${{detail(r)}}</td></tr>` : '');
  }}).join('') : '<tr><td colspan="16" class="empty">No listings in this view.</td></tr>';
  document.querySelectorAll('tr.row').forEach(t => t.onclick = () => {{
    const i = +t.dataset.i; open = open === i ? null : i; render(); }});
  const c = Object.entries(D.counts).map(([k, v]) => `${{k}} ${{v}}`).join(' · ');
  document.getElementById('count').textContent = rows.length + ' listings in this view · ' + c;
}}
document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => {{
  document.querySelectorAll('#tabs button').forEach(x => x.classList.remove('on'));
  b.classList.add('on'); view = b.dataset.v; open = null; render(); }});
render();
</script>
</body>
</html>"""

    @staticmethod
    def screen_portfolio(records: list, resolver) -> tuple:
        """Screen ``records`` with the live config + income data → (screen, income_meta, cfg)."""
        from analysis import mli_screen, median_income
        cfg = mli_screen.load_config()
        income = median_income.load_income_data()
        screen = mli_screen.screen_all(records, resolver, cfg, income)
        return screen, (income or {}).get("_meta"), cfg

    def render_portfolio(self, records: list, resolver) -> str:
        """Screen ``records`` and render the page."""
        return self.render(*self.screen_portfolio(records, resolver))

    def open_in_browser(self, records: list, resolver):
        html_str = self.render_portfolio(records, resolver)
        tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".html", delete=False,
                                          prefix="mli_screen_", encoding="utf-8")
        tmp.write(html_str)
        tmp.close()
        webbrowser.open(f"file://{tmp.name}")
        print("\n  MLI cash-cap screen opened in browser.")
