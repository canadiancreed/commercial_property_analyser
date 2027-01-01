"""
Draws the reports with the app's own components: the Portfolio screen's grid and stat tiles,
and the edit screen's cards. What they say comes from reporting/property_detail.py (one
property) and reporting/report_views.py (the portfolio reports); nothing is calculated here.
"""
import asyncio

from nicegui import ui

from analysis import vacancy_resolver
from reporting import property_detail as detail, report_views as views

STAT_CARD = "flex-1 min-w-[150px] rounded-xl shadow-sm border border-slate-200 bg-white p-4"
TONE = {"good": "text-emerald-600", "fair": "text-amber-600", "poor": "text-red-600",
        "muted": "text-slate-400", "info": "text-slate-800", "": "text-slate-800"}

_MONEY = "(value<0?'-$':'$')+Math.abs(Math.round(value)).toLocaleString()"
# AG Grid value formatters, by the ``fmt`` of a column. Cells keep the raw number, so
# sorting is always numeric.
_FORMATS = {
    "money": _MONEY, "int": "value.toLocaleString()", "score": "value.toFixed(0)+'/100'",
    "num0": "value.toFixed(0)", "num1": "value.toFixed(1)", "num2": "value.toFixed(2)",
    "times": "value.toFixed(2)+'x'", "pct0": "value.toFixed(0)+'%'",
    "pct1": "value.toFixed(1)+'%'", "pct2": "value.toFixed(2)+'%'",
    "frac1": "(value*100).toFixed(1)+'%'", "frac2": "(value*100).toFixed(2)+'%'",
    "signed_pct1": "(value>0?'+':'')+value.toFixed(1)+'%'",
    "pts": "(value>0?'+':'')+value.toFixed(2)+' pts'",
    "drop": "value>0?value.toFixed(1)+'%':'—'", "days": "value?value.toLocaleString():'—'",
    "room": "(value>0?'-':'+')+Math.abs(value).toFixed(1)+'%'",
}
_TEXT = ("text", "capital", "right")
# Blanks always sort last, whichever way the column is sorted.
_BLANKS_LAST = ("(a,b,x,y,desc)=>{const n=v=>v==null||v==='';"
                "if(n(a)||n(b))return n(a)&&n(b)?0:(n(a)?1:-1)*(desc?-1:1);"
                "return typeof a==='string'?a.localeCompare(b):a-b}")


# ── shared pieces ─────────────────────────────────────────────────────────────

def report_card(title, icon):
    card = ui.card().classes("w-full rounded-xl border border-slate-200 shadow-sm gap-1 "
                             "mb-3 break-inside-avoid")
    with card:
        with ui.row().classes("items-center gap-2 mb-1 no-wrap"):
            ui.icon(icon).classes("text-blue-600")
            ui.label(title).classes("font-semibold text-slate-800")
    return card


def report_line(line):
    with ui.row().classes("w-full justify-between items-start gap-4 no-wrap "
                          "border-b border-slate-100 py-1"):
        with ui.column().classes("gap-0 shrink-0 max-w-[50%]"):
            ui.label(line["name"]).classes("text-sm text-slate-500")
            if line.get("hint"):
                ui.label(line["hint"]).classes("text-xs text-slate-400")
        with ui.column().classes("gap-0 items-end text-right min-w-0"):
            ui.label(line["value"]).classes(f"text-sm font-medium {TONE[line['tone']]}")
            if line.get("effect"):
                ui.label(line["effect"]).classes(f"text-xs {TONE[line['effect_tone']]}")
            if line.get("note"):
                ui.label(line["note"]).classes("text-xs text-slate-500")
            if line.get("link"):
                ui.link("Source", line["link"], new_tab=True).classes("text-xs text-blue-600")


def tiles(items, columns="grid-cols-2 md:grid-cols-3"):
    with ui.element("div").classes(f"w-full grid {columns} gap-3 shrink-0"):
        for tile in items:
            with ui.column().classes(STAT_CARD + " gap-1"):
                ui.label(tile["value"]).classes("text-2xl font-bold " + (
                    TONE[tile["tone"]] if tile["tone"] not in ("info", "") else "text-slate-900"))
                ui.label(tile["name"]).classes("text-xs uppercase tracking-wide text-slate-500")
                if tile.get("note"):
                    ui.label(tile["note"]).classes("text-xs text-slate-500")


