"""Clubtech-branded HTML for reports and statements, from the templates in pipeline/templates/.

Templates use string.Template ($name placeholders), so CSS braces need no escaping.
Callers escape every value they pass in; brand_page adds the shared CSS and the logo.
"""
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from pathlib import Path
from string import Template

TEMPLATES = Path(__file__).parent / "templates"


def amount(value, currency: str) -> str:
    """1,750,000 for IDR and LKR (no minor units in practice), 8,385.00 otherwise."""
    value = Decimal(value or 0)
    places = 0 if value == value.to_integral_value() and currency in {"IDR", "LKR"} else 2
    return f"{value:,.{places}f}"


def number(n) -> str:
    return f"{Decimal(n or 0):,}"


def notes_section(items: list[str], title: str = "Worth knowing") -> str:
    if not items:
        return ""
    lis = "".join(f"<li>{escape(n)}</li>" for n in items)
    return f'<section class="notes"><h2>{escape(title)}</h2><ul>{lis}</ul></section>'


def brand_page(template: str, **values) -> str:
    return Template((TEMPLATES / template).read_text()).substitute(
        brand_css=(TEMPLATES / "brand.css").read_text(),
        logo=(TEMPLATES / "clubtech-wordmark-white.svg").read_text(),
        generated_at=f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M}",
        **values,
    )
