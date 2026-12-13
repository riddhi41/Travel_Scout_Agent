"""Resolve free-text geography against a global gazetteer, without changing user input.

GeoNames city aliases and first-level administrative regions supply names and
country codes. Unknown places remain explicit rather than falling back to the US.
"""

import json
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import geonamescache

from .schema import Geography

CONTINENTS = {
    "africa": "AF",
    "asia": "AS",
    "europe": "EU",
    "north america": "NA",
    "south america": "SA",
    "oceania": "OC",
    "antarctica": "AN",
}


def normalize(text):
    plain = unicodedata.normalize("NFKD", text.casefold())
    return " ".join(re.findall(r"[\w]+", "".join(c for c in plain if not unicodedata.combining(c))))


@lru_cache(maxsize=1)
def gazetteer():
    gc = geonamescache.GeonamesCache()
    countries = gc.get_countries()
    country_names = {}
    for code, c in countries.items():
        for alias in (c["name"], code, c["iso3"]):
            country_names[normalize(alias)] = code
    country_names.update({"uk": "GB", "u k": "GB", "u s": "US", "u s a": "US"})
    regions = json.loads(
        (Path(__file__).resolve().parents[1] / "data/regions.json").read_text(encoding="utf8")
    )
    region_by_code = {r["code"]: r for r in regions}
    by_region = defaultdict(list)
    for r in regions:
        for name in {r["name"], r["ascii_name"]}:
            by_region[normalize(name)].append(r)
    for code, r in gc.get_us_states().items():
        entry = region_by_code.get("US." + code)
        if entry:
            by_region[normalize(code)].append(entry)
    cities = gc.get_cities()
    names = defaultdict(set)
    for key, city in cities.items():
        for name in [city["name"], *city["alternatenames"]]:
            names[normalize(name)].add(key)
    return countries, country_names, region_by_code, by_region, cities, names


def country_codes(text):
    _countries, names, _, regions, cities, city_names = gazetteer()
    chunks = [normalize(c) for c in re.split(r"[,|;/()]|\s[-–]\s", text) if c.strip()]
    found = set()
    for chunk in chunks:
        if chunk not in names:
            continue
        # A short code such as CA can describe a US state after its city.
        state_codes = {r["code"] for r in regions.get(chunk, []) if r["code"].startswith("US.")}
        if len(chunk) == 2 and any(
            cities[k]["countrycode"] + "." + cities[k]["admin1code"] in state_codes
            for other in chunks
            if other != chunk
            for k in city_names.get(other, [])
        ):
            continue
        found.add(names[chunk])
    return found


@lru_cache(maxsize=4096)
def resolve(text):
    """Return (resolved place, optional targeted clarification).

    Unqualified city names use a dominant-population match only when it has
    at least five times the population of the next candidate. Otherwise ask.
    Country or region qualifiers are always honoured.
    """
    raw = text.strip()
    remote = bool(re.search(r"\bremote\b", raw, re.IGNORECASE))
    query = re.sub(r"\bremote\b", "", raw, flags=re.IGNORECASE).strip(" ,-()")
    q = normalize(query)
    countries, cnames, regions, rnames, cities, names = gazetteer()

    def unknown(message):
        return Geography(
            original=raw,
            name=query or raw,
            display_name=raw,
            kind="unknown",
            remote_only=remote,
            source="",
            note=message,
        ), message

    if q in {"worldwide", "global", "anywhere", "international"}:
        if not remote:
            return unknown("Should this be remote worldwide, or which country should I search?")
        return Geography(
            original=raw,
            name="Worldwide",
            display_name="Remote worldwide",
            kind="worldwide",
            remote_only=True,
            source="User request",
        ), None
    if not q:
        return unknown(
            "Which country or region is eligible for this remote role, or is it remote worldwide?"
        )
    if q in CONTINENTS:
        return Geography(
            original=raw,
            name=query,
            display_name=query,
            kind="continent",
            region_code=CONTINENTS[q],
            remote_only=remote,
        ), None
    parts = [normalize(x) for x in query.split(",") if x.strip()]
    # Recognize a trailing country without requiring comma-separated input.
    if len(parts) == 1 and q not in names and q not in cnames and q not in rnames:
        suffixes = sorted(cnames, key=len, reverse=True)
        suffix = next((c for c in suffixes if q.endswith(" " + c)), None)
        if suffix:
            parts = [q[: -(len(suffix) + 1)], suffix]
    if len(parts) > 1 and parts[0] not in names:
        region_suffix = next(
            (r for r in sorted(rnames, key=len, reverse=True) if len(r) > 2 and parts[0].endswith(" " + r)),
            None,
        )
        if region_suffix:
            parts = [parts[0][: -(len(region_suffix) + 1)], region_suffix, *parts[1:]]
    country_filter = {cnames[p] for p in parts[1:] if p in cnames}
    region_filters = [
        r
        for p in parts[1:]
        for r in rnames.get(p, [])
        if not country_filter or r["code"].split(".")[0] in country_filter
    ]
    primary = parts[0]
    candidates = [cities[k] for k in names.get(primary, [])]
    candidates = [
        c
        for c in candidates
        if (not country_filter or c["countrycode"] in country_filter)
        and (
            not region_filters
            or c["countrycode"] + "." + c["admin1code"] in {r["code"] for r in region_filters}
        )
    ]
    # An unrecognized qualifier must not be silently ignored.
    if any(p not in cnames and p not in rnames for p in parts[1:]):
        return unknown("Please include a recognized city, state or region and country.")
    official = [c for c in candidates if normalize(c["name"]) == primary]
    if official:
        candidates = official
    candidates.sort(key=lambda c: -c["population"])
    possible_regions = [
        r
        for r in rnames.get(primary, [])
        if not country_filter or r["code"].split(".")[0] in country_filter
    ]
    if primary in cnames and not country_filter:
        code = cnames[primary]
        if possible_regions and any(not r["code"].startswith(code + ".") for r in possible_regions):
            return unknown(
                f"Do you mean the country {countries[code]['name']} or a state/region? Please include its country."
            )
        return Geography(
            original=raw,
            name=countries[code]["name"],
            display_name=countries[code]["name"],
            country_code=code,
            country=countries[code]["name"],
            kind="country",
            aliases=[k for k, v in cnames.items() if v == code],
            remote_only=remote,
        ), None
    if candidates:
        if len(candidates) > 1 and candidates[0]["population"] < 5 * max(candidates[1]["population"], 1):
            labels = []
            for c in candidates[:3]:
                r = regions.get(c["countrycode"] + "." + c["admin1code"], {}).get("name", "")
                labels.append(
                    ", ".join(x for x in [c["name"], r, countries[c["countrycode"]]["name"]] if x)
                )
            return unknown("Which location do you mean? For example " + " or ".join(labels) + ".")
        c = candidates[0]
        code = c["countrycode"]
        region = regions.get(code + "." + c["admin1code"], {}).get("name", "")
        display = ", ".join(x for x in [c["name"], region, countries[code]["name"]] if x)
        aliases = list(dict.fromkeys([c["name"], *c["alternatenames"]]))
        return Geography(
            original=raw,
            name=c["name"],
            display_name=display,
            country_code=code,
            country=countries[code]["name"],
            region=region,
            region_code=c["admin1code"],
            kind="city",
            aliases=aliases,
            geoname_id=str(c["geonameid"]),
            remote_only=remote,
            note="Unqualified city resolved to the dominant GeoNames population match."
            if len(candidates) > 1
            else "",
        ), None
    if possible_regions:
        unique = {r["code"]: r for r in possible_regions}
        if len(unique) > 1:
            return unknown("Which country contains this state or region?")
        r = next(iter(unique.values()))
        code = r["code"].split(".")[0]
        return Geography(
            original=raw,
            name=r["name"],
            display_name=r["name"] + ", " + countries[code]["name"],
            country_code=code,
            country=countries[code]["name"],
            region=r["name"],
            region_code=r["code"].split(".")[1],
            kind="region",
            aliases=[r["name"], r["ascii_name"]],
            geoname_id=r["id"],
            remote_only=remote,
        ), None
    if len(country_filter) == 1:
        code = next(iter(country_filter))
        return Geography(
            original=raw,
            name=primary,
            display_name=query,
            country_code=code,
            country=countries[code]["name"],
            kind="locality",
            aliases=[primary],
            remote_only=remote,
            source="User-supplied locality and country",
            note="This locality is outside the bundled gazetteer. Only postings naming the requested area and country are included; metropolitan boundaries are not inferred.",
        ), None
    return unknown(
        "I could not resolve this area reliably. Please specify a city or administrative region and country. Metropolitan boundaries may need a city or state definition."
    )


