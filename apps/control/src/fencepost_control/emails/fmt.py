"""Numbers, percentages, money and dates as each email language writes them.

Mirrors what the dashboard gets from Intl (``en-GB`` and ``de``): English
``12,400`` · ``59.7%`` · ``€79.00`` · ``12 Oct 2026``; German ``12.400`` ·
``59,7 %`` · ``79,00 €`` · ``12.10.2026``. Hand-rolled so the control plane
needs no ICU data.
"""

from datetime import date, datetime

_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# German percent signs and units are separated by a no-break space.
NBSP = " "


def number(value: float | int, locale: str = "en", decimals: int = 0) -> str:
    text = f"{value:,.{decimals}f}"
    if locale == "de":
        text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
    return text


def signed(value: float, locale: str = "en", decimals: int = 1) -> str:
    """``+4.1`` / ``-0.5`` (``+4,1`` in German)."""
    sign = "+" if value >= 0 else "-"
    return sign + number(abs(value), locale, decimals)


def percent(value: float, locale: str = "en", decimals: int = 1) -> str:
    """``value`` is already in percent (59.7 → ``59.7%`` / ``59,7 %``)."""
    text = number(value, locale, decimals)
    return f"{text}{NBSP}%" if locale == "de" else f"{text}%"


def ratio(value: float, locale: str = "en", decimals: int = 1) -> str:
    """A 0–1 ratio as a percentage (0.31 → ``31.0%``)."""
    return percent(value * 100, locale, decimals)


def money(cents: int | None, currency: str | None = "eur", locale: str = "en") -> str | None:
    if cents is None:
        return None
    code = (currency or "eur").upper()
    amount = number(cents / 100, locale, 2)
    if code == "EUR":
        return f"{amount}{NBSP}€" if locale == "de" else f"€{amount}"
    return f"{amount}{NBSP}{code}"


def euros(value: int, locale: str = "en") -> str:
    """A whole-euro price (plan prices): ``€149`` / ``149 €``."""
    amount = number(value, locale)
    return f"{amount}{NBSP}€" if locale == "de" else f"€{amount}"


def day(value: date | datetime, locale: str = "en") -> str:
    if locale == "de":
        return f"{value.day:02d}.{value.month:02d}.{value.year}"
    return f"{value.day} {_MONTHS_EN[value.month - 1]} {value.year}"


def clock(value: datetime) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def moment(value: datetime, locale: str = "en") -> str:
    """Date and time (UTC is said by the template): ``12 Oct 2026, 09:00``."""
    return f"{day(value, locale)}, {clock(value)}"
