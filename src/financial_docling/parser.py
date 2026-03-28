from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "outputs"

BDI_HEADER_HINTS = {
    "ticker": ["codigo", "codigo de negociacao", "cod. negociacao", "negociacao", "ticker"],
    "name": ["nome", "especificacao", "especificacao do titulo", "empresa", "ativo"],
    "market": ["tipo mercado", "mercado"],
    "open": ["abertura", "preco abertura"],
    "high": ["maximo", "preco maximo"],
    "low": ["minimo", "preco minimo"],
    "average": ["medio", "preco medio"],
    "close": ["ultimo", "fechamento", "preco ultimo", "ultimo preco"],
    "change_pct": ["oscilacao", "variacao"],
    "best_bid": ["melhor oferta de compra", "compra"],
    "best_ask": ["melhor oferta de venda", "venda"],
    "trade_count": ["numero de negocios", "negocios", "numero"],
    "quantity": ["quantidade", "titulos", "papeis"],
    "financial_volume": ["volume", "financeiro", "volume financeiro", "volume total"],
    "strike": ["exercicio", "preco de exercicio"],
    "expiration": ["vencimento"],
}


@dataclass
class MarkdownTable:
    headers: list[str]
    rows: list[list[str]]


@dataclass
class ParsedDocument:
    source_path: Path
    markdown: str
    tables: list[MarkdownTable]
    normalized_records: list[dict[str, Any]]


@dataclass
class PageSelection:
    start: int
    end: int
    zero_based: bool = False

    @property
    def docling_range(self) -> tuple[int, int]:
        # Docling page_range is 1-based with an exclusive end bound across the
        # versions we are targeting here.
        if self.zero_based:
            return (self.start, self.end + 1)
        return (self.start, self.end + 1)

    @property
    def label(self) -> str:
        return f"pages_{self.start}_{self.end}"


def normalize_text(value: str) -> str:
    value = value.strip().lower()
    value = unicodedata.normalize("NFKD", value)
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(r"\s+", " ", value)
    return value


def slugify_header(value: str) -> str:
    value = normalize_text(value)
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_")


def validate_pdf_file(source_path: Path) -> None:
    if not source_path.exists():
        raise FileNotFoundError(f"Input file not found: {source_path}")

    with source_path.open("rb") as file_handle:
        start = file_handle.read(8)
        file_handle.seek(max(0, source_path.stat().st_size - 2048))
        end = file_handle.read()

    if not start.startswith(b"%PDF-"):
        raise ValueError(f"{source_path.name} is not a valid PDF file.")

    if b"%%EOF" not in end:
        raise ValueError(
            f"{source_path.name} looks incomplete or truncated. Download it again before running Docling."
        )


def extract_markdown_tables(markdown: str) -> list[MarkdownTable]:
    tables: list[MarkdownTable] = []
    current_block: list[str] = []

    def flush() -> None:
        nonlocal current_block
        if len(current_block) < 2:
            current_block = []
            return

        lines = [line.strip() for line in current_block if line.strip()]
        if len(lines) < 2:
            current_block = []
            return

        headers = [cell.strip() for cell in lines[0].strip("|").split("|")]
        rows: list[list[str]] = []
        for line in lines[1:]:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if cells and all(re.fullmatch(r"[:\- ]+", cell) for cell in cells):
                continue
            if len(cells) == len(headers):
                rows.append(cells)

        if headers and rows:
            tables.append(MarkdownTable(headers=headers, rows=rows))
        current_block = []

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("|") and line.count("|") >= 2:
            current_block.append(line)
        else:
            flush()
    flush()
    return tables


def parse_br_number(value: str) -> float | None:
    cleaned = value.strip()
    if not cleaned:
        return None

    cleaned = cleaned.replace("R$", "").replace("$", "")
    cleaned = cleaned.replace("%", "")
    cleaned = cleaned.replace(".", "").replace(",", ".")
    cleaned = re.sub(r"[^0-9.+-]", "", cleaned)
    if cleaned in {"", ".", "+", "-"}:
        return None

    try:
        return float(cleaned)
    except ValueError:
        return None