def location_matches(place, text, workplace=""):
    """Strict geographic relevance. Never silently widen to nearby cities."""
    countries, _cnames, _regions, rnames, cities, names = gazetteer()
    tokens = normalize(text)
    if place.kind == "unknown":
        return False
    if place.kind == "worldwide":
        return workplace == "Remote" and bool(re.search(r"\b(worldwide|anywhere|global)\b", tokens))
    explicit = country_codes(text)
    if explicit and place.country_code and place.country_code not in explicit:
        return False
    chunks = [normalize(x) for x in re.split(r"[,|;/()]|\s[-–]\s", text) if x.strip()]
    # Resolve individual names and region qualifiers locally; no network per posting.
    found_codes = set(explicit)
    found_regions = set()
    found_ids = set()
    for chunk in chunks:
        for r in rnames.get(chunk, []):
            if not explicit or r["code"].split(".")[0] in explicit:
                found_regions.add(r["code"])
    for chunk in chunks:
        for r in rnames.get(chunk, []):
            if not explicit or r["code"].split(".")[0] in explicit:
                found_regions.add(r["code"])
        candidates = [cities[k] for k in names.get(chunk, [])]
        if explicit:
            candidates = [c for c in candidates if c["countrycode"] in explicit]
        relevant = [
            c
            for c in candidates
            if not found_regions or c["countrycode"] + "." + c["admin1code"] in found_regions
        ]
        official = [c for c in relevant if normalize(c["name"]) == chunk]
        if official:
            relevant = official
        relevant.sort(key=lambda c: -c["population"])
        if relevant and (
            len(relevant) == 1 or relevant[0]["population"] >= 5 * max(relevant[1]["population"], 1)
        ):
            c = relevant[0]
            found_ids.add(str(c["geonameid"]))
            found_codes.add(c["countrycode"])
            found_regions.add(c["countrycode"] + "." + c["admin1code"])
    if place.kind == "continent":
        return any(countries[c]["continentcode"] == place.region_code for c in found_codes)
    if place.kind == "country":
        return place.country_code in found_codes or any(
            r.startswith(place.country_code + ".") for r in found_regions
        )
    if place.kind == "region":
        return place.country_code + "." + place.region_code in found_regions
    if place.kind == "locality":
        return place.country_code in found_codes and any(
            re.search(r"(?<!\w)" + re.escape(normalize(a)) + r"(?!\w)", tokens) for a in place.aliases
        )
    if place.geoname_id in found_ids:
        return True
    # A posting that names a city alias and its country is sufficient even if its
    # formatting contains extra annotations. Explicit contradictory countries lose.
    aliases = {normalize(a) for a in place.aliases if len(normalize(a)) > 2}
    named = any(re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", tokens) for a in aliases)
    return named and place.country_code in found_codes