def bar(name, share, value, hint=None):
    with ui.row().classes("w-full items-center gap-3 no-wrap py-1"):
        with ui.column().classes("gap-0 w-44 shrink-0"):
            ui.label(name).classes("text-sm text-slate-500")
            if hint:
                ui.label(hint).classes("text-xs text-slate-400")
        ui.linear_progress(min(1, share), show_value=False, size="8px").props(
            "rounded").classes("flex-1")
        ui.label(value).classes("text-sm font-medium text-slate-800 min-w-8 text-right shrink-0")


def notes(lines):
    for text in lines:
        ui.label(text).classes("text-xs text-slate-500 shrink-0")


async def show(title, subtitle, icon, build, draw, side=None):
    """Open a report window: ``build()`` runs off the event loop (so the spinner shows), then
    ``draw(data)`` fills the window. ``side`` draws extras beside the close button."""
    with ui.dialog() as dialog, ui.card().classes(
            "w-[94vw] max-w-[1400px] h-[90vh] p-4 gap-3 flex flex-col no-wrap"):
        with ui.row().classes("w-full items-center gap-3 no-wrap shrink-0"):
            ui.icon(icon).classes("text-2xl text-blue-600")
            with ui.column().classes("gap-0 mr-auto min-w-0"):
                ui.label(title).classes("text-lg font-semibold text-slate-800 leading-tight")
                sub = ui.label(subtitle).classes("text-xs text-slate-500")
            if side:
                side()
            ui.button(icon="close", on_click=dialog.close).props("flat round dense")
        body = ui.column().classes("w-full flex-1 min-h-0 overflow-auto gap-3 no-wrap")
        with body:
            with ui.column().classes("w-full h-full items-center justify-center"):
                ui.spinner(size="lg")
                ui.label("Building the report…").classes("text-slate-500")
    dialog.on("hide", dialog.delete)     # a big table should not stay behind once closed
    dialog.open()
    try:
        data = await asyncio.to_thread(build)
        if dialog.is_deleted:            # closed while it was still building
            return
        body.clear()
        with body:
            draw(data)
        if isinstance(data, dict) and data.get("subtitle"):
            sub.set_text(data["subtitle"])
    except Exception as ex:
        if dialog.is_deleted:
            return
        body.clear()
        with body:
            ui.icon("info").classes("text-4xl text-amber-500")
            ui.label("Couldn't build this report").classes("font-medium text-slate-800")
            ui.label(str(ex)).classes("text-xs text-slate-500 max-w-[600px]")


# ── grid + filters ────────────────────────────────────────────────────────────

def _column_def(c, sort, sortable):
    fmt, field = c["fmt"], c["field"]
    d = {"headerName": c["label"], "field": field, "sortable": sortable,
         "cellClassRules": {cls: f"data._tone && data._tone['{field}']==='{tone}'"
                            for tone, cls in TONE.items() if tone in ("good", "fair", "poor", "muted")}}
    if fmt in _TEXT:
        d["filter"] = sortable
        d["valueFormatter"] = ("value?value[0].toUpperCase()+value.slice(1):'—'"
                               if fmt == "capital" else "value||'—'")
        if fmt == "right":
            d["type"] = "rightAligned"
    else:
        d.update(type="numericColumn", valueFormatter=f"value==null?'—':({_FORMATS[fmt]})")
    if sortable:
        d[":comparator"] = _BLANKS_LAST
    if c.get("wide"):
        d["minWidth"] = 180
    if c.get("tip"):
        d["tooltipField"] = c["tip"]
    if sort and sort[0] == field:
        d["sort"] = sort[1]
    return d


def table(columns, rows, sort=None, on_row=None, fit_rows=False):
    """The Portfolio screen's grid. ``fit_rows`` makes it as tall as its rows (short tables);
    otherwise it fills the window and pages like the Portfolio list."""
    options = {
        "columnDefs": [_column_def(c, sort, not fit_rows) for c in columns], "rowData": rows,
        "defaultColDef": {"resizable": True},
        "autoSizeStrategy": {"type": "fitGridWidth" if fit_rows else "fitCellContents"},
        "enableBrowserTooltips": True, "suppressCellFocus": True,
        "overlayNoRowsTemplate": "Nothing to show here.",
        **({"domLayout": "autoHeight"} if fit_rows
           else {"pagination": True, "paginationPageSize": 50})}
    grid = ui.aggrid(options, auto_size_columns=False).classes("w-full")
    grid.style("height:auto;flex-shrink:0" if fit_rows else "flex:1 0 340px;height:auto")
    if on_row:
        grid.on("rowClicked", lambda e: on_row((e.args or {}).get("data") or {}), args=["data"])
        grid.style("cursor:pointer")
    return grid


