import asyncio
import json
import re
from contextlib import AsyncExitStack
from typing import Any, Dict, List

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from ollama import chat


def format_plan(plan: str) -> str:
    plan = plan.replace("\r\n", "\n").replace("\r", "\n")
    plan = plan.replace(" - ", ": ")
    plan = re.sub(
        r"Famous Places:\s*(.*?)\s+Best Travel Dates:",
        lambda m: f"⭐ Famous Places: {m.group(1).strip()}\nBest Travel Dates:",
        plan,
        flags=re.S
    )
    plan = re.sub(
        r"Best Travel Dates:\s*(.*?)\s+Activities:",
        lambda m: f"📅 Best Travel Dates: {m.group(1).strip()}\nActivities:",
        plan,
        flags=re.S
    )
    plan = re.sub(
        r"Activities:\s*(.*?)\s+Itinerary:",
        lambda m: f"⚽ Activities: {m.group(1).strip()}\nItinerary:",
        plan,
        flags=re.S
    )
    lines = []

    for segment in re.split(r"(?i)(?=day \d+[:\-])", plan):
        segment = segment.strip()
        if not segment:
            continue
        lines.append(segment)

    if not lines:
        return plan

    return "\n".join(lines)

def validate_answer(answer: str) -> bool:
    normalized = answer.lower()
    return all(tag in normalized for tag in ["famous places:", "best travel dates:", "activities:", "itinerary:"])

SYSTEM = """
You are a smart travel planner.

Available tools: city_to_coords, get_weather, search_places

Steps:
1. If the user gives a city, call city_to_coords with {"action":"city_to_coords","args":{"city":"CityName"}}
2. Then call get_weather with {"action":"get_weather","args":{"latitude":lat,"longitude":lon}}
3. Then call search_places with {"action":"search_places","args":{"city":"CityName"}}
4. Then create a weekend plan with {"action":"final","answer":"Your complete plan..."}

IMPORTANT: action MUST be one of: city_to_coords, get_weather, search_places, or final

Example tool call:
{"action":"city_to_coords","args":{"city":"Manali"}}

Example final answer:
{"action":"final","answer":"Famous Places: Hadimba Temple, Solang Valley, Old Manali. Best Travel Dates: October to March. Activities: paragliding, trekking, river rafting. Itinerary: Day 1: Explore Mall Road and Hadimba Temple. Day 2: Visit Solang Valley and local markets."}

Example Prompt:Plan a weekend in Manali with 3 famous activities, exact best travel dates, and a day-by-day itinerary.
"""

async def llm_json(messages: List[Dict[str, str]]) -> Dict[str, Any]:
    try:
        res = await asyncio.wait_for(
            asyncio.to_thread(
                chat,
                model="qwen3:0.6b",
                messages=messages,
                options={"temperature": 0.2}
            ),
            timeout=30
        )
    except asyncio.TimeoutError:
        return {"action": "final", "answer": "error"}

    text = res["message"]["content"]

    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()

    try:
        data = json.loads(text)

        if "action" not in data:
            raise ValueError("Missing action")

        return data

    except Exception:
        try:
            fix = await asyncio.wait_for(
                asyncio.to_thread(
                    chat,
                    model="qwen3:0.6b",
                    messages=[
                        {
                            "role": "system",
                            "content": "Return ONLY valid JSON with keys 'action' and optionally 'args' or 'answer'."
                        },
                        {"role": "user", "content": text}
                    ],
                    options={"temperature": 0}
                ),
                timeout=15
            )
        except asyncio.TimeoutError:
            return {"action": "final", "answer": "error"}

        fix_text = fix["message"]["content"]
        if fix_text.startswith("```"):
            fix_text = fix_text.split("```")[1]
            if fix_text.startswith("json"):
                fix_text = fix_text[4:]
            fix_text = fix_text.strip()

        return json.loads(fix_text)


async def main():
    async with AsyncExitStack() as stack:
        stdio = await stack.enter_async_context(
            stdio_client(
                StdioServerParameters(
                    command="python",
                    args=["-u", "server_travel.py"]
                )
            )
        )
        read, write = stdio
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        tools = (await session.list_tools()).tools
        tool_map = {t.name: t for t in tools}
        print("✅ Tools:", list(tool_map.keys()))
        history = [{"role": "system", "content": SYSTEM}]
        try:
            while True:
                user = input("\n🧑 Enter your prompt: ").strip()
                if user.lower() in ["exit", "quit"]:
                    break
                history.append({"role": "user", "content": user})
                for _ in range(5):
                    decision = await llm_json(history)
                    action = decision.get("action")
                    if not action:
                        print("⏳ Invalid action, retrying...")
                        continue
                    if action == "final":
                        answer = decision.get("answer", "")
                        if isinstance(answer, (dict, list)):
                            answer_text = json.dumps(answer, indent=2)
                        else:
                            answer_text = str(answer)
                        answer_text = format_plan(answer_text)
                        if not validate_answer(answer_text):
                            history.append({"role": "assistant", "content": answer_text})
                            history.append({
                                "role": "user",
                                "content": "Your previous answer missed required sections. Return a complete plan with Famous Places, Best Travel Dates, Activities, and Itinerary."
                            })
                            continue
                        print("\n✈️  Travel agent makes a plan for you:\n", answer_text)
                        history.append({"role": "assistant", "content": answer_text})
                        break
                    args = decision.get("args", {})
                    if action not in tool_map:
                        print(f"⚠️ Unknown tool: {action}")
                        continue
                    result = await session.call_tool(action, args)
                    content = result.content[0].text if result.content else result.model_dump_json()
                    history.append({"role": "assistant", "content": f"[tool:{action}] {content}"})
        finally:
            await stack.aclose()


if __name__ == "__main__":
    asyncio.run(main())