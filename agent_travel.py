import asyncio
import json
import re
from typing import Any, Dict, List, Optional

from ollama import Client, chat

from tools_travel import city_to_coords, get_weather, search_places

LLM_MODEL = "qwen3:0.6b"

TOOLS = {
    "city_to_coords": city_to_coords,
    "get_weather": get_weather,
    "search_places": search_places,
}
PLAN_WORDS = ("plan", "itinerary", "weekend", "trip", "travel plan", "day by day", "day 1", "days")
COORDS_WORDS = ("coord", "coordinates", "latitude", "longitude", " lat", " lon", "location of")
WEATHER_WORDS = ("weather", "temperature", "rain", "forecast", "wind", "climate")
PLACES_WORDS = ("places", "attractions", "tourist", "sightseeing", "visit", "famous place", "landmark")

PLAN_SYSTEM = (
    "You are a travel planner. Using ONLY the tool data provided, write a weekend travel plan. "
    "Do not invent generic advice. Base Famous Places on search_places, "
    "Best Travel Dates on get_weather, Activities on the places found, "
    "and Itinerary by splitting those places across days. "
    "Include exactly these sections: Famous Places, Best Travel Dates, Activities, Itinerary. "
    "Split the itinerary by Day 1, Day 2, etc. Return plain text only, no JSON."
)


def detect_intent(prompt: str) -> str:
    p = prompt.lower()
    wants_plan = any(w in p for w in PLAN_WORDS)
    wants_coords = any(w in p for w in COORDS_WORDS)
    wants_weather = any(w in p for w in WEATHER_WORDS)
    wants_places = any(w in p for w in PLACES_WORDS)

    if wants_plan:
        return "trip_plan"
    requested = sum([wants_coords, wants_weather, wants_places])
    if requested > 1:
        return "multi_tool"
    if wants_weather:
        return "weather_only"
    if wants_coords:
        return "coords_only"
    if wants_places:
        return "places_only"
    return "trip_plan"


async def verify_llm_connection() -> bool:
    print("Pre-flight: checking LLM connection...")
    try:
        client = Client()
        response = await asyncio.wait_for(asyncio.to_thread(client.list), timeout=10)
        models = response.get("models", [])
        model_names = [m.get("model", m.get("name", "")) for m in models]
        model_ready = any(
            name == LLM_MODEL or name.startswith(f"{LLM_MODEL}:")
            for name in model_names
        )
        if not model_ready:
            available = ", ".join(model_names[:5]) or "none"
            print(f"[FAIL] Model '{LLM_MODEL}' not found. Available models: {available}")
            print(f"  Run: ollama pull {LLM_MODEL}")
            return False
        print(f"[OK] LLM connected: Ollama is running and '{LLM_MODEL}' is ready.")
        return True
    except asyncio.TimeoutError:
        print("[FAIL] LLM connection timed out. Is the Ollama daemon running?")
        return False
    except Exception as exc:
        print(f"[FAIL] LLM connection failed: {exc}")
        print("  Start Ollama, then pull the model:")
        print(f"    ollama pull {LLM_MODEL}")
        return False


def tools_for_request(intent: str, prompt: str) -> List[str]:
    p = prompt.lower()
    if intent == "coords_only":
        return ["city_to_coords"]
    if intent == "weather_only":
        return ["city_to_coords", "get_weather"]
    if intent == "places_only":
        return ["search_places"]
    if intent == "trip_plan":
        return ["city_to_coords", "get_weather", "search_places"]
    if intent == "multi_tool":
        tools: List[str] = []
        if any(w in p for w in COORDS_WORDS):
            tools.append("city_to_coords")
        if any(w in p for w in WEATHER_WORDS):
            if "city_to_coords" not in tools:
                tools.insert(0, "city_to_coords")
            tools.append("get_weather")
        if any(w in p for w in PLACES_WORDS):
            tools.append("search_places")
        seen = set()
        ordered: List[str] = []
        for name in tools:
            if name not in seen:
                seen.add(name)
                ordered.append(name)
        return ordered or ["city_to_coords", "get_weather", "search_places"]
    return ["city_to_coords", "get_weather", "search_places"]


def extract_city(prompt: str) -> Optional[str]:
    patterns = [
        r"(?:weather|coordinates?|coords?|places?|attractions?|plan|trip|weekend)\s+(?:in|for|of|at)\s+([A-Za-z][A-Za-z\s'-]{0,40})",
        r"(?:in|for|at)\s+([A-Za-z][A-Za-z\s'-]{0,40})",
    ]
    for pattern in patterns:
        match = re.search(pattern, prompt, re.I)
        if match:
            city = match.group(1).strip(" .?,!")
            if city.lower() not in {"the", "a", "an", "me", "this"}:
                return city
    return None