def set_rows(grid, rows):
    """Swap the rows, keeping the user's sort and column widths."""
    with grid.props.suspend_updates():      # a normal update would rebuild the whole grid
        grid.options["rowData"] = rows
    grid.run_grid_method("setGridOption", "rowData", rows)


def filter_bar(filters, on_change):
    """Inputs for ``filters``; ``on_change(values)`` runs as they change. Returns (values, set)."""
    values, inputs = views.initial_values(filters), {}
    busy = {"on": False}

    def changed(key, value):
        values[key] = value
        if not busy["on"]:
            on_change(values)

    def put(new):
        busy["on"] = True
        try:
            for key, value in new.items():
                inputs[key].set_value(value)
                values[key] = value
        finally:
            busy["on"] = False
        on_change(values)

    with ui.row().classes("w-full items-center gap-3 shrink-0"):
        for f in filters:
            handler = lambda e, k=f["key"]: changed(k, e.value)   # noqa: E731
            if f["options"] is not None:
                inputs[f["key"]] = ui.select(
                    f["options"], value=f["value"], label=f["label"], with_input=len(f["options"]) > 8,
                    clearable=True, on_change=handler).props("dense outlined").classes("w-52")
            else:
                inputs[f["key"]] = ui.number(
                    f["label"], value=f["value"], on_change=handler).props(
                    "dense outlined clearable debounce=400").classes("w-40")
        ui.button("Reset", icon="restart_alt",
                  on_click=lambda: put(views.initial_values(filters))).props("flat dense no-caps")
    return values, put


def _count(shown, total, noun) -> str:
    return f"{shown:,} of {total:,} {noun}"


def draw_table(view, on_row=None, rows_for=None):
    """A table report: notes, filters, a live count and the grid. ``rows_for(values)``
    replaces the plain filtering when a report works its rows out from the filters."""
    rows_for = rows_for or (lambda values: views.filter_rows(view, values))
    notes(view["notes"])

    def refresh(values):
        rows = rows_for(values)
        set_rows(grid, rows)
        count.set_text(_count(len(rows), len(view["rows"]), view["noun"]))

    values, _ = filter_bar(view["filters"], refresh)
    rows = rows_for(values)
    count = ui.label(_count(len(rows), len(view["rows"]), view["noun"])).classes(
        "text-xs text-slate-500 shrink-0")
    grid = table(view["columns"], rows, view["sort"], on_row)


# ── reports that are more than one table ──────────────────────────────────────

def draw_city(view):
    async def open_city(row):
        if "_city" in row:
            data = views.city_detail(view["cities"][row["_city"]], row)
            await show(data["title"], data["subtitle"], "location_city", lambda: data, _city_body)

    draw_table(view, open_city, lambda values: views.city_rows(view["cities"], values))


def _city_body(data):
    tiles(data["tiles"], "grid-cols-2 md:grid-cols-4")
    with ui.element("div").classes("w-full columns-1 md:columns-2 gap-3"):
        with report_card("Why it ranks here", "flag"):
            for heading, points in data["verdict"].items():
                if points:
                    ui.label(heading).classes("text-xs font-semibold text-slate-500 mt-1")
                    for point in points:
                        ui.label(point[0].upper() + point[1:]).classes("text-sm text-slate-700")
        with report_card("Market context", "public"):
            for line in data["context"]:
                report_line(line)
        with report_card("Opportunity score", "speed"):
            for b in data["totals"]:
                bar(b["name"], b["share"], b["value"], b["hint"])
        if data["factors"]:
            with report_card("What makes up deal quality", "leaderboard"):
                for b in data["factors"]:
                    bar(b["name"], b["share"], b["value"], b["hint"])


