"""Normalize and SHA-256 hash customer information the way Meta's Conversions API expects.

Rules (Meta "customer information parameters"):
  em       trim, lowercase
  ph       digits only, with country code (US 10-digit numbers get a leading 1), no + or symbols
  fn, ln   lowercase, letters only (punctuation and spaces removed), UTF-8
  ct       lowercase, letters only, no spaces ("San Diego" -> "sandiego")
  st       2-letter code, lowercase ("California" or "CA" -> "ca")
  zp       lowercase, no spaces or dashes; US: first 5 digits
  country  ISO 3166-1 alpha-2, lowercase
  external_id  hashing recommended; trimmed as is
Not hashed: client_ip_address, client_user_agent, fbc, fbp.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

US_STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca", "colorado": "co",
    "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga", "hawaii": "hi", "idaho": "id",
    "illinois": "il", "indiana": "in", "iowa": "ia", "kansas": "ks", "kentucky": "ky", "louisiana": "la",
    "maine": "me", "maryland": "md", "massachusetts": "ma", "michigan": "mi", "minnesota": "mn",
    "mississippi": "ms", "missouri": "mo", "montana": "mt", "nebraska": "ne", "nevada": "nv",
    "new hampshire": "nh", "new jersey": "nj", "new mexico": "nm", "new york": "ny", "north carolina": "nc",
    "north dakota": "nd", "ohio": "oh", "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa",
    "rhode island": "ri", "south carolina": "sc", "south dakota": "sd", "tennessee": "tn", "texas": "tx",
    "utah": "ut", "vermont": "vt", "virginia": "va", "washington": "wa", "west virginia": "wv",
    "wisconsin": "wi", "wyoming": "wy", "district of columbia": "dc",
}
COUNTRIES = {"united states": "us", "usa": "us", "u.s.": "us", "canada": "ca", "united kingdom": "gb", "uk": "gb", "mexico": "mx"}
COUNTRY_CALLING = {"us": "1", "ca": "1", "gb": "44", "mx": "52"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def is_hashed(value: str) -> bool:
    return bool(HEX64.match(value or ""))


def norm_email(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    return v if re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", v) else None


def norm_phone(v: str | None, country: str | None = "us") -> str | None:
    if not v:
        return None
    digits = re.sub(r"\D", "", v)
    if v.strip().startswith("00"):
        digits = digits[2:]
    cc = COUNTRY_CALLING.get((country or "us").lower(), "1")
    if not v.strip().startswith(("+", "00")):
        if cc == "1" and len(digits) == 10:
            digits = "1" + digits
        elif cc != "1" and digits.startswith("0"):
            digits = cc + digits.lstrip("0")
    return digits if 8 <= len(digits) <= 15 else None


def _letters(v: str) -> str:
    v = unicodedata.normalize("NFC", v.strip().lower())
    return "".join(ch for ch in v if unicodedata.category(ch).startswith("L"))


def norm_name(v: str | None) -> str | None:
    return _letters(v) or None if v else None


def norm_city(v: str | None) -> str | None:
    return _letters(v) or None if v else None


def norm_state(v: str | None) -> str | None:
    if not v:
        return None
    s = v.strip().lower()
    if len(s) == 2 and s.isalpha():
        return s
    return US_STATES.get(s)


def norm_zip(v: str | None, country: str | None = "us") -> str | None:
    if not v:
        return None
    z = re.sub(r"[\s-]", "", v.strip().lower())
    if (country or "us").lower() == "us":
        m = re.match(r"^(\d{5})", z)
        return m.group(1) if m else None
    return z or None


def norm_country(v: str | None) -> str | None:
    if not v:
        return None
    s = v.strip().lower()
    if len(s) == 2 and s.isalpha():
        return s
    return COUNTRIES.get(s)


def normalize_contact(c: dict) -> dict:
    """CRM contact -> normalized (plain, not yet hashed) values keyed by Meta's names."""
    country = norm_country(c.get("country")) or "us"
    return {
        "em": norm_email(c.get("email")),
        "ph": norm_phone(c.get("phone"), country),
        "fn": norm_name(c.get("first_name")),
        "ln": norm_name(c.get("last_name")),
        "ct": norm_city(c.get("city")),
        "st": norm_state(c.get("state")),
        "zp": norm_zip(c.get("postal_code"), country),
        "country": norm_country(c.get("country")),
        "external_id": (str(c.get("id")).strip() or None) if c.get("id") else None,
    }


def hash_user_data(normalized: dict) -> dict:
    return {k: [sha256(v)] for k, v in normalized.items() if v}
