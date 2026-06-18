# tools_travel.py
import re
from typing import Any, Dict, List, Optional

import requests

HEADERS = {"User-Agent": "TravelAgent/1.0 (educational project)"}
WIKI_API = "https://en.wikipedia.org/w/api.php"
SKIP_PREFIXES = ("file:", "list of", "category:", "template:", "wikipedia:")
GENERIC_NAMES = {
    "end trail", "start", "finish", "sacred trees", "wayland viewpoint",
    "valley viewpoint", "viewpoint",
}


def _wiki_get(params: Dict[str, Any]) -> Dict[str, Any]:
    r = requests.get(
        WIKI_API,
        params={**params, "format": "json"},
        headers=HEADERS,
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


def _page_exists(title: str) -> bool:
    data = _wiki_get({"action": "query", "titles": title})
    pages = data.get("query", {}).get("pages", {})
    return "-1" not in pages


def _find_wikipedia_page(city: str) -> Optional[str]:
    for title in (
        f"List of tourist attractions in {city}",
        f"Tourism in {city}",
    ):
        if _page_exists(title):
            return title

    search = _wiki_get({
        "action": "query",
        "list": "search",
        "srsearch": f'"List of tourist attractions in {city}"',
        "srlimit": 5,
    })
    city_lower = city.lower()
    for hit in search.get("query", {}).get("search", []):
        title = hit["title"]
        if city_lower in title.lower() and "list of tourist" in title.lower():
            return title
    return None


def _is_good_place_name(name: str) -> bool:
    key = name.lower().strip()
    if len(key) < 4 or key in GENERIC_NAMES:
        return False
    if key.endswith(" viewpoint") or key.endswith(" trail"):
        return False
    return True


def _parse_places_from_wikitext(text: str) -> List[str]:
    places: List[str] = []
    seen = set()

    for match in re.finditer(r"^\*+\s*\[\[([^|\]#]+)", text, re.M):
        name = match.group(1).strip()
        key = name.lower()
        if not name or key in seen:
            continue
        if any(key.startswith(prefix) for prefix in SKIP_PREFIXES):
            continue
        seen.add(key)
        places.append(name)

    if len(places) < 3:
        for match in re.finditer(r"\[\[([^|\]#]{3,60})\]\]", text):
            name = match.group(1).strip()
            key = name.lower()
            if key in seen:
                continue
            if any(key.startswith(prefix) for prefix in SKIP_PREFIXES):
                continue
            if any(
                word in key
                for word in (
                    "beach", "fort", "temple", "palace", "museum", "park",
                    "falls", "church", "mosque", "garden", "lake", "market",
                    "monument", "cathedral", "basilica", "castle",
                )
            ):
                seen.add(key)
                places.append(name)

    return places[:8]


def _fetch_wikipedia_places(city: str) -> List[str]:
    title = _find_wikipedia_page(city)
    if not title:
        return []
    parsed = _wiki_get({"action": "parse", "page": title, "prop": "wikitext"})
    text = parsed["parse"]["wikitext"]["*"]
    return _parse_places_from_wikitext(text)


def _fetch_overpass_places(lat: float, lon: float, radius: int = 20000) -> List[str]:
    query = (
        f'[out:json][timeout:25];('
        f'node["tourism"~"attraction|museum|viewpoint"]["name"](around:{radius},{lat},{lon});'
        f'way["tourism"~"attraction|museum|viewpoint"]["name"](around:{radius},{lat},{lon});'
        f');out tags 15;'
    )
    for url in (
        "https://overpass.kumi.systems/api/interpreter",
        "https://overpass-api.de/api/interpreter",
    ):
        try:
            r = requests.post(url, data={"data": query}, headers=HEADERS, timeout=40)
            if not r.ok:
                continue
            names: List[str] = []
            seen = set()
            for element in r.json().get("elements", []):
                name = element.get("tags", {}).get("name")
                if not name or not _is_good_place_name(name):
                    continue
                key = name.lower()
                if key in seen:
                    continue
                seen.add(key)
                names.append(name)
            if names:
                return names[:8]
        except Exception:
            continue
    return []


def geocode_city(city: str) -> Optional[Dict[str, float]]:
    r = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 10},
        timeout=10,
    )
    r.raise_for_status()
    results = r.json().get("results", [])
    if not results:
        return None

    city_lower = city.lower().strip()
    exact = [res for res in results if res.get("name", "").lower() == city_lower]

    if exact:
        for res in exact:
            for field in ("admin3", "admin2"):
                area = (res.get(field) or "").lower()
                if area == city_lower or city_lower in area:
                    return {"latitude": res["latitude"], "longitude": res["longitude"]}
        best = max(exact, key=lambda res: res.get("elevation") or 0)
        return {"latitude": best["latitude"], "longitude": best["longitude"]}

    top = results[0]
    return {"latitude": top["latitude"], "longitude": top["longitude"]}


def get_weather(latitude: float, longitude: float) -> Dict[str, Any]:
    """Current weather at coordinates via Open-Meteo."""
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,wind_speed_10m",
            "timezone": "auto",
        }

        r = requests.get(url, params=params, timeout=10)
        r.raise_for_status()

        data = r.json().get("current", {})

        return {
            "temperature": data.get("temperature_2m"),
            "wind_speed": data.get("wind_speed_10m"),
        }

    except Exception as e:
        return {"error": str(e)}


def city_to_coords(city: str) -> Dict[str, Any]:
    """Look up latitude and longitude for a city via Open-Meteo geocoding."""
    try:
        coords = geocode_city(city)
        if not coords:
            return {"error": "City not found"}

        return {
            "city": city,
            "latitude": coords["latitude"],
            "longitude": coords["longitude"],
        }

    except Exception as e:
        return {"error": str(e)}


def search_places(city: str) -> Dict[str, Any]:
    """Search for tourist attractions in a city via Wikipedia and OpenStreetMap."""
    try:
        names = _fetch_wikipedia_places(city)

        coords = geocode_city(city)
        if len(names) < 3 and coords:
            names = _fetch_overpass_places(
                coords["latitude"],
                coords["longitude"],
            ) or names

        places = [{"name": name} for name in names]
        return {"city": city, "places": places}

    except Exception as e:
        return {"error": str(e)}
