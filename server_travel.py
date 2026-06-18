# server_travel.py
from mcp.server.fastmcp import FastMCP

from tools_travel import city_to_coords, get_weather, search_places

mcp = FastMCP("TravelTools")

mcp.tool()(get_weather)
mcp.tool()(city_to_coords)
mcp.tool()(search_places)

if __name__ == "__main__":
    mcp.run()
