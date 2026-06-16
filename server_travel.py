# server_travel.py
from mcp.server.fastmcp import FastMCP
import requests
from typing import Dict, Any, List

mcp = FastMCP("TravelTools")

# ---------------- WEATHER ----------------
@mcp.tool()
def get_weather(latitude: float, longitude: float) -> Dict[str, Any]:
    try:
        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,wind_speed_10m",
            "timezone": "auto"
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


# ---------------- CITY → COORDS ----------------
@mcp.tool()
def city_to_coords(city: str) -> Dict[str, Any]:
    try:
        url = "https://geocoding-api.open-meteo.com/v1/search"
        r = requests.get(url, params={"name": city}, timeout=10)
        r.raise_for_status()

        data = r.json().get("results", [])

        if not data:
            return {"error": "City not found"}

        d = data[0]

        return {
            "city": city,
            "latitude": d["latitude"],
            "longitude": d["longitude"]
        }

    except Exception as e:
        return {"error": str(e)}


# ---------------- PLACES ----------------
@mcp.tool()
def search_places(city: str) -> Dict[str, Any]:
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": f"tourist attractions in {city}",
            "format": "json",
            "limit": 5
        }

        headers = {"User-Agent": "travel-agent"}

        r = requests.get(url, params=params, headers=headers, timeout=10)
        r.raise_for_status()

        data = r.json()

        places: List[Dict[str, Any]] = []

        for p in data:
            places.append({
                "name": p.get("display_name"),
                "lat": p.get("lat"),
                "lon": p.get("lon")
            })

        return {"city": city, "places": places}

    except Exception as e:
        return {"error": str(e)}


if __name__ == "__main__":
    mcp.run()