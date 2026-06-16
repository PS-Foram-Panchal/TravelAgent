# TravelAgent
It is an agent that create a travel plan.

# Travel Planner Agent

A simple Python travel planner agent that uses MCP tool calls and an LLM to build weekend itineraries for cities.

## Project Overview

This project includes:
- `agent_travel.py`: The client application that prompts the user, sends instructions to the LLM, and executes tool calls.
- `server_travel.py`: The MCP tool server providing `city_to_coords`, `get_weather`, and `search_places` tools.
- `README.txt`: A short legacy usage note.

The agent is designed to:
1. Parse a user request for a city or destination.
2. Resolve the city to geographic coordinates.
3. Fetch weather information for that location.
4. Search for tourist attractions in the city.
5. Build a weekend travel plan with famous places, best travel dates, activities, and a day-by-day itinerary.

## Requirements

- Python 3.11+ (recommended)
- `mcp`
- `requests`
- `ollama`

## Installation

1. Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Install dependencies:

```powershell
pip install mcp requests ollama
```

3. Pull the required Ollama model if not already installed:

```powershell
ollama pull qwen3:0.6b
```

## Running the Agent

Start the client script from the project directory:

```powershell
python agent_travel.py
```

Then enter a prompt like:

```text
Plan a weekend in Goa
```

To exit, type `exit` or `quit`.

## How It Works

- `agent_travel.py` starts an MCP client session and connects to `server_travel.py`.
- The system prompt instructs the LLM to call the tools in sequence:
  1. `city_to_coords`
  2. `get_weather`
  3. `search_places`
  4. `final`
- The agent validates the final answer to ensure it contains the required sections:
  - Famous Places
  - Best Travel Dates
  - Activities
  - Itinerary

## Tool Descriptions

- `city_to_coords(city)`: Uses Open-Meteo geocoding to look up latitude and longitude.
- `get_weather(latitude, longitude)`: Fetches current temperature and wind speed from Open-Meteo.
- `search_places(city)`: Uses OpenStreetMap Nominatim to search for tourist attractions.

## Notes

- The current LLM client uses the `qwen3:0.6b` Ollama model.
- Tool outputs are appended to the conversation history so the model can build a final plan.
- If the model returns invalid JSON, the client attempts to repair it automatically.

## Project Structure

```text
agent_travel.py
server_travel.py
README.txt
README.md
```

## Troubleshooting

- If the model does not start, verify you have the Ollama daemon running and the model downloaded.
- If API requests fail, check your internet connection and that the external services are reachable.
- Use the `python -u server_travel.py` path if you want to run the tool server separately.

## License

This project is provided as-is for demonstration and experimentation.