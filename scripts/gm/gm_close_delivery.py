"""Private local delivery of a reviewed close. Run python -m scripts.gm_close_delivery --help."""
import argparse
import copy
import hashlib
import json
import os
import zlib
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

from .gm_close import reconcile_session_close
from .gm_evidence import notion_id
from .gm_milestone_view import verify_milestone
from .gm_tools import ProviderError, request_json


def page_key(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.fragment or not (key := notion_id(url)):
        raise ValueError("Expected an HTTPS Notion register page URL without a block anchor")
    return key


class NotionMarkdown:
    """Private HTTPS adapter. The configured credential never appears in the request or receipt."""
    def __init__(self, token=None, send=request_json):
        self.token = token or os.environ.get("GM_TOOLS_NOTION_TOKEN")
        if not self.token:
            raise ValueError("The private writer requires GM_TOOLS_NOTION_TOKEN")
        self.send = send

    def _call(self, key, body=None):
        url = f"https://api.notion.com/v1/pages/{UUID(key)}/markdown"
        return self.send(url, {"Authorization": "Bearer " + self.token, "Notion-Version": "2026-12-01",
                               "Content-Type": "application/json"}, body,
                         method="PATCH" if body is not None else "GET")

    def read(self, key):
        return self._call(key)

    def apply(self, key, edit):
        # Preserve both strings byte for byte. Only the envelope belongs to the provider.
        return self._call(key, {"type": "update_content", "update_content": {"content_updates": [edit]},
                                "allow_async": False})


def read_complete(adapter, key):
    result = adapter.read(key)
    if str(UUID(result["id"])) != key:
        raise ValueError("Provider returned a different register page")
    if result.get("truncated") is not False or result.get("unknown_block_ids") != []:
        raise ValueError("Incomplete or inaccessible register contents")
    if not isinstance(result.get("markdown"), str):
        raise ValueError("Register has no Markdown")
    return result["markdown"]


def deliver_close(request, *, register_url, adapter, apply=False):
    """Plan and verify using the exact original session/source/claims. Try at most one write."""
    attempts, phase, ack_error = 0, "prepare", None
    def fail(message):
        return {"status": "needs_reconciliation", "stage": phase, "error": message, "write_attempts": attempts}
    try:
        key = page_key(register_url)
        args = copy.deepcopy(request)
        if page_key(args.get("register_url", "")) != key:
            raise ValueError("Close request is for a different register")
        if args.get("shared_register") is not None:
            raise ValueError("The writer fetches live register content itself")
        if not isinstance(args.get("master_markdown"), str):
            # Freeze the same private file the engine would have opened on each call.
            loc = os.environ.get("GM_TOOLS_MASTER_LOG")
            if not loc:
                raise ValueError("Pass master_markdown or configure GM_TOOLS_MASTER_LOG")
            path = Path(loc).resolve()
            args.update(source=str(path), master_markdown=path.read_text(encoding="utf-8-sig"))
        args["save"] = True
        phase = "initial_read"
        before = read_complete(adapter, key)
        phase = "plan"
        initial = reconcile_session_close(**dict(args, shared_register=before))
        if initial["status"] not in {"shared_edit_ready", "already_closed"}:
            return {"status": initial["status"], "engine": initial, "write_attempts": 0}
        if page_key(initial["url"]) != key:
            raise ValueError("Engine proposed a different register")
        phase = "verify"
        final, after = initial, before
        if initial["status"] == "shared_edit_ready":
            if not apply:
                return {"status": "not_closed", "session": initial["session"], "ordinal": initial["ordinal"],
                        "register_url": register_url, "write_attempts": 0}
            edit = initial["content_update"]
            if set(edit) != {"old_str", "new_str"} or before.count(edit["old_str"]) != 1:
                raise ValueError("Native edit does not uniquely target the current cursor")
            phase, attempts = "apply", 1
            try:
                adapter.apply(key, edit)
            except (ProviderError, OSError) as exc:
                # May already be saved. Never retry a write in this invocation.
                ack_error = str(exc)
            phase = "read_back"
            after = read_complete(adapter, key)
            phase = "verify"
            final = reconcile_session_close(**dict(args, shared_register=after))
        if (final["status"] != "already_closed" or final["writes"] != 0 or
                final["session"] != initial["session"] or final["ordinal"] != initial["ordinal"]):
            return fail("Exact request did not replay as already_closed at the original ordinal")
        response = {"status": "already_closed", "session": final["session"], "ordinal": final["ordinal"],
                    "register_url": register_url, "write_attempts": attempts, "replay_writes": 0}
        if final["ordinal"] % 5 == 0:
            if not final.get("milestone_markdown") or initial.get("milestone_markdown") != final["milestone_markdown"]:
                return fail("Native milestone does not match the original request")
            verify_milestone(after, final["milestone_markdown"], final["ordinal"])
            response.update(milestone_id=final["milestone_id"], readable_milestone_verified=True,
                            milestone_sha256=hashlib.sha256(final["milestone_markdown"].encode()).hexdigest(),
                            delivery_note=f"Verified {final['milestone_id']} at close {final['ordinal']} "
                                          f"({final['session']}) in {register_url}. The readable index matches "
                                          "the native milestone. Retrying this close requires no new write.")
        if ack_error:
            response["acknowledgement"] = "write reply lost or rejected; verified by read-back"
        return response
    except (ProviderError, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, zlib.error) as exc:
        return fail(str(exc))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path, help="Reviewed close request JSON (original claims and receipts)")
    parser.add_argument("--apply", action="store_true", help="Apply the native targeted edit once when required")
    args = parser.parse_args()
    target = os.getenv("GM_TOOLS_SHARED_CLOSE_URL")
    if not target:
        parser.error("Set GM_TOOLS_SHARED_CLOSE_URL to the authorized register page")
    try:
        request = json.loads(args.request.read_text(encoding="utf-8-sig"))
        receipt = deliver_close(request, register_url=target, adapter=NotionMarkdown(), apply=args.apply)
    except (ValueError, OSError, ProviderError) as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if receipt["status"] == "already_closed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
