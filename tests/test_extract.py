import unittest

from financial_docling.parser import (
    build_bdi_summary,
    extract_markdown_tables,
    normalize_bdi_records,
    parse_br_number,
    resolve_raw_page_selection,
    resolve_page_selection,
)


SAMPLE_MARKDOWN = """
| Codigo de Negociacao | Nome | Abertura | Minimo | Maximo | Ultimo | Oscilacao | Numero de Negocios | Quantidade | Volume Financeiro |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PETR4 | Petrobras PN | 38,10 | 37,95 | 38,88 | 38,50 | 1,85 | 125.321 | 52.100.000 | 2.004.230.000,00 |
| VALE3 | Vale ON | 61,20 | 60,40 | 61,55 | 60,75 | -0,50 | 98.210 | 31.450.000 | 1.913.440.000,00 |
| ITUB4 | Itau Unibanco PN | 33,05 | 32,90 | 33,40 | 33,22 | 0,91 | 88.115 | 41.200.000 | 1.368.100.000,00 |
"""


class BdiParsingTests(unittest.TestCase):
    def test_extract_markdown_tables(self) -> None:
        tables = extract_markdown_tables(SAMPLE_MARKDOWN)

        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0].headers[0], "Codigo de Negociacao")
        self.assertEqual(tables[0].rows[0][0], "PETR4")

    def test_parse_br_number(self) -> None:
        self.assertEqual(parse_br_number("2.004.230.000,00"), 2004230000.0)
        self.assertEqual(parse_br_number("-0,50"), -0.5)
        self.assertIsNone(parse_br_number(""))

    def test_normalize_bdi_records(self) -> None:
        tables = extract_markdown_tables(SAMPLE_MARKDOWN)
        records = normalize_bdi_records(tables)

        self.assertEqual(records[0]["ticker"], "PETR4")
        self.assertEqual(records[0]["close_value"], 38.5)
        self.assertEqual(records[1]["change_pct_value"], -0.5)
        self.assertEqual(records[2]["trade_count_value"], 88115.0)

    def test_build_bdi_summary(self) -> None:
        tables = extract_markdown_tables(SAMPLE_MARKDOWN)
        records = normalize_bdi_records(tables)
        summary = build_bdi_summary(records, tables)

        self.assertEqual(summary["record_count"], 3)
        self.assertEqual(summary["top_gainers"][0]["ticker"], "PETR4")
        self.assertEqual(summary["top_losers"][0]["ticker"], "VALE3")
        self.assertEqual(summary["highest_financial_volume"][0]["ticker"], "PETR4")

    def test_resolve_page_selection(self) -> None:
        selection = resolve_page_selection(1046, 1048)

        self.assertIsNotNone(selection)
        self.assertEqual(selection.start, 1046)
        self.assertEqual(selection.end, 1048)
        self.assertEqual(selection.docling_range, (1046, 1049))

    def test_resolve_raw_page_selection(self) -> None:
        selection = resolve_raw_page_selection(0, 0)

        self.assertIsNotNone(selection)
        self.assertEqual(selection.start, 0)
        self.assertEqual(selection.end, 0)
        self.assertEqual(selection.docling_range, (0, 1))


if __name__ == "__main__":
    unittest.main()