def format_plan(plan: str) -> str:
    plan = plan.replace("\r\n", "\n").replace("\r", "\n")
    plan = plan.replace(" - ", ": ")
    plan = re.sub(
        r"Famous Places:\s*(.*?)\s+Best Travel Dates:",
        lambda m: f"Famous Places: {m.group(1).strip()}\nBest Travel Dates:",
        plan,
        flags=re.S,
    )
    plan = re.sub(
        r"Best Travel Dates:\s*(.*?)\s+Activities:",
        lambda m: f"Best Travel Dates: {m.group(1).strip()}\nActivities:",
        plan,
        flags=re.S,
    )
    plan = re.sub(
        r"Activities:\s*(.*?)\s+Itinerary:",
        lambda m: f"Activities: {m.group(1).strip()}\nItinerary:",
        plan,
        flags=re.S,
    )
    lines = []
    for segment in re.split(r"(?i)(?=day \d+[:\-])", plan):
        segment = segment.strip()
        if segment:
            lines.append(segment)
    return "\n".join(lines) if lines else plan


def validate_plan(answer: str) -> bool:
    normalized = answer.lower()
    return all(
        tag in normalized
        for tag in ("famous places:", "best travel dates:", "activities:", "itinerary:")
    )


async def run_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    fn = TOOLS.get(name)
    if not fn:
        return {"error": f"Unknown tool: {name}"}
    return await asyncio.to_thread(fn, **args)


def format_coords_answer(city: str, data: Dict[str, Any]) -> str:
    if "error" in data:
        return f"Could not find coordinates for {city}: {data['error']}"
    return (
        f"Coordinates for {city}: "
        f"Latitude {data.get('latitude')}, Longitude {data.get('longitude')}."
    )


def format_weather_answer(city: str, data: Dict[str, Any]) -> str:
    if "error" in data:
        return f"Could not get weather for {city}: {data['error']}"
    return (
        f"Weather in {city}: "
        f"Temperature {data.get('temperature')} C, "
        f"Wind speed {data.get('wind_speed')} km/h."
    )


def format_places_answer(city: str, data: Dict[str, Any]) -> str:
    if "error" in data:
        return f"Could not find places for {city}: {data['error']}"
    places = data.get("places", [])
    if not places:
        return f"No tourist places found for {city}."
    names = []
    for place in places[:5]:
        label = place.get("name", "")
        short = label.split(",")[0].strip() if label else "Unknown place"
        names.append(short)
    return f"Famous places in {city}: {', '.join(names)}."


def format_multi_answer(city: str, results: Dict[str, Dict[str, Any]]) -> str:
    parts: List[str] = []
    if "city_to_coords" in results:
        coords = results["city_to_coords"]
        if "error" not in coords:
            parts.append(
                f"Coordinates: Latitude {coords.get('latitude')}, Longitude {coords.get('longitude')}."
            )
    if "get_weather" in results:
        weather = results["get_weather"]
        if "error" not in weather:
            parts.append(
                f"Weather: Temperature {weather.get('temperature')} C, "
                f"Wind speed {weather.get('wind_speed')} km/h."
            )
    if "search_places" in results:
        places = results["search_places"].get("places", [])
        if places:
            names = [p.get("name", "").split(",")[0].strip() for p in places[:5]]
            parts.append(f"Places: {', '.join(names)}.")
    if not parts:
        return f"Could not fetch requested data for {city}."
    return f"Results for {city}:\n" + "\n".join(parts)


def place_labels(places: List[Dict[str, Any]], limit: int = 5) -> List[str]:
    labels = []
    for place in places[:limit]:
        name = place.get("name", "")
        short = name.split(",")[0].strip() if name else ""
        if short:
            labels.append(short)
    return labels


def suggest_travel_dates(weather: Dict[str, Any]) -> str:
    temp = weather.get("temperature")
    if temp is None:
        return "Use recent forecasts to pick your travel dates."
    if temp > 32:
        return f"Avoid peak summer heat; current temperature is {temp} C."
    if temp < 10:
        return f"Choose warmer months; current temperature is {temp} C."
    return f"Similar seasonal weather to now ({temp} C) should be comfortable."


def suggest_activities(city: str, places: List[Dict[str, Any]]) -> str:
    labels = place_labels(places)
    if not labels:
        return f"Explore highlights around {city}."
    return ", ".join(f"visit {name}" for name in labels)


