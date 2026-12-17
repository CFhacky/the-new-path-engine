"""Read one recurring NPC from the private, local Nemesis Desk."""

import json
import os
import re
from http.client import HTTPConnection, HTTPException
from urllib.parse import quote


def inspect_nemesis_npc(campaign_id: str, npc_id: str) -> dict:
    """Read exactly one NPC's saved condition, resources, knowledge and return status.

    Use stable IDs from the existing Nemesis save. The local service must be
    running. Treat its evidence and proposals as GM-only. This makes no
    appointments, moves no NPCs and does not advance the campaign clock.
    """
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", campaign_id):
        return {"status": "invalid_request", "error": "Use the exact Nemesis campaign ID."}
    if not npc_id.strip() or len(npc_id) > 200 or any(ord(ch) < 32 for ch in npc_id):
        return {"status": "invalid_request", "error": "Use an exact NPC ID from the save."}
    try:
        port = int(os.getenv("GM_TOOLS_NEMESIS_PORT", "8774"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        return {"status": "unavailable", "error": "The local Nemesis port is invalid."}

    path = f"/api/campaign/{campaign_id}/npc/{quote(npc_id, safe='')}"
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path, headers={"Accept": "application/json"})
        response = connection.getresponse()
        payload = json.loads(response.read(4_000_001))
    except (HTTPException, OSError, ValueError):
        return {"status": "unavailable", "error": "The local Nemesis Desk did not return a readable NPC result."}
    finally:
        connection.close()
    if not isinstance(payload, dict) or response.status != 200:
        reason = payload.get("error") if isinstance(payload, dict) else None
        if response.status == 404 and reason in {
            "NPC not found in this campaign save", "Campaign save not found"
        }:
            return {"status": "not_found", "error": reason}
        if response.status == 400 and reason == "Open the save in the Nemesis Desk before inspecting this schema":
            return {"status": "needs_migration", "error": reason}
        return {"status": "unavailable", "error": "The local Nemesis Desk did not provide the private NPC reader."}
    campaign, npc = payload.get("campaign"), payload.get("npc")
    if (not isinstance(campaign, dict) or campaign.get("id") != campaign_id
            or not isinstance(npc, dict) or npc.get("npc_id") != npc_id
            or payload.get("writes") != 0):
        return {"status": "unavailable", "error": "The Nemesis result did not match the requested save and NPC."}
    return {"status": "found", "campaign": campaign, "npc": npc, "writes": 0}