def draw_regulation(view):
    notes(view["notes"])
    hooks = {}

    def refresh(values):
        base = views.regulation_base(view, values)
        rows = views.regulation_rows(base, values["rule"])
        set_rows(grid, rows)
        count.set_text(_count(len(rows), len(base), view["noun"]))
        rules.refresh(base)
        bands.refresh(base)

    values, put = filter_bar(view["filters"], refresh)
    base = views.regulation_base(view, values)

    @ui.refreshable
    def rules(base):
        for rule in views.regulation_rules(base):
            with ui.card().classes("w-full rounded-xl border border-slate-200 shadow-sm gap-1 mb-3"):
                with ui.row().classes("w-full items-start gap-4 no-wrap"):
                    with ui.column().classes("gap-0 flex-1 min-w-0"):
                        ui.label(rule["name"]).classes("font-semibold text-slate-800")
                        ui.label(f"{rule['jurisdiction']} · {rule['threshold']}").classes(
                            "text-xs text-slate-500")
                        ui.label(rule["summary"]).classes("text-sm text-slate-700 mt-1")
                        with ui.row().classes("items-center gap-3 mt-1"):
                            ui.label(f"Confidence: {rule['confidence']}").classes(
                                "text-xs text-slate-500")
                            ui.link("Source", rule["source"], new_tab=True).classes(
                                "text-xs text-blue-600")
                    with ui.column().classes("gap-0 items-end text-right shrink-0 max-w-[40%]"):
                        ui.label(f"{rule['hits']:,} of {rule['pool']:,} properties").classes(
                            "text-sm font-medium text-slate-800")
                        ui.label(rule["effect"]).classes(
                            "text-xs " + (TONE[rule["effect_tone"]] if rule["effect_tone"]
                                          else "text-slate-500"))
                        if rule["effect_note"]:
                            ui.label(rule["effect_note"]).classes("text-xs text-slate-400")
                        ui.button("Show properties", on_click=lambda r=rule["id"]: pick(r)).props(
                            "flat dense no-caps")

    @ui.refreshable
    def bands(base):
        data = views.regulation_bands(base)
        table(data["columns"], data["rows"], fit_rows=True)

    def pick(rule_id):
        hooks["tabs"].set_value("Properties")
        put({"rule": rule_id})

    with ui.tabs().props("dense no-caps align=left").classes("w-full shrink-0") as tabs:
        for name in ("Properties", "Rules", "Door counts", "Rules for every rental"):
            ui.tab(name)
    hooks["tabs"] = tabs
    with ui.tab_panels(tabs, value="Properties", keep_alive=True).classes(
            "w-full flex-1 min-h-0 bg-transparent"):
        with ui.tab_panel("Properties").classes("p-0 h-full flex flex-col gap-2"):
            rows = views.regulation_rows(base, values["rule"])
            count = ui.label(_count(len(rows), len(base), view["noun"])).classes(
                "text-xs text-slate-500 shrink-0")
            grid = table(view["columns"], rows, view["sort"])
        with ui.tab_panel("Rules").classes("p-0"):
            notes(["Counts follow the filters above. \"Of\" is the number of properties in places "
                   "where the rule exists. Only the two financing rules change the score."])
            with ui.element("div").classes("w-full mt-2"):
                rules(base)
        with ui.tab_panel("Door counts").classes("p-0"):
            notes(["Properties by number of residential units. Listings with no units recorded, "
                   "such as retail or industrial, are under None."])
            with ui.element("div").classes("w-full mt-2"):
                bands(base)
        with ui.tab_panel("Rules for every rental").classes("p-0"):
            notes(["These apply whatever the size of the building, so they don't tag properties."])
            with ui.element("div").classes("w-full mt-2"):
                for rule in view["context"]:
                    with report_card(f"{rule['name']} ({rule['jurisdiction']})", "gavel"):
                        ui.label(rule["text"]).classes("text-sm text-slate-700")
                        ui.link("Source", rule["source"], new_tab=True).classes(
                            "text-xs text-blue-600")


def draw_mli(view):
    notes(view["notes"])
    if view["warning"]:
        ui.label(view["warning"]).classes("text-sm text-amber-600 shrink-0")

    def text(name):
        return f"{len(view['views'][name]):,} {view['noun']} · {view['counts']}"

    def change(e):
        set_rows(grid, view["views"][e.value])
        count.set_text(text(e.value))

    async def open_listing(row):
        if "_i" in row:
            data = views.mli_detail(view["records"][row["_i"]])
            await show(data["title"], data["subtitle"], "account_balance", lambda: data, _mli_body)

    first = next((name for name, rows in view["views"].items() if rows), "ranked")
    ui.toggle(views.MLI_VIEWS, value=first, on_change=change).props(
        "no-caps unelevated").classes("shrink-0")
    count = ui.label(text(first)).classes("text-xs text-slate-500 shrink-0")
    grid = table(view["columns"], view["views"][first], view["sort"], open_listing)