def build_itinerary(places: List[Dict[str, Any]]) -> str:
    labels = place_labels(places)
    if not labels:
        return "Day 1: Explore the main areas of the city."
    if len(labels) == 1:
        return f"Day 1: {labels[0]}. Day 2: Nearby areas around {labels[0]}."
    mid = max(1, len(labels) // 2)
    day1 = ", ".join(labels[:mid])
    day2 = ", ".join(labels[mid:])
    return f"Day 1: {day1}. Day 2: {day2}."


def build_plan_from_tool_data(city: str, tool_data: Dict[str, Dict[str, Any]]) -> str:
    places = tool_data.get("search_places", {}).get("places", [])
    weather = tool_data.get("get_weather", {})
    labels = place_labels(places)

    famous = ", ".join(labels) if labels else f"popular spots in {city}"
    dates = suggest_travel_dates(weather)
    activities = suggest_activities(city, places)
    itinerary = build_itinerary(places)

    return format_plan(
        f"Famous Places: {famous}. "
        f"Best Travel Dates: {dates} "
        f"Activities: {activities}. "
        f"Itinerary: {itinerary}"
    )


async def build_trip_plan(city: str, tool_data: Dict[str, Dict[str, Any]]) -> str:
    context = json.dumps({"city": city, "tool_data": tool_data}, indent=2)
    messages = [
        {"role": "system", "content": PLAN_SYSTEM},
        {"role": "user", "content": context},
    ]

    for _ in range(2):
        try:
            res = await asyncio.wait_for(
                asyncio.to_thread(
                    chat,
                    model=LLM_MODEL,
                    messages=messages,                    options={"temperature": 0.3},
                ),
                timeout=30,
            )
            plan = format_plan(res["message"]["content"].strip())
            if validate_plan(plan):
                return plan
            messages.append({"role": "assistant", "content": plan})
            messages.append({
                "role": "user",
                "content": (
                    "Rewrite the plan using only the provided tool data. "
                    "Include Famous Places, Best Travel Dates, Activities, and Itinerary."
                ),
            })
        except (asyncio.TimeoutError, Exception):
            break

    return build_plan_from_tool_data(city, tool_data)


async def handle_prompt(prompt: str) -> str:
    intent = detect_intent(prompt)
    city = extract_city(prompt)
    if not city:
        return "Please tell me which city you mean."

    tool_chain = tools_for_request(intent, prompt)
    results: Dict[str, Dict[str, Any]] = {}
    coords: Optional[Dict[str, Any]] = None

    for tool_name in tool_chain:
        if tool_name == "city_to_coords":
            results[tool_name] = await run_tool(tool_name, {"city": city})
            coords = results[tool_name]
        elif tool_name == "get_weather":
            if not coords or "latitude" not in coords:
                coords = await run_tool("city_to_coords", {"city": city})
                results["city_to_coords"] = coords
            if "error" in coords:
                return f"Could not find {city}: {coords['error']}"
            results[tool_name] = await run_tool(
                tool_name,
                {
                    "latitude": coords["latitude"],
                    "longitude": coords["longitude"],
                },
            )
        elif tool_name == "search_places":
            results[tool_name] = await run_tool(tool_name, {"city": city})
    if intent == "coords_only":
        return format_coords_answer(city, results.get("city_to_coords", {}))
    if intent == "weather_only":
        return format_weather_answer(city, results.get("get_weather", {}))
    if intent == "places_only":
        return format_places_answer(city, results.get("search_places", {}))
    if intent == "multi_tool":
        return format_multi_answer(city, results)

    return await build_trip_plan(city, results)


async def main():
    llm_ready = await verify_llm_connection()
    if not llm_ready:
        print("Note: trip-plan prompts will use a data-only fallback until the LLM is available.")

    print("Tools:", list(TOOLS.keys()))
    print(
        "Examples:\n"
        "  weather in Goa\n"
        "  coordinates for Paris\n"
        "  famous places in Jaipur\n"
        "  plan a weekend in Manali\n"
        "  weather and places in Delhi"
    )

    labels = {
        "weather_only": "Weather",
        "coords_only": "Coordinates",
        "places_only": "Places",
        "trip_plan": "Travel plan",
        "multi_tool": "Result",
    }

    while True:
        user = input("\nEnter your prompt: ").strip()
        if not user or user.lower() in {"exit", "quit"}:
            break

        intent = detect_intent(user)
        answer = await handle_prompt(user)
        print(f"\n{labels.get(intent, 'Answer')}:\n{answer}")

if __name__ == "__main__":
    asyncio.run(main())
