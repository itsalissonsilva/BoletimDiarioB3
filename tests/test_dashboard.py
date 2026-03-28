import unittest

from financial_docling.dashboard import build_market_movers_data, build_page_one_data


PAGE_ONE_MARKDOWN = """
## REFERENTE A QUARTA-FEIRA - 11 DE MARÇO DE 2026 - Nº 47

| Fechamento do IBOVESPA: 183.969,00   | +0,28%     |
|--------------------------------------|------------|
| Derivativos                          |            |
| Total com minis                      | 71.330.535 |
| Total sem minis                      | 48.472.366 |

| Volume negociado   | 26.460.124.935 |
|--------------------|----------------|
| Quantidade de negócios | 3.240.000   |

| Período          | Negócios  | Volume (R$ milhões) |
|------------------|-----------|---------------------|
| Dia              | 3.240.000 | 26.460,12           |
| Mês              | 4.100.000 | 35.000,00           |

## Derivativos

Médias diárias de contratos negociados.

Total com minis
71.330.535
66.298.400
63.053.441
67.454.132
52.325.025
67.454.132
50.458.007
67.454.132
49.163.414

Total sem minis
48.472.366
40.314.229
42.292.690
46.089.030
33.488.622
46.089.030
32.487.378
46.089.030
31.961.296
"""


MOVERS_MARKDOWN = """
## Ações do IBOVESPA - maiores altas
| Ação   | Preço (R$) | Oscilação (%) |
|--------|------------|---------------|
| PETR3  | 40,00      | 2,50↑         |

## Ações do IBOVESPA - maiores baixas
| Ação   | Tipo   | Oscilação (%) |
|--------|--------|---------------|
| RAIZ4  | ON NM  | 3,10↓         |

## Ações mais negociadas - a termo
| Ação   | Tipo  | Volume (R$ mil) | Extra | Participação (%) |
|--------|-------|-----------------|-------|------------------|
| VALE3  | ON NM | 120.000         | x     | 12,5             |

## Ações mais negociadas - à vista
| Ação   | Tipo   | Participação (%) |
|--------|--------|------------------|
| PETR4  | PN N2  | 11,75            |

## Ações mais negociadas - opções de compra
| Opções  | Vencimento | Ignorar | Exercício (R$) | Volume (R$ mil) | Participação (%) |
|---------|------------|---------|----------------|-----------------|------------------|
| PETRE49 | mai/2026   | -       | 49,50          | 12.178          | 1,06             |

## Ações mais negociadas - opções de venda
| Opções  | Vencimento | Ignorar | Exercício (R$) | Volume (R$ mil) | Participação (%) |
|---------|------------|---------|----------------|-----------------|------------------|
| BBDCP201| abr/2026   | -       | 19,76          | 10.705          | 0,93             |

## Mercado à vista - maiores altas
| Ação   | Tipo   | Preço (R$) | Oscilação (%) |
|--------|--------|------------|---------------|
| O2NS34 | DRN    | 12,34      | 8,50↑         |

## Mercado à vista - maiores baixas
| Ação   | Tipo   | Oscilação (%) |
|--------|--------|---------------|
| ONCO11 | CI     | 9,10↓         |
"""


class DashboardTests(unittest.TestCase):
    def test_build_page_one_data(self) -> None:
        data = build_page_one_data(PAGE_ONE_MARKDOWN)

        self.assertEqual(data["ibovespa_close"], "183.969,00")
        self.assertEqual(data["ibovespa_change"], "+0,28%")
        self.assertEqual(data["equities_traded_volume"], "26.460.124.935")
        self.assertEqual(data["derivatives_with_minis_total"], "71.330.535")
        self.assertEqual(data["derivatives_daily_averages"]["with_minis"][0]["Contratos"], "71.330.535")

    def test_build_market_movers_data(self) -> None:
        data = build_market_movers_data(MOVERS_MARKDOWN)

        self.assertEqual(data["ibovespa_top_gainers"][0]["Ticker"], "PETR3")
        self.assertEqual(data["ibovespa_top_losers"][0]["Ticker"], "RAIZ4")
        self.assertEqual(data["cash_market_top_gainers"][0]["Ticker"], "O2NS34")
        self.assertEqual(data["cash_market_top_losers"][0]["Ticker"], "ONCO11")

if __name__ == "__main__":
    unittest.main()