def map_headers(headers: list[str]) -> dict[str, int]:
    mapped: dict[str, int] = {}
    normalized_headers = [normalize_text(header) for header in headers]

    for canonical_name, hints in BDI_HEADER_HINTS.items():
        for index, header in enumerate(normalized_headers):
            if any(hint in header for hint in hints):
                mapped[canonical_name] = index
                break
    return mapped


def select_bdi_tables(tables: list[MarkdownTable]) -> list[tuple[MarkdownTable, dict[str, int]]]:
    selected: list[tuple[MarkdownTable, dict[str, int]]] = []
    for table in tables:
        header_map = map_headers(table.headers)
        score = len(header_map)
        if score >= 4 and any(key in header_map for key in ("ticker", "name", "close", "financial_volume")):
            selected.append((table, header_map))
    return selected


def normalize_bdi_records(tables: list[MarkdownTable]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    for table, header_map in select_bdi_tables(tables):
        for row in table.rows:
            record: dict[str, Any] = {
                "raw": {slugify_header(header): value for header, value in zip(table.headers, row)},
            }
            for canonical_name, index in header_map.items():
                if index < len(row):
                    record[canonical_name] = row[index]

            label = record.get("ticker") or record.get("name")
            if not label:
                continue

            for numeric_field in (
                "open",
                "high",
                "low",
                "average",
                "close",
                "change_pct",
                "best_bid",
                "best_ask",
                "trade_count",
                "quantity",
                "financial_volume",
                "strike",
            ):
                if numeric_field in record:
                    record[f"{numeric_field}_value"] = parse_br_number(str(record[numeric_field]))

            records.append(record)

    return records


def clean_for_json(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, dict):
        return {key: clean_for_json(val) for key, val in value.items()}
    if isinstance(value, list):
        return [clean_for_json(item) for item in value]
    return value


def top_records(records: list[dict[str, Any]], field: str, limit: int = 10, reverse: bool = True) -> list[dict[str, Any]]:
    candidates = [record for record in records if isinstance(record.get(field), (int, float))]
    sorted_records = sorted(candidates, key=lambda item: item[field], reverse=reverse)
    result = []
    for record in sorted_records[:limit]:
        result.append(
            {
                "ticker": record.get("ticker"),
                "name": record.get("name"),
                field: record.get(field),
                "close_value": record.get("close_value"),
                "financial_volume_value": record.get("financial_volume_value"),
            }
        )
    return result


def build_bdi_summary(records: list[dict[str, Any]], tables: list[MarkdownTable]) -> dict[str, Any]:
    headers_seen = [table.headers for table in tables]
    return {
        "table_count": len(tables),
        "record_count": len(records),
        "detected_headers": headers_seen[:10],
        "top_gainers": top_records(records, "change_pct_value", limit=10, reverse=True),
        "top_losers": top_records(records, "change_pct_value", limit=10, reverse=False),
        "most_traded_by_trades": top_records(records, "trade_count_value", limit=10, reverse=True),
        "most_traded_by_quantity": top_records(records, "quantity_value", limit=10, reverse=True),
        "highest_financial_volume": top_records(records, "financial_volume_value", limit=10, reverse=True),
    }


def resolve_page_selection(page_start: int | None, page_end: int | None) -> PageSelection | None:
    if page_start is None and page_end is None:
        return None
    if page_start is None or page_end is None:
        raise ValueError("Provide both --page-start and --page-end together.")
    if page_start < 1 or page_end < 1:
        raise ValueError("Page numbers must be 1-based positive integers.")
    if page_end < page_start:
        raise ValueError("--page-end must be greater than or equal to --page-start.")
    return PageSelection(start=page_start, end=page_end)


def resolve_raw_page_selection(page_start: int | None, page_end: int | None) -> PageSelection | None:
    if page_start is None and page_end is None:
        return None
    if page_start is None or page_end is None:
        raise ValueError("Provide both --raw-page-start and --raw-page-end together.")
    if page_start < 0 or page_end < 0:
        raise ValueError("Raw page numbers must be zero-based non-negative integers.")
    if page_end < page_start:
        raise ValueError("--raw-page-end must be greater than or equal to --raw-page-start.")
    return PageSelection(start=page_start, end=page_end, zero_based=True)


def convert_document(source_path: Path, page_selection: PageSelection | None = None) -> ParsedDocument:
    validate_pdf_file(source_path)

    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    convert_kwargs: dict[str, Any] = {}
    if page_selection is not None:
        convert_kwargs["page_range"] = page_selection.docling_range

    result = converter.convert(str(source_path), **convert_kwargs)
    markdown = result.document.export_to_markdown()
    tables = extract_markdown_tables(markdown)
    normalized_records = normalize_bdi_records(tables)
    return ParsedDocument(
        source_path=source_path,
        markdown=markdown,
        tables=tables,
        normalized_records=normalized_records,
    )


def build_output_stem(source_path: Path, page_selection: PageSelection | None) -> str:
    if page_selection is None:
        return source_path.stem
    return f"{source_path.stem}_{page_selection.label}"


def write_outputs(document: ParsedDocument, page_selection: PageSelection | None = None) -> tuple[Path, Path, Path]:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = build_output_stem(document.source_path, page_selection)
    markdown_path = OUTPUT_DIR / f"{stem}.md"
    records_path = OUTPUT_DIR / f"{stem}_records.json"
    summary_path = OUTPUT_DIR / f"{stem}_summary.json"

    markdown_path.write_text(document.markdown, encoding="utf-8")
    records_path.write_text(
        json.dumps(clean_for_json(document.normalized_records), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    summary = build_bdi_summary(document.normalized_records, document.tables)
    summary_path.write_text(
        json.dumps(clean_for_json(summary), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return markdown_path, records_path, summary_path


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Parse a B3 BDI PDF with Docling and export structured summaries.")
    parser.add_argument(
        "source",
        nargs="?",
        default=str(DATA_DIR / "BDI_00_20260311.pdf"),
        help="Path to the B3 BDI PDF to parse.",
    )
    parser.add_argument("--page-start", type=int, help="First 1-based page to convert.")
    parser.add_argument("--page-end", type=int, help="Last 1-based page to convert.")
    parser.add_argument("--raw-page-start", type=int, help="First zero-based Docling page to convert.")
    parser.add_argument("--raw-page-end", type=int, help="Last zero-based Docling page to convert.")
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    source_path = Path(args.source).expanduser().resolve()
    page_selection = resolve_page_selection(args.page_start, args.page_end)
    raw_page_selection = resolve_raw_page_selection(args.raw_page_start, args.raw_page_end)
    if page_selection is not None and raw_page_selection is not None:
        raise ValueError("Use either --page-start/--page-end or --raw-page-start/--raw-page-end, not both.")
    page_selection = raw_page_selection or page_selection
    document = convert_document(source_path, page_selection=page_selection)
    markdown_path, records_path, summary_path = write_outputs(document, page_selection=page_selection)

    summary = build_bdi_summary(document.normalized_records, document.tables)
    print(f"Parsed: {source_path}")
    if page_selection is not None:
        print(f"Requested pages: {page_selection.start}-{page_selection.end}")
    print(f"Detected tables: {summary['table_count']}")
    print(f"Normalized records: {summary['record_count']}")
    print(f"Markdown written to: {markdown_path}")
    print(f"Records written to: {records_path}")
    print(f"Summary written to: {summary_path}")


if __name__ == "__main__":
    main()
