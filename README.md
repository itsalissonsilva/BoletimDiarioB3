# Boletim Diário B3

Projeto em Python para converter PDFs do Boletim Diário da B3 com Docling e gerar saídas em Markdown, JSON e HTML.

## Requisitos

- Python 3.11+
- `pip`

## Instalação

```bash
python -m pip install -e .
```

## Uso

Extrair páginas do PDF:

```bash
b3-parser data/BDI_00_20260311.pdf --page-start 1 --page-end 1
```

Gerar dashboard:

```bash
b3-dashboard
```

Os arquivos são gravados em `outputs/`.
