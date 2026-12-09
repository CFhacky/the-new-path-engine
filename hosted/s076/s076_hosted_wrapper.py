"""Bootstrap the installed private fixture with one additive S076 read-only tool."""

import os
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "payload" / "scripts"
ORIGINAL = Path(os.environ["GM_S076_ORIGINAL_HOSTED"]).resolve()
INSTALLED_CONNECTOR = ORIGINAL / "connector" / "scripts"
LIVE_SCOPES = {"universe-2-readonly": {"s076_recovery": True}}


def main():
    if not (OVERLAY / "gm_s076_hosted.py").is_file() or not INSTALLED_CONNECTOR.is_dir():
        raise SystemExit("The S076 payload and installed connector are required.")

    # Keep the installed wrapper, policy, fixture and legacy tools. The overlay
    # has only the recovery modules and their reviewed compatibility dependencies.
    sys.path.insert(0, str(ORIGINAL / "connector"))
    import scripts

    scripts.__path__ = [str(OVERLAY), str(INSTALLED_CONNECTOR)]
    from mcp.server import fastmcp
    from scripts.gm_s076_hosted import add_s076_recovery_tool

    class S076FastMCP(fastmcp.FastMCP):
        def _register_recovery(self):
            if getattr(self, "_s076_registered", False):
                return
            existing = {tool.name for tool in self._tool_manager.list_tools()}
            required = {"preview_gm_rule", "read_gm_npc", "preview_gm_continuity"}
            if not required <= existing:
                raise RuntimeError("The existing private GM tool registry is not intact.")
            add_s076_recovery_tool(self, LIVE_SCOPES)
            self._s076_registered = True

        def run(self, *args, **kwargs):
            self._register_recovery()
            return super().run(*args, **kwargs)

        def streamable_http_app(self):
            self._register_recovery()
            return super().streamable_http_app()

    fastmcp.FastMCP = S076FastMCP
    runpy.run_path(str(ORIGINAL / "production-fixture.py"), run_name="__main__")


if __name__ == "__main__":
    main()
