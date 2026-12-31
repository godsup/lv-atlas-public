"""Which state a transponder belongs to, from the address it broadcasts.

- **Planes:** ICAO hands each state a block of 24-bit addresses (Annex 10, volume III).
- **Ships:** the first three digits of an MMSI are the flag state's ITU "MID".

Only states that matter here are listed; anything else is None ("unknown"), never a guess.
Codes are ISO 3166-1 alpha-2, which the browser turns into names in the reader's language.
"""

# (first address, last address, country), no overlaps.
_ICAO_BLOCKS: tuple[tuple[int, int, str], ...] = (
    (0x010000, 0x017FFF, "EG"),
    (0x020000, 0x027FFF, "MA"),
    (0x06A000, 0x06AFFF, "QA"),
    (0x0A0000, 0x0A7FFF, "DZ"),
    (0x0AC000, 0x0ADFFF, "CO"),
    (0x0D0000, 0x0D7FFF, "MX"),
    (0x100000, 0x1FFFFF, "RU"),
    (0x300000, 0x33FFFF, "IT"),
    (0x340000, 0x37FFFF, "ES"),
    (0x380000, 0x3BFFFF, "FR"),
    (0x3C0000, 0x3FFFFF, "DE"),
    (0x400000, 0x43FFFF, "GB"),
    (0x440000, 0x447FFF, "AT"),
    (0x448000, 0x44FFFF, "BE"),
    (0x450000, 0x457FFF, "BG"),
    (0x458000, 0x45FFFF, "DK"),
    (0x460000, 0x467FFF, "FI"),
    (0x468000, 0x46FFFF, "GR"),
    (0x470000, 0x477FFF, "HU"),
    (0x478000, 0x47FFFF, "NO"),
    (0x480000, 0x487FFF, "NL"),
    (0x488000, 0x48FFFF, "PL"),
    (0x490000, 0x497FFF, "PT"),
    (0x498000, 0x49FFFF, "CZ"),
    (0x4A0000, 0x4A7FFF, "RO"),
    (0x4A8000, 0x4AFFFF, "SE"),
    (0x4B0000, 0x4B7FFF, "CH"),
    (0x4B8000, 0x4BFFFF, "TR"),
    (0x4C0000, 0x4C7FFF, "RS"),
    (0x4CA000, 0x4CAFFF, "IE"),
    (0x4D0000, 0x4D07FF, "LU"),
    (0x501800, 0x501FFF, "HR"),
    (0x502800, 0x502FFF, "LV"),
    (0x503800, 0x503FFF, "LT"),
    (0x504800, 0x504FFF, "MD"),
    (0x505800, 0x505FFF, "SK"),
    (0x506800, 0x506FFF, "SI"),
    (0x508000, 0x50FFFF, "UA"),
    (0x510000, 0x5107FF, "BY"),
    (0x511000, 0x5117FF, "EE"),
    (0x514000, 0x5147FF, "GE"),
    (0x710000, 0x717FFF, "SA"),
    (0x718000, 0x71FFFF, "KR"),
    (0x738000, 0x73FFFF, "IL"),
    (0x740000, 0x747FFF, "JO"),
    (0x750000, 0x757FFF, "MY"),
    (0x758000, 0x75FFFF, "PH"),
    (0x760000, 0x767FFF, "PK"),
    (0x768000, 0x76FFFF, "SG"),
    (0x780000, 0x788FFF, "CN"),
    (0x78A000, 0x7BFFFF, "CN"),
    (0x7C0000, 0x7FFFFF, "AU"),
    (0x800000, 0x83FFFF, "IN"),
    (0x840000, 0x87FFFF, "JP"),
    (0x880000, 0x887FFF, "TH"),
    (0x896000, 0x896FFF, "AE"),
    (0xA00000, 0xAFFFFF, "US"),
    (0xC00000, 0xC3FFFF, "CA"),
    (0xC80000, 0xC87FFF, "NZ"),
    (0xE00000, 0xE3FFFF, "AR"),
    (0xE40000, 0xE7FFFF, "BR"),
    (0xE80000, 0xE80FFF, "CL"),
)

_MIDS: dict[str, tuple[int, ...]] = {
    "BE": (205,),
    "DE": (211, 218),
    "DK": (219, 220),
    "EE": (276,),
    "ES": (224, 225),
    "FI": (230,),
    "FR": (226, 227, 228),
    "GB": (232, 233, 234, 235),
    "IT": (247,),
    "LT": (277,),
    "LV": (275,),
    "NL": (244, 245, 246),
    "NO": (257, 258, 259),
    "PL": (261,),
    "PT": (263,),
    "RU": (273,),
    "SE": (265, 266),
    "TR": (271,),
    "CA": (316,),
    "US": (338, 366, 367, 368, 369),
}
_COUNTRY_BY_MID = {mid: country for country, mids in _MIDS.items() for mid in mids}


def country_of_aircraft(icao_hex: str) -> str | None:
    """`icao_hex` as the feed gives it. A leading "~" marks an address that isn't ICAO's."""
    try:
        address = int(icao_hex, 16)
    except ValueError:
        return None
    for first, last, country in _ICAO_BLOCKS:
        if first <= address <= last:
            return country
    return None


def country_of_ship(mmsi: int) -> str | None:
    # Ship stations have nine digits starting 2-7; others are coast stations, aids, aircraft.
    if not 200_000_000 <= mmsi <= 799_999_999:
        return None
    return _COUNTRY_BY_MID.get(mmsi // 1_000_000)