def _mli_body(data):
    if data["reason"]:
        ui.label(data["reason"]).classes("text-sm text-slate-700")
    if data["tags"]:
        with ui.row().classes("gap-2 shrink-0"):
            for tag in data["tags"]:
                ui.badge(tag).props("color=grey-6")
    with ui.element("div").classes("w-full columns-1 md:columns-2 gap-3"):
        for title, icon, lines in data["sections"]:
            if lines:
                with report_card(title, icon):
                    for line in lines:
                        report_line(line)


def _deal_picker(deals, draw, empty):
    """A search box over ``deals`` with the chosen one drawn underneath."""
    if not deals:
        ui.label(empty).classes("text-sm text-slate-500")
        return
    ui.select({i: views.deal_label(d) for i, d in enumerate(deals)}, value=0, label="Property",
              with_input=True, on_change=lambda e: e.value is not None and chosen.refresh(e.value)
              ).props("dense outlined").classes("w-full max-w-2xl shrink-0")

    @ui.refreshable
    def chosen(i):
        with ui.column().classes("w-full gap-3"):
            draw(deals[i])
    chosen(0)


def draw_sensitivity(deals):
    def draw(deal):
        data = views.sensitivity_grid(deal)
        tiles(data["tiles"], "grid-cols-2 md:grid-cols-5")
        with report_card("IRR by rent and exit cap rate", "grid_on"):
            ui.label("Down: rent against the estimate. Across: exit cap rate at sale (higher means "
                     "a lower sale price). The outlined cell is the estimate as it stands. Hover a "
                     "cell for its equity multiple and entry cap rate.").classes(
                "text-xs text-slate-500 mb-2")
            with ui.element("div").classes("w-full grid gap-1 items-center").style(
                    f"grid-template-columns:auto repeat({len(data['columns'])},1fr)"):
                ui.label("Rent \\ exit cap").classes("text-xs text-slate-500 pr-2")
                for heading in data["columns"]:
                    ui.label(heading).classes("text-xs font-medium text-slate-500 text-center")
                for row in data["rows"]:
                    ui.label(row["label"]).classes("text-xs font-medium text-slate-500 pr-2")
                    for cell in row["cells"]:
                        ui.label(cell["text"]).classes(
                            "text-sm font-medium text-center rounded py-3").style(
                            _heat_style(cell["color"]) + (
                                "outline:3px solid #2563eb;outline-offset:-1px;" if cell["base"]
                                else "")).tooltip(cell["tip"])
            with ui.row().classes("gap-3 mt-3"):
                for _, color, text in views.HEAT:
                    _swatch(color, text)
    _deal_picker(deals, draw, "No scored income properties to analyse.")


def _heat_style(color) -> str:
    return f"background:{color};color:{'#fff' if color in ('#047857', '#b91c1c') else '#0f172a'};"


def _swatch(color, text):
    with ui.row().classes("items-center gap-1 no-wrap"):
        ui.element("div").classes("w-4 h-3 rounded-sm").style(f"background:{color}")
        ui.label(text).classes("text-xs text-slate-500")


def draw_proforma(deals):
    def draw(deal):
        data = views.proforma_table(deal)
        tiles(data["tiles"])
        table(data["columns"], data["rows"], fit_rows=True)
        notes(["Operating cash flow is NOI, growing each year, less debt service. The last year "
               "adds the sale: exit price less the loan still owed. Net cash flow is what the IRR "
               "and equity multiple are worked out from."])
    _deal_picker(deals, draw, "No scored income properties with a cash-flow basis.")


def draw_comparison(deals):
    if len(deals) < 2:
        ui.label("There need to be at least two active, scored properties to compare.").classes(
            "text-sm text-slate-500")
        return
    ui.select({i: views.deal_label(d) for i, d in enumerate(deals)}, value=[0, 1], multiple=True,
              with_input=True, label="Pick 2 to 5 properties",
              on_change=lambda e: compared.refresh(e.value)).props(
        "dense outlined use-chips max-values=5").classes("w-full shrink-0")

    @ui.refreshable
    def compared(picked):
        if len(picked) < 2:
            ui.label("Pick at least two properties to compare them.").classes(
                "text-sm text-slate-500")
            return
        data = views.comparison_table([deals[i] for i in picked])
        table(data["columns"], data["rows"], fit_rows=True)
        notes(["Green is the best of the group on that measure; grey is the weakest."])
    compared([0, 1])


