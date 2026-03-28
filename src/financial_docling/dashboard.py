from __future__ import annotations

import argparse
import json
import re
from html import escape
from pathlib import Path
from typing import Any

from financial_docling.parser import MarkdownTable, extract_markdown_tables, normalize_text


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "outputs"
DEFAULT_PAGE_1_MARKDOWN = OUTPUT_DIR / "BDI_00_20260311-1_pages_1_1.md"
DEFAULT_MOVERS_MARKDOWN = OUTPUT_DIR / "BDI_00_20260311-1_pages_2160_2161.md"
DEFAULT_DASHBOARD_NAME = "b3_dashboard"

SECTION_IBOV_GAINERS = "Acoes do IBOVESPA - maiores altas"
SECTION_TERM_MOST_TRADED = "Acoes mais negociadas - a termo"
SECTION_CASH_GAINERS = "Mercado a vista - maiores altas"
DERIVATIVE_PERIODS = [
    "Dia",
    "Mes",
    "Mes anterior",
    "Trimestre",
    "Trimestre anterior",
    "Semestre",
    "Semestre anterior",
    "Ano",
    "Ano anterior",
]


def fix_mojibake(value: str) -> str:
    if "Ã" not in value and "â" not in value:
        return value
    try:
        return value.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return value


def load_markdown(path: Path) -> str:
    return fix_mojibake(path.read_text(encoding="utf-8"))


def dedupe_rows(rows: list[list[str]]) -> list[list[str]]:
    seen: set[tuple[str, ...]] = set()
    unique_rows: list[list[str]] = []
    for row in rows:
        key = tuple(row)
        if key in seen:
            continue
        seen.add(key)
        unique_rows.append(row)
    return unique_rows


def sanitize_table(table: MarkdownTable) -> MarkdownTable:
    headers = [fix_mojibake(header).strip() for header in table.headers]
    rows = [[fix_mojibake(cell).strip() for cell in row] for row in table.rows]
    return MarkdownTable(headers=headers, rows=dedupe_rows(rows))


