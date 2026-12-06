"""Entity relationship diagram of the gold layer, as HTML.

Table positions and relationships are set by hand below; columns and types come
from schema.json, which render.py refreshes from BigQuery INFORMATION_SCHEMA.
"""
from html import escape


def build_html(schema: dict) -> str:
    W, ROW, HEAD = 590, 36, 64
    STYLES = {  # header bg, border
        "silver": ("#e6f3f7", "#1f7a8c"), "fct": ("#fde8e8", "#c0392b"), "agg": ("#f1ecfb", "#6d3fc0"),
        "rpt": ("#fff1e0", "#c2620a"), "dq": ("#fff8db", "#a77d00"), "meta": ("#f1f3f5", "#6b7280"),
    }
    T = {  # name: (x, y, style, badge, keys{col: label})
        "agg_venue_daily": (60, 200, "agg", None, {"venue_id": "PK, FK", "report_date": "PK"}),
        "meta_venue_freshness": (60, 660, "meta", None, {"venue_id": "PK, FK"}),
        "meta_data_freshness": (60, 940, "meta", "one row", {}),
        "std_venues": (710, 200, "silver", "silver", {"venue_id": "PK"}),
        "dq_issues": (710, 720, "dq", None, {"venue_id": "FK"}),
        "finance_control_totals": (710, 1150, "silver", "silver seed", {"venue_id": "PK", "month": "PK"}),
        "fct_fee_statements": (1360, 200, "fct", None, {"venue_id": "PK, FK", "statement_month": "PK"}),
        "rpt_fee_reconciliation": (1360, 810, "rpt", None, {"venue_id": "PK, FK", "statement_month": "PK, FK"}),
        "fct_fee_statement_lines": (2010, 200, "fct", None, {"venue_id": "PK, FK", "statement_month": "PK, FK",
                                                             "rate_pct": "PK", "rate_effective_from": "PK"}),
        "fct_payment_fees": (2010, 790, "fct", None, {"payment_id": "PK", "venue_id": "FK", "payment_month_local": "FK",
                                                      "rate_pct": "FK", "rate_effective_from": "FK"}),
    }

    def row_y(t, col):
        x, y, *_ = T[t]
        i = [c for c, _ in schema[t]].index(col)
        return y + HEAD + i * ROW + ROW / 2

    html = []
    for name, (x, y, style, badge, keys) in T.items():
        bg, bd = STYLES[style]
        rows = "".join(
            f'<div class="r{" k" if c in keys else ""}" style="background:{"#f7f8fa" if i % 2 else "#fff"}">'
            f'<span class="key" style="color:{bd}">{keys.get(c, "")}</span><span class="col">{escape(c)}</span>'
            f'<span class="typ">{escape(d)}</span></div>'
            for i, (c, d) in enumerate(schema[name]))
        b = f'<span class="badge" style="color:{bd};border-color:{bd}">{badge}</span>' if badge else ""
        html.append(f'<div class="tbl" style="left:{x}px;top:{y}px;border-color:{bd}">'
                    f'<div class="h" style="background:{bg};border-color:{bd}">{name}{b}</div>{rows}</div>')

    def marker(x, y, ux, uy, kind):
        """(x, y) is where the line meets the table; (ux, uy) points into the table."""
        def pt(along, across):  # along: distance back from the edge; across: sideways
            return (x - ux * along - uy * across, y - uy * along + ux * across)
        def seg(a, b):
            return f"M{a[0]},{a[1]} L{b[0]},{b[1]}"
        p = []
        if kind == "one":
            p += [seg(pt(10, -11), pt(10, 11)), seg(pt(18, -11), pt(18, 11))]
        if kind in ("many", "zero_many"):
            base = pt(20, 0)
            p += [seg(base, pt(0, -12)), seg(base, pt(0, 12)), seg(base, pt(0, 0))]
            if kind == "many":
                p.append(seg(pt(26, -11), pt(26, 11)))
        return " ".join(p)

    def unit(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = (dx * dx + dy * dy) ** .5
        return dx / n, dy / n

    edges, circles = [], []
    def rel(points, start_kind, end_kind, dashed=False):
        d = "M" + " L".join(f"{a},{b}" for a, b in points)
        sx, sy = unit(points[1], points[0])   # into the start table
        ex, ey = unit(points[-2], points[-1])  # into the end table
        marks = marker(*points[0], sx, sy, start_kind) + " " + marker(*points[-1], ex, ey, end_kind)
        if end_kind == "zero_many":
            x, y = points[-1]
            circles.append(f'<circle cx="{x - ex * 34}" cy="{y - ey * 34}" r="7" fill="#fff" stroke="#4b5563" stroke-width="2.5"/>')
        dash = ' stroke-dasharray="10 8"' if dashed else ""
        edges.append(f'<path d="{d}"{dash}/><path d="{marks}"/>')

    L = lambda t: T[t][0]; R = lambda t: T[t][0] + W
    v = row_y("std_venues", "venue_id")
    def bottom(t):
        x, y, *_ = T[t]
        return y + HEAD + len(schema[t]) * ROW
    rel([(L("std_venues"), v), (R("agg_venue_daily"), row_y("agg_venue_daily", "venue_id"))], "one", "many")
    mv = row_y("meta_venue_freshness", "venue_id")
    rel([(L("std_venues"), v), (680, v), (680, mv), (R("meta_venue_freshness"), mv)], "one", "one")
    rel([(L("std_venues") + 120, bottom("std_venues")), (L("dq_issues") + 120, T["dq_issues"][1])], "one", "zero_many", dashed=True)
    rel([(R("std_venues"), v), (L("fct_fee_statements"), row_y("fct_fee_statements", "venue_id"))], "one", "many")
    rel([(R("fct_fee_statements"), row_y("fct_fee_statements", "venue_id")), (L("fct_fee_statement_lines"), row_y("fct_fee_statement_lines", "venue_id"))], "one", "many")
    s_m = row_y("fct_fee_statements", "statement_month")
    r_v = row_y("rpt_fee_reconciliation", "venue_id")
    rel([(L("fct_fee_statements"), s_m), (1340, s_m), (1340, r_v), (L("rpt_fee_reconciliation"), r_v)], "one", "one")
    f_m = row_y("finance_control_totals", "month")
    r_m = row_y("rpt_fee_reconciliation", "statement_month")
    rel([(R("finance_control_totals"), f_m), (1322, f_m), (1322, r_m), (L("rpt_fee_reconciliation"), r_m)], "one", "one")
    lr = row_y("fct_fee_statement_lines", "rate_effective_from")
    pr = row_y("fct_payment_fees", "rate_effective_from")
    rel([(R("fct_fee_statement_lines"), lr), (2640, lr), (2640, pr), (R("fct_payment_fees"), pr)], "one", "many")

    H = 1560
    page = f"""<!doctype html><html><head><meta charset="utf-8"><style>
    *{{box-sizing:border-box}} body{{margin:0;background:#fff;font-family:-apple-system,"Helvetica Neue",Helvetica,Arial,sans-serif;color:#1f2937}}
    #c{{position:relative;width:2700px;height:{H}px}}
    h1{{position:absolute;left:60px;top:30px;margin:0;font-size:44px;font-weight:800}}
    .sub{{position:absolute;left:60px;top:96px;font-size:24px;color:#4b5563}}
    .tbl{{position:absolute;width:{W}px;border:2.5px solid;border-radius:14px;overflow:hidden;background:#fff}}
    .h{{height:{HEAD}px;padding:0 20px;display:flex;align-items:center;gap:14px;font:700 28px "SF Mono",Menlo,monospace;border-bottom:2px solid}}
    .badge{{font:600 16px -apple-system,Helvetica,sans-serif;border:1.5px solid;border-radius:999px;padding:2px 10px}}
    .r{{height:{ROW}px;display:flex;align-items:center;padding:0 16px;font:21px "SF Mono",Menlo,monospace}}
    .r.k .col{{font-weight:700}}
    .key{{width:96px;font:700 16px -apple-system,Helvetica,sans-serif}}
    .col{{flex:1}} .typ{{color:#6b7280;font-size:18px}}
    .legend{{position:absolute;left:60px;top:1100px;width:600px;font-size:22px;line-height:1.6;color:#4b5563}}
    .legend b{{color:#1f2937;font-size:24px}}
    svg{{position:absolute;left:0;top:0}}
    </style></head><body><div id="c">
    <h1>Entity relationship diagram: gold layer</h1>
    <div class="sub">Keys are logical. BigQuery does not enforce them, so dbt tests check the main ones.</div>
    <svg width="2700" height="{H}"><g fill="none" stroke="#4b5563" stroke-width="2.5">{''.join(edges)}</g>{''.join(circles)}</svg>
    {''.join(html)}
    <div class="legend"><b>Reading the diagram</b><br>
    Crow's foot = many, double bar = one, circle = optional (dq_issues.venue_id is empty for problems tied to no venue).<br>
    Gold has no dimension table: venue details come from silver std_venues, shown here because every gold table joins to it.<br>
    fct_fee_statement_lines joins fct_payment_fees on venue, month, rate and rate start. meta_data_freshness has one row and no keys.</div>
    </div></body></html>"""
    return page