def draw_pipeline(view):
    tiles(view["tiles"], "grid-cols-2 md:grid-cols-4")
    with report_card("Quality by score", "leaderboard"):
        with ui.element("div").classes("w-full flex h-6 rounded overflow-hidden"):
            for b in view["bands"]:
                if b["pct"] > 0:
                    ui.element("div").style(
                        f"width:{b['pct']:.2f}%;background:{b['color']}").tooltip(
                        f"{b['label']}: {b['count']:,}")
        with ui.row().classes("gap-4 mt-2"):
            for b in view["bands"]:
                _swatch(b["color"], f"{b['label']} {b['count']:,} ({b['pct']:.0f}%)")
    for t in view["tables"]:
        with report_card(t["title"], t["icon"]):
            table(t["columns"], t["rows"], fit_rows=True)


# ── one property's detailed report ────────────────────────────────────────────

def draw_property(row):
    tiles(detail.headline(row))
    if row["score"] is None:
        ui.label("Partial analysis only — income metrics are unavailable.").classes(
            "text-sm text-amber-600")

    # Flowing columns keep both sides about the same length, whatever this listing has.
    with ui.element("div").classes("w-full columns-1 md:columns-2 gap-3"):
        street_view, maps = detail.map_urls(row)
        with report_card("Map", "map"):
            ui.element("iframe").props(
                f'src="{street_view}" loading=lazy '
                'referrerpolicy=no-referrer-when-downgrade allowfullscreen').classes(
                "w-full rounded-lg").style("height:280px;border:0;")
            ui.link("Open in Google Maps", maps, new_tab=True).classes("text-sm text-blue-600")
        if row["notes"]:
            with report_card("Notes", "sticky_note_2"):
                ui.label(row["notes"]).classes("text-sm text-slate-700 whitespace-pre-wrap")
        with report_card("Property details", "description"):
            for line in detail.property_lines(row):
                report_line(line)
        bars = detail.score_bars(row)
        if bars:
            with report_card("Score breakdown", "leaderboard"):
                for b in bars:
                    name = f"{b['name']} ({b['weight']}%)"
                    if b["value"] is None:
                        report_line({"name": name, "value": "Pending re-analysis", "tone": "fair"})
                    else:
                        bar(name, b["value"] / 100, f"{b['value']:.0f}")
                select = detail.mli_select_line(row)
                if select:
                    report_line(select)
        for target in detail.target_cards(row):
            with report_card(target["title"], "flag"):
                if target["intro"]:
                    ui.label(target["intro"]).classes("text-xs text-slate-500")
                for line in target["lines"]:
                    report_line(line)
                if target["text"]:
                    ui.label(target["text"]).classes("text-sm text-slate-700")
        market = detail.market_lines(row)
        if market:
            with report_card("Market risk & deal context", "public"):
                ui.label("Reported alongside the score — it does not lower the Score.").classes(
                    "text-xs text-slate-500")
                for line in market:
                    report_line(line)
        regulations = detail.regulation_lines(row)
        if regulations:
            with report_card("Regulations (by door count)", "gavel"):
                ui.label("Only the financing rules change the Score; for those, the score "
                         "without the rule is shown. Screening aid, not legal advice.").classes(
                    "text-xs text-slate-500")
                for line in regulations:
                    report_line(line)
        history = detail.history_lines(row)
        if history:
            with report_card("Price & status history", "history"):
                for line in history:
                    report_line(line)
        rents = detail.rent_lines(row)
        if rents:
            with report_card("Rent detail", "receipt_long"):
                for text in rents:
                    ui.label(text).classes(
                        "w-full text-sm text-slate-700 border-b border-slate-100 py-1")
        for title, icon, lines in detail.metric_sections(row):
            with report_card(title, icon):
                for line in lines:
                    report_line(line)
    attribution = vacancy_resolver.attribution_string()
    if attribution:      # CMHC's licence requires this wherever its vacancy figures are shown
        ui.label(f"Vacancy figures: {attribution}").classes("text-xs text-slate-400")
