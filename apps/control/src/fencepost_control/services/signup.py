"""Sign-up validation: addresses, countries, VAT ID formats, company fields.

Pure functions, mirrored by the dashboard's $lib/signup (same country list,
same VAT patterns), so the form can explain a problem before the server
refuses it. VAT IDs are checked for their format only, never against VIES.
"""

import ipaddress
import re

from email_validator import EmailNotValidError, validate_email

from fencepost_control.models import COMPANY_SIZES, JOB_ROLES, PRIMARY_GOALS

#: ISO 3166-1 alpha-2, every officially assigned code.
COUNTRIES = frozenset(
    (
    "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR "
    "BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ "
    "EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW "
    "GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY "
    "KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV "
    "MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY "
    "QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG "
    "TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM "
    "ZW "
    ).split()
)
EU_COUNTRIES = frozenset(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
)
#: Countries whose sites default to the us data region; everyone else gets eu.
_US_REGION = frozenset(
    "US CA MX AR BO BR CL CO CR CU DO EC GT HN HT JM NI PA PE PR PY SV TT UY VE".split()
)

#: VAT ID formats per country (after removing spaces, dots and dashes). The EU
#: ones follow the VIES formats; Greece's prefix is EL. GB, CH and NO are
#: accepted for non-EU businesses that have one.
VAT_PATTERNS: dict[str, tuple[str, re.Pattern[str]]] = {
    code: (prefix, re.compile(rf"^{prefix}(?:{body})\Z"))
    for code, prefix, body in (
        ("AT", "ATU", r"\d{8}"),
        ("BE", "BE", r"[01]\d{9}"),
        ("BG", "BG", r"\d{9,10}"),
        ("CY", "CY", r"\d{8}[A-Z]"),
        ("CZ", "CZ", r"\d{8,10}"),
        ("DE", "DE", r"\d{9}"),
        ("DK", "DK", r"\d{8}"),
        ("EE", "EE", r"\d{9}"),
        ("GR", "EL", r"\d{9}"),
        ("ES", "ES", r"[A-Z0-9]\d{7}[A-Z0-9]"),
        ("FI", "FI", r"\d{8}"),
        ("FR", "FR", r"[A-HJ-NP-Z0-9]{2}\d{9}"),
        ("HR", "HR", r"\d{11}"),
        ("HU", "HU", r"\d{8}"),
        ("IE", "IE", r"\d{7}[A-W][A-I]?|\d[A-Z+*]\d{5}[A-W]"),
        ("IT", "IT", r"\d{11}"),
        ("LT", "LT", r"\d{9}|\d{12}"),
        ("LU", "LU", r"\d{8}"),
        ("LV", "LV", r"\d{11}"),
        ("MT", "MT", r"\d{8}"),
        ("NL", "NL", r"\d{9}B\d{2}"),
        ("PL", "PL", r"\d{10}"),
        ("PT", "PT", r"\d{9}"),
        ("RO", "RO", r"\d{2,10}"),
        ("SE", "SE", r"\d{10}01"),
        ("SI", "SI", r"\d{8}"),
        ("SK", "SK", r"\d{10}"),
        ("GB", "GB", r"\d{9}|\d{12}|GD\d{3}|HA\d{3}"),
        ("CH", "CHE", r"\d{9}(?:MWST|TVA|IVA)?"),
        ("NO", "NO", r"\d{9}(?:MVA)?"),
    )
}

_VAT_COUNTRY_PREFIXES = frozenset(p[:2] for p, _ in VAT_PATTERNS.values())

#: Throwaway-mail providers refused at sign-up (FENCEPOST_BLOCK_DISPOSABLE_EMAILS).
#: A short list of the big ones, not a blocklist service.
DISPOSABLE_DOMAINS = frozenset(
    """
    10minutemail.com 20minutemail.com 33mail.com anonbox.net burnermail.io
    discard.email dispostable.com emailondeck.com fakeinbox.com getairmail.com
    getnada.com guerrillamail.com guerrillamail.net guerrillamail.org
    guerrillamailblock.com harakirimail.com inboxkitten.com jetable.org
    mail.tm maildrop.cc mailcatch.com mailinator.com mailinator.net
    mailnesia.com mintemail.com moakt.com mohmal.com mytemp.email nada.email
    sharklasers.com spam4.me spambox.us spamgourmet.com temp-mail.io
    temp-mail.org tempail.com tempmail.dev tempmail.net tempmailo.com
    tempr.email throwawaymail.com trashmail.com trashmail.de trashmail.net
    yopmail.com yopmail.fr yopmail.net
    """.split()
)