def split_sections(markdown: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_title: str | None = None
    current_lines: list[str] = []

    for line in markdown.splitlines():
        if line.startswith("## "):
            if current_title is not None:
                sections[current_title] = "\n".join(current_lines).strip()
            current_title = fix_mojibake(line[3:].strip())
            current_lines = []
        else:
            current_lines.append(line)

    if current_title is not None:
        sections[current_title] = "\n".join(current_lines).strip()
    return sections


def find_section_table(markdown: str, title: str) -> MarkdownTable | None:
    target = normalize_text(title)
    for section_title, body in split_sections(markdown).items():
        if normalize_text(section_title) != target:
            continue
        tables = extract_markdown_tables(body)
        if not tables:
            return None
        return sanitize_table(tables[0])
    return None


def find_section_body(markdown: str, title: str) -> str:
    target = normalize_text(title)
    for section_title, body in split_sections(markdown).items():
        if normalize_text(section_title) == target:
            return fix_mojibake(body)
    return ""


def format_signed_percent(value: str, default_sign: str = "") -> str:
    sign = default_sign
    if any(token in value for token in ("↓", "â†“")):
        sign = "-"
    elif any(token in value for token in ("↑", "â†‘")):
        sign = "+"

    cleaned = re.sub(r"[^0-9,+\-.]", "", value).strip().lstrip("+")
    if sign and cleaned and not cleaned.startswith(("+", "-")):
        return f"{sign}{cleaned}"
    return cleaned


def lookup_value(mapping: dict[str, str], desired_key: str) -> str:
    target = normalize_text(desired_key)
    for key, value in mapping.items():
        if normalize_text(key) == target:
            return value
    return "-"


def parse_derivatives_averages(markdown: str) -> dict[str, list[dict[str, str]]]:
    lines = [line.strip() for line in markdown.splitlines() if line.strip() and line.strip() != "<!-- image -->"]
    normalized = [normalize_text(line) for line in lines]

    anchor = normalize_text("Medias diarias de contratos negociados.")
    start_index = normalized.index(anchor) + 1 if anchor in normalized else 0
    scoped_lines = lines[start_index:]
    scoped_normalized = normalized[start_index:]

    def extract_block(label: str) -> list[dict[str, str]]:
        target = normalize_text(label)
        if target not in scoped_normalized:
            return []
        start = scoped_normalized.index(target) + 1
        values: list[str] = []
        for line in scoped_lines[start:]:
            norm = normalize_text(line)
            if norm in {normalize_text("Total com minis"), normalize_text("Total sem minis")} and values:
                break
            if norm == normalize_text("Acoes"):
                break
            if re.fullmatch(r"[0-9.]+(?:,[0-9]+)?", line):
                values.append(line)
            if len(values) == len(DERIVATIVE_PERIODS):
                break
        return [{"Período": period, "Contratos": value} for period, value in zip(DERIVATIVE_PERIODS, values)]

    return {
        "with_minis": extract_block("Total com minis"),
        "without_minis": extract_block("Total sem minis"),
    }


def build_page_one_data(markdown: str) -> dict[str, Any]:
    tables = [sanitize_table(table) for table in extract_markdown_tables(markdown)]
    if len(tables) < 3:
        raise ValueError("Page 1 markdown did not contain the expected summary tables.")

    header_table, equities_table, averages_table = tables[:3]
    ibov_close, ibov_change = header_table.headers[0], header_table.headers[1]

    derivatives = {row[0]: row[1] for row in header_table.rows if len(row) >= 2 and row[0]}
    equities_summary = {}
    if len(equities_table.headers) >= 2:
        equities_summary[equities_table.headers[0]] = equities_table.headers[1]
    for row in equities_table.rows:
        if len(row) >= 2 and row[0]:
            equities_summary[row[0]] = row[1]

    equities_averages = []
    for row in averages_table.rows:
        if len(row) < 3:
            continue
        equities_averages.append(
            {
                "Período": row[0],
                "Negócios": row[1],
                "Volume (R$ milhões)": row[2],
            }
        )

    derivative_averages = parse_derivatives_averages(markdown)
    title_match = re.search(r"##\s+REFERENTE A (.+)", markdown)
    bulletin_ref = title_match.group(0).replace("## ", "").strip() if title_match else "Boletim Diario do Mercado"

    return {
        "bulletin": bulletin_ref,
        "ibovespa_close": ibov_close.replace("Fechamento do IBOVESPA:", "").strip(),
        "ibovespa_change": ibov_change,
        "equities_traded_volume": lookup_value(equities_summary, "Volume negociado"),
        "equities_trade_count": lookup_value(equities_summary, "Quantidade de negócios"),
        "equities_daily_averages": equities_averages,
        "derivatives_with_minis_total": lookup_value(derivatives, "Total com minis"),
        "derivatives_without_minis_total": lookup_value(derivatives, "Total sem minis"),
        "derivatives_daily_averages": derivative_averages,
    }


def build_market_movers_data(markdown: str) -> dict[str, Any]:
    ibov_gainers = find_section_table(markdown, SECTION_IBOV_GAINERS)
    ibov_losers = find_section_table(markdown, "Acoes do IBOVESPA - maiores baixas")
    term_most_traded = find_section_table(markdown, SECTION_TERM_MOST_TRADED)
    cash_most_traded = find_section_table(markdown, "Acoes mais negociadas - a vista")
    call_options = find_section_table(markdown, "Acoes mais negociadas - opcoes de compra")
    put_options = find_section_table(markdown, "Acoes mais negociadas - opcoes de venda")
    cash_gainers = find_section_table(markdown, SECTION_CASH_GAINERS)
    cash_losers = find_section_table(markdown, "Mercado a vista - maiores baixas")

    required_tables = [ibov_gainers, ibov_losers, term_most_traded, cash_most_traded, call_options, put_options, cash_gainers, cash_losers]
    if any(table is None for table in required_tables):
        raise ValueError("Pages 2160-2161 markdown is missing one or more curated sections.")

    ibov_gainers_rows = [{"Ticker": row[0], "Preço (R$)": row[1], "Variação (%)": format_signed_percent(row[2], "+")} for row in ibov_gainers.rows if len(row) >= 3]
    ibov_losers_rows = [{"Ticker": row[0], "Tipo": row[1], "Variação (%)": format_signed_percent(row[2], "-")} for row in ibov_losers.rows if len(row) >= 3]
    term_rows = [{"Ticker": row[0], "Tipo": row[1], "Volume (R$ mil)": row[2], "Participação (%)": row[4]} for row in term_most_traded.rows if len(row) >= 5]
    cash_most_traded_rows = [{"Ticker": row[0], "Tipo": row[1], "Participação (%)": row[2]} for row in cash_most_traded.rows if len(row) >= 3 and row[2] != "-"]
    call_option_rows = [{"Opção": row[0], "Vencimento": row[1], "Exercício (R$)": row[3], "Volume (R$ mil)": row[4], "Participação (%)": row[5]} for row in call_options.rows if len(row) >= 6]
    put_option_rows = [{"Opção": row[0], "Vencimento": row[1], "Exercício (R$)": row[3], "Volume (R$ mil)": row[4], "Participação (%)": row[5]} for row in put_options.rows if len(row) >= 6]
    cash_gainers_rows = [{"Ticker": row[0], "Tipo": row[1], "Preço (R$)": row[2], "Variação (%)": format_signed_percent(row[3], "+")} for row in cash_gainers.rows if len(row) >= 4]
    cash_losers_rows = [{"Ticker": row[0], "Tipo": row[1], "Variação (%)": format_signed_percent(row[2], "-")} for row in cash_losers.rows if len(row) >= 3]

    return {
        "ibovespa_top_gainers": ibov_gainers_rows,
        "ibovespa_top_losers": ibov_losers_rows,
        "term_most_traded": term_rows,
        "cash_market_most_traded": cash_most_traded_rows,
        "call_options_most_traded": call_option_rows,
        "put_options_most_traded": put_option_rows,
        "cash_market_top_gainers": cash_gainers_rows,
        "cash_market_top_losers": cash_losers_rows,
    }


def render_table(title: str, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return f"<section class='panel'><h3>{escape(title)}</h3><p>No safe rows extracted.</p></section>"
    headers = list(rows[0].keys())
    header_html = "".join(f"<th>{escape(header)}</th>" for header in headers)
    body_html = "".join("<tr>" + "".join(f"<td>{escape(str(row.get(header, '')))}</td>" for header in headers) + "</tr>" for row in rows)
    return f"<section class='panel'><h3>{escape(title)}</h3><div class='table-wrap'><table><thead><tr>{header_html}</tr></thead><tbody>{body_html}</tbody></table></div></section>"


def render_metric_card(label: str, value: str) -> str:
    return f"<article class='metric-card'><span>{escape(label)}</span><strong>{escape(value)}</strong></article>"


def parse_br_number(value: str) -> float:
    cleaned = re.sub(r"[^0-9,.-]", "", value).strip()
    if not cleaned:
        return 0.0
    cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def render_svg_bar_chart(title: str, rows: list[dict[str, Any]], label_key: str, value_key: str, tone: str = "teal") -> str:
    if not rows:
        return f"<section class='panel'><h3>{escape(title)}</h3><p>No chart data available.</p></section>"

    chart_rows = []
    for row in rows:
        label = str(row.get(label_key, ""))
        raw_value = str(row.get(value_key, "0"))
        value = abs(parse_br_number(raw_value))
        chart_rows.append((label, raw_value, value))

    max_value = max((value for _, _, value in chart_rows), default=1.0) or 1.0
    width = 640
    height = 280
    left = 56
    right = 18
    top = 22
    bottom = 54
    plot_width = width - left - right
    plot_height = height - top - bottom
    bar_gap = 12
    bar_count = max(len(chart_rows), 1)
    slot_width = plot_width / bar_count
    bar_width = max(18.0, slot_width - bar_gap)

    bars = []
    labels = []
    values = []
    for index, (label, raw_value, value) in enumerate(chart_rows):
        bar_height = 0 if max_value == 0 else (value / max_value) * plot_height
        x = left + index * slot_width + (slot_width - bar_width) / 2
        y = top + plot_height - bar_height
        bars.append(f"<rect x='{x:.2f}' y='{y:.2f}' width='{bar_width:.2f}' height='{bar_height:.2f}' rx='8' class='chart-bar {tone}' />")
        labels.append(f"<text x='{x + bar_width / 2:.2f}' y='{height - 24:.2f}' text-anchor='middle' class='chart-axis-label'>{escape(label)}</text>")
        values.append(f"<text x='{x + bar_width / 2:.2f}' y='{max(y - 8, 14):.2f}' text-anchor='middle' class='chart-value-label'>{escape(raw_value)}</text>")

    grid = []
    for step in range(5):
        y = top + (plot_height / 4) * step
        grid.append(f"<line x1='{left}' y1='{y:.2f}' x2='{width - right}' y2='{y:.2f}' class='chart-grid' />")

    svg = f"""
    <svg viewBox='0 0 {width} {height}' class='chart-svg' role='img' aria-label='{escape(title)}'>
      {''.join(grid)}
      {''.join(bars)}
      {''.join(values)}
      {''.join(labels)}
    </svg>
    """
    return f"<section class='panel'><h3>{escape(title)}</h3><div class='chart-shell'>{svg}</div></section>"


def render_svg_diverging_chart(title: str, positive_rows: list[dict[str, Any]], negative_rows: list[dict[str, Any]], label_key: str, value_key: str) -> str:
    rows = []
    for row in positive_rows:
        rows.append((str(row.get(label_key, "")), str(row.get(value_key, "0")), parse_br_number(str(row.get(value_key, "0")))))
    for row in negative_rows:
        value = -abs(parse_br_number(str(row.get(value_key, "0"))))
        rows.append((str(row.get(label_key, "")), str(row.get(value_key, "0")), value))

    if not rows:
        return f"<section class='panel'><h3>{escape(title)}</h3><p>No chart data available.</p></section>"

    width = 760
    height = 340
    left = 74
    right = 24
    top = 28
    bottom = 60
    plot_width = width - left - right
    plot_height = height - top - bottom
    zero_y = top + plot_height / 2
    max_abs = max((abs(value) for _, _, value in rows), default=1.0) or 1.0
    slot_width = plot_width / max(len(rows), 1)
    bar_width = max(18.0, slot_width - 10)

    grid = []
    for step in range(5):
        y = top + (plot_height / 4) * step
        grid.append(f"<line x1='{left}' y1='{y:.2f}' x2='{width - right}' y2='{y:.2f}' class='chart-grid' />")
    grid.append(f"<line x1='{left}' y1='{zero_y:.2f}' x2='{width - right}' y2='{zero_y:.2f}' class='chart-zero' />")

    bars = []
    labels = []
    values = []
    max_bar_height = plot_height / 2 - 10
    for index, (label, raw_value, value) in enumerate(rows):
        x = left + index * slot_width + (slot_width - bar_width) / 2
        bar_height = (abs(value) / max_abs) * max_bar_height
        if value >= 0:
            y = zero_y - bar_height
            klass = 'rose'
            value_y = max(y - 8, 14)
        else:
            y = zero_y
            klass = 'gold'
            value_y = min(y + bar_height + 16, height - 18)
        bars.append(f"<rect x='{x:.2f}' y='{y:.2f}' width='{bar_width:.2f}' height='{bar_height:.2f}' rx='8' class='chart-bar {klass}' />")
        labels.append(f"<text x='{x + bar_width / 2:.2f}' y='{height - 24:.2f}' text-anchor='middle' class='chart-axis-label'>{escape(label)}</text>")
        values.append(f"<text x='{x + bar_width / 2:.2f}' y='{value_y:.2f}' text-anchor='middle' class='chart-value-label'>{escape(raw_value)}</text>")

    svg = f"""
    <svg viewBox='0 0 {width} {height}' class='chart-svg' role='img' aria-label='{escape(title)}'>
      {''.join(grid)}
      {''.join(bars)}
      {''.join(values)}
      {''.join(labels)}
    </svg>
    """
    legend = "<div class='chart-legend'><span><i class='legend-swatch rose'></i>Altas</span><span><i class='legend-swatch gold'></i>Baixas</span></div>"
    return f"<section class='panel'><h3>{escape(title)}</h3>{legend}<div class='chart-shell'>{svg}</div></section>"


def render_svg_line_chart(title: str, left_rows: list[dict[str, Any]], right_rows: list[dict[str, Any]], label_key: str, value_key: str, left_label: str, right_label: str) -> str:
    if not left_rows or not right_rows:
        return f"<section class='panel'><h3>{escape(title)}</h3><p>No chart data available.</p></section>"

    combined = []
    for left_row, right_row in zip(left_rows, right_rows):
        combined.append(
            {
                "label": str(left_row.get(label_key, right_row.get(label_key, ""))),
                "left_raw": str(left_row.get(value_key, "0")),
                "right_raw": str(right_row.get(value_key, "0")),
                "left": parse_br_number(str(left_row.get(value_key, "0"))),
                "right": parse_br_number(str(right_row.get(value_key, "0"))),
            }
        )

    width = 760
    height = 320
    left = 62
    right = 24
    top = 24
    bottom = 58
    plot_width = width - left - right
    plot_height = height - top - bottom
    max_value = max((max(item['left'], item['right']) for item in combined), default=1.0) or 1.0
    step_x = plot_width / max(len(combined) - 1, 1)

    def point_path(key: str) -> tuple[str, list[str], list[str]]:
        points = []
        circles = []
        labels = []
        color_class = 'teal' if key == 'left' else 'gold'
        for index, item in enumerate(combined):
            x = left + index * step_x
            y = top + plot_height - ((item[key] / max_value) * plot_height)
            points.append(f"{x:.2f},{y:.2f}")
            circles.append(f"<circle cx='{x:.2f}' cy='{y:.2f}' r='4.5' class='chart-dot {color_class}' />")
            labels.append(f"<text x='{x:.2f}' y='{height - 22:.2f}' text-anchor='middle' class='chart-axis-label'>{escape(item['label'])}</text>")
        return ' '.join(points), circles, labels

    left_points, left_circles, axis_labels = point_path('left')
    right_points, right_circles, _ = point_path('right')
    grid = []
    axis_values = []
    for step in range(5):
        y = top + (plot_height / 4) * step
        grid_value = max_value * (1 - step / 4)
        grid.append(f"<line x1='{left}' y1='{y:.2f}' x2='{width - right}' y2='{y:.2f}' class='chart-grid' />")
        axis_values.append(f"<text x='{left - 10:.2f}' y='{y + 4:.2f}' text-anchor='end' class='chart-axis-value'>{grid_value:,.0f}</text>")

    legend = (
        f"<div class='chart-legend'><span><i class='legend-swatch teal'></i>{escape(left_label)}</span>"
        f"<span><i class='legend-swatch gold'></i>{escape(right_label)}</span></div>"
    )
    svg = f"""
    <svg viewBox='0 0 {width} {height}' class='chart-svg' role='img' aria-label='{escape(title)}'>
      {''.join(grid)}
      {''.join(axis_values)}
      <polyline points='{left_points}' fill='none' class='chart-line teal-stroke' />
      <polyline points='{right_points}' fill='none' class='chart-line gold-stroke' />
      {''.join(left_circles)}
      {''.join(right_circles)}
      {''.join(axis_labels)}
    </svg>
    """
    return f"<section class='panel'><h3>{escape(title)}</h3>{legend}<div class='chart-shell'>{svg}</div></section>"


def render_dashboard(page_one: dict[str, Any], movers: dict[str, Any], movers_tab_label: str = "Páginas 2160-2161") -> str:
    market_header = [
        render_metric_card("Fechamento do IBOVESPA", page_one["ibovespa_close"]),
        render_metric_card("Variação do IBOVESPA", page_one["ibovespa_change"]),
    ]
    equities_cards = [
        render_metric_card("Volume negociado em ações", page_one["equities_traded_volume"]),
        render_metric_card("Quantidade de negócios", page_one["equities_trade_count"]),
    ]
    derivatives_cards = [
        render_metric_card("Derivativos total com minis", page_one["derivatives_with_minis_total"]),
        render_metric_card("Derivativos total sem minis", page_one["derivatives_without_minis_total"]),
    ]

    equities_table = render_table("Ações: médias diárias", page_one["equities_daily_averages"])
    deriv_with_table = render_table("Derivativos: médias diárias com minis", page_one["derivatives_daily_averages"]["with_minis"])
    deriv_without_table = render_table("Derivativos: médias diárias sem minis", page_one["derivatives_daily_averages"]["without_minis"])

    ibov_gainers_table = render_table("Ações do IBOVESPA - maiores altas", movers["ibovespa_top_gainers"])
    ibov_losers_table = render_table("Ações do IBOVESPA - maiores baixas", movers["ibovespa_top_losers"])
    term_table = render_table("Ações mais negociadas - a termo", movers["term_most_traded"])
    cash_most_traded_table = render_table("Ações mais negociadas - à vista", movers["cash_market_most_traded"])
    call_options_table = render_table("Ações mais negociadas - opções de compra", movers["call_options_most_traded"])
    put_options_table = render_table("Ações mais negociadas - opções de venda", movers["put_options_most_traded"])
    cash_gainers_table = render_table("Mercado à vista - maiores altas", movers["cash_market_top_gainers"])
    cash_losers_table = render_table("Mercado à vista - maiores baixas", movers["cash_market_top_losers"])

    ibov_chart = render_svg_diverging_chart("Maiores altas e baixas do IBOVESPA", movers["ibovespa_top_gainers"][:5], movers["ibovespa_top_losers"][:5], "Ticker", "Variação (%)")
    cash_chart = render_svg_bar_chart("Maiores baixas do mercado à vista", movers["cash_market_top_losers"][:5], "Ticker", "Variação (%)", tone="gold")
    traded_chart = render_svg_bar_chart("Participação das ações mais negociadas à vista", movers["cash_market_most_traded"], "Ticker", "Participação (%)", tone="teal")

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Dashboard Boletim Diário B3</title>
  <style>
    :root {{ --bg:#f3efe5; --paper:#fffaf0; --ink:#1d2a33; --muted:#5e6b73; --line:#d8cdb9; --shadow:0 18px 40px rgba(29,42,51,.08); --teal:#0e6a61; --inkbar:#334f66; --rose:#b44d6e; --gold:#c38a2e; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:Georgia, 'Times New Roman', serif; background:radial-gradient(circle at top, #fffdf7, var(--bg)); color:var(--ink); }}
    .shell {{ max-width:1280px; margin:0 auto; padding:32px 20px 56px; }}
    .hero {{ background:linear-gradient(135deg, rgba(14,106,97,.95), rgba(20,58,86,.92)); color:white; border-radius:24px; padding:28px; box-shadow:var(--shadow); }}
    .hero p {{ margin:8px 0 0; max-width:760px; color:rgba(255,255,255,.85); }}
    .tab-bar {{ display:flex; gap:10px; margin:22px 0 18px; flex-wrap:wrap; }}
    .tab-button {{ border:1px solid var(--line); background:rgba(255,250,240,.78); color:var(--ink); border-radius:999px; padding:10px 16px; cursor:pointer; font:inherit; }}
    .tab-button.active {{ background:var(--ink); color:white; border-color:var(--ink); }}
    .tab-panel {{ display:none; }}
    .tab-panel.active {{ display:block; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(180px, 1fr)); gap:14px; margin:0 0 18px; }}
    .metric-card {{ background:var(--paper); border:1px solid var(--line); border-radius:18px; padding:18px; box-shadow:var(--shadow); }}
    .metric-card span {{ display:block; font-size:.86rem; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; }}
    .metric-card strong {{ display:block; margin-top:8px; font-size:1.4rem; }}
    .panel {{ background:rgba(255,250,240,.92); border:1px solid var(--line); border-radius:20px; padding:18px; margin:0 0 16px; box-shadow:var(--shadow); }}
    .panel h2, .panel h3 {{ margin-top:0; }}
    .table-wrap {{ overflow-x:auto; }}
    table {{ width:100%; border-collapse:collapse; min-width:620px; }}
    th, td {{ padding:10px 12px; border-bottom:1px solid rgba(216,205,185,.7); text-align:left; }}
    th {{ font-size:.84rem; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }}
    .chart-shell {{ overflow-x:auto; }}
    .chart-svg {{ width:100%; height:auto; display:block; }}
    .chart-grid {{ stroke:#deceb7; stroke-width:1; }}
    .chart-zero {{ stroke:#8b7e6a; stroke-width:1.5; stroke-dasharray:4 4; }}
    .chart-bar.teal {{ fill:var(--teal); }}
    .chart-bar.ink {{ fill:var(--inkbar); }}
    .chart-bar.rose {{ fill:var(--rose); }}
    .chart-bar.gold {{ fill:var(--gold); }}
    .chart-axis-label {{ fill:var(--muted); font-size:9px; }}
    .chart-axis-value {{ fill:var(--muted); font-size:10px; }}
    .chart-value-label {{ fill:var(--ink); font-size:10px; }}
    .chart-line {{ stroke-width:4; stroke-linecap:round; stroke-linejoin:round; }}
    .teal-stroke {{ stroke:var(--teal); }}
    .gold-stroke {{ stroke:var(--gold); }}
    .chart-dot.teal {{ fill:var(--teal); }}
    .chart-dot.gold {{ fill:var(--gold); }}
    .chart-legend {{ display:flex; gap:16px; margin:0 0 12px; color:var(--muted); font-size:.9rem; }}
    .legend-swatch {{ display:inline-block; width:12px; height:12px; border-radius:999px; margin-right:6px; vertical-align:middle; }}
    .legend-swatch.teal {{ background:var(--teal); }}
    .legend-swatch.gold {{ background:var(--gold); }}
    .legend-swatch.rose {{ background:var(--rose); }}
    @media (max-width:720px) {{ .hero {{ padding:22px; }} .shell {{ padding:18px 14px 40px; }} }}
  </style>
</head>
<body>
  <div class="shell">
    <header class="hero">
      <h1>Dashboard Boletim Diário B3</h1>
      <p>{escape(page_one['bulletin'])}</p>
    </header>
    <div class="tab-bar">
      <button class="tab-button active" data-tab="overview">Página 1</button>
      <button class="tab-button" data-tab="movers">{escape(movers_tab_label)}</button>
      <button class="tab-button" data-tab="visuals">Visualizações</button>
    </div>
    <section class="tab-panel active" id="overview">
      <section class="panel">
        <h2>Visão geral do mercado</h2>
        <div class="grid">{''.join(market_header)}</div>
      </section>
      <section class="panel">
        <h2>Ações</h2>
        <div class="grid">{''.join(equities_cards)}</div>
        {equities_table}
      </section>
      <section class="panel">
        <h2>Derivativos</h2>
        <div class="grid">{''.join(derivatives_cards)}</div>
        {deriv_with_table}
        {deriv_without_table}
      </section>
    </section>
    <section class="tab-panel" id="movers">
      {ibov_gainers_table}
      {ibov_losers_table}
      {term_table}
      {cash_most_traded_table}
      {call_options_table}
      {put_options_table}
      {cash_gainers_table}
      {cash_losers_table}
    </section>
    <section class="tab-panel" id="visuals">
      {render_svg_bar_chart("Volume de ações por período", page_one["equities_daily_averages"], "Período", "Volume (R$ milhões)", tone="teal")}
      {render_svg_bar_chart("Negócios de ações por período", page_one["equities_daily_averages"], "Período", "Negócios", tone="ink")}
      {render_svg_line_chart(
            "Contratos de derivativos: com minis vs sem minis",
            page_one["derivatives_daily_averages"]["with_minis"],
            page_one["derivatives_daily_averages"]["without_minis"],
            "Período",
            "Contratos",
            "Com minis",
            "Sem minis",
        )}
      {ibov_chart}
      {cash_chart}
      {traded_chart}
    </section>
  </div>
  <script>
    const buttons = document.querySelectorAll('.tab-button');
    const panels = document.querySelectorAll('.tab-panel');
    buttons.forEach((button) => {{
      button.addEventListener('click', () => {{
        buttons.forEach((item) => item.classList.remove('active'));
        panels.forEach((panel) => panel.classList.remove('active'));
        button.classList.add('active');
        document.getElementById(button.dataset.tab).classList.add('active');
      }});
    }});
  </script>
</body>
</html>
"""


def build_dashboard_data(page_one_markdown_path: Path = DEFAULT_PAGE_1_MARKDOWN, movers_markdown_path: Path = DEFAULT_MOVERS_MARKDOWN) -> dict[str, Any]:
    page_one_markdown = load_markdown(page_one_markdown_path)
    movers_markdown = load_markdown(movers_markdown_path)
    return {"page_one": build_page_one_data(page_one_markdown), "market_movers": build_market_movers_data(movers_markdown)}


def infer_movers_tab_label(movers_markdown_path: Path) -> str:
    match = re.search(r"_pages_(\d+)_(\d+)\.md$", movers_markdown_path.name)
    if match:
        return f"Páginas {match.group(1)}-{match.group(2)}"
    return "Páginas selecionadas"


def main() -> None:
    parser = argparse.ArgumentParser(description="Renderiza o dashboard HTML a partir dos markdowns extraídos do BDI.")
    parser.add_argument("--page1", type=Path, default=DEFAULT_PAGE_1_MARKDOWN, help="Markdown da página 1.")
    parser.add_argument("--movers", type=Path, default=DEFAULT_MOVERS_MARKDOWN, help="Markdown das páginas de maiores altas e baixas.")
    parser.add_argument("--name", default=DEFAULT_DASHBOARD_NAME, help="Nome-base dos arquivos de saída em outputs/.")
    args = parser.parse_args()

    dashboard_json = OUTPUT_DIR / f"{args.name}_data.json"
    dashboard_html = OUTPUT_DIR / f"{args.name}.html"

    dashboard_data = build_dashboard_data(page_one_markdown_path=args.page1, movers_markdown_path=args.movers)
    movers_tab_label = infer_movers_tab_label(args.movers)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    dashboard_json.write_text(json.dumps(dashboard_data, indent=2, ensure_ascii=False), encoding="utf-8")
    dashboard_html.write_text(render_dashboard(dashboard_data["page_one"], dashboard_data["market_movers"], movers_tab_label=movers_tab_label), encoding="utf-8")
    print(f"Dashboard data written to: {dashboard_json}")
    print(f"Dashboard HTML written to: {dashboard_html}")


if __name__ == "__main__":
    main()