class SignupError(ValueError):
    """A field the server refuses; ``code`` is stable for the dashboard."""

    def __init__(self, field: str, code: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.code = code
        self.message = message

    def detail(self) -> dict[str, str]:
        return {"code": self.code, "field": self.field, "message": self.message}


def normalize_email(raw: str) -> str:
    """Trimmed, lower-cased, the domain in its ASCII (IDNA) form.

    ``Jane@Bücher.Example`` → ``jane@xn--bcher-kva.example``. Raises
    :class:`SignupError` for anything that is not an address.
    """
    value = (raw or "").strip()
    try:
        parsed = validate_email(value, check_deliverability=False)
    except EmailNotValidError as exc:
        raise SignupError("email", "invalid_email", "Enter a valid email address.") from exc
    local = parsed.local_part.lower()
    domain = (parsed.ascii_domain or parsed.domain).lower()
    return f"{local}@{domain}"


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def is_disposable(email: str) -> bool:
    domain = email_domain(email)
    return any(domain == d or domain.endswith("." + d) for d in DISPOSABLE_DOMAINS)


def check_country(raw: str | None) -> str:
    code = (raw or "").strip().upper()
    if code not in COUNTRIES:
        raise SignupError("country", "invalid_country", "Choose your country.")
    return code


def suggested_region(country: str) -> str:
    return "us" if country in _US_REGION else "eu"


def normalize_vat(country: str, raw: str | None) -> str | None:
    """The VAT ID in its canonical form (prefix + number), or None when empty.

    The country prefix may be left out ("U12345678" for Austria). Raises
    :class:`SignupError` when the format does not match the country's.
    """
    value = re.sub(r"[\s.\-]", "", (raw or "")).upper()
    if not value:
        return None
    spec = VAT_PATTERNS.get(country)
    if spec is None:
        raise SignupError(
            "vat_id", "vat_unsupported", "A VAT ID is only collected for EU, UK, CH and NO."
        )
    prefix, pattern = spec
    if not value.startswith(prefix):
        if value[:2] in _VAT_COUNTRY_PREFIXES and not prefix.startswith(value[:2]):
            raise SignupError(
                "vat_id", "vat_format", f"This VAT ID belongs to another country than {country}."
            )
        # "ATU…" without the AT, or a bare number.
        short = prefix[2:]
        value = prefix + (value[len(short) :] if short and value.startswith(short) else value)
    if not pattern.match(value):
        raise SignupError("vat_id", "vat_format", f"This is not a valid {country} VAT ID format.")
    return value


_DOMAIN = re.compile(
    r"^(?=.{4,253}\Z)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}\Z"
)


def normalize_website(raw: str | None) -> str:
    """"https://www.Example.com/path" → "www.example.com" (IDNA for Unicode names)."""
    value = (raw or "").strip().lower()
    value = re.sub(r"^[a-z][a-z0-9+.-]*://", "", value)
    value = re.split(r"[/?#]", value, maxsplit=1)[0]
    value = re.sub(r":\d+$", "", value).rstrip(".")
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise SignupError("website", "invalid_website", "Enter your website's domain.") from exc
    if not _DOMAIN.match(value):
        raise SignupError("website", "invalid_website", "Enter your website's domain.")
    return value


def check_choice(field: str, value: str | None, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise SignupError(field, f"invalid_{field}", f"Choose one of: {', '.join(allowed)}.")
    return value


def check_goals(values: list[str] | None) -> list[str]:
    goals: list[str] = []
    for value in values or []:
        check_choice("primary_goals", value, PRIMARY_GOALS)
        if value not in goals:
            goals.append(value)
    return goals


def check_size(value: str | None) -> str:
    return check_choice("company_size", value, COMPANY_SIZES)


def check_role(value: str | None) -> str:
    return check_choice("job_role", value, JOB_ROLES)


def clean_name(field: str, raw: str | None, max_len: int = 100) -> str:
    value = " ".join((raw or "").split())
    if not value:
        raise SignupError(field, f"missing_{field}", "This field is required.")
    if len(value) > max_len:
        raise SignupError(field, f"long_{field}", f"At most {max_len} characters.")
    return value


def display_name(first: str | None, last: str | None) -> str | None:
    joined = " ".join(p for p in (first, last) if p)
    return joined or None


def split_name(full: str | None) -> tuple[str | None, str | None]:
    """GitHub's single name field → (first, last); the last word is the last name."""
    parts = (full or "").split()
    if not parts:
        return None, None
    if len(parts) == 1:
        return parts[0][:100], None
    return " ".join(parts[:-1])[:100], parts[-1][:100]


def ip_prefix(raw: str | None) -> str | None:
    """The /24 (IPv4) or /48 (IPv6) network of a client address; never the address."""
    try:
        ip = ipaddress.ip_address((raw or "").strip())
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    bits = 24 if ip.version == 4 else 48
    return str(ipaddress.ip_network(f"{ip}/{bits}", strict=False))
