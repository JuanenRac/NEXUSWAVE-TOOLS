"""NEXUSWAVE-TOOLS - diagnosis of a running NEXUSWAVE-SERVER. It only reads.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from typing import Any

MAX_ANSWER_BYTES = 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could carry the read token to another host: none is followed."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def read_json(url: str, token: str | None, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as answer:
        return json.loads(answer.read(MAX_ANSWER_BYTES))


def check_server(base: str, token: str | None = None, timeout: float = 5.0) -> tuple[list[str], int]:
    """(lines to print, exit code): 0 when the server answers and every known node is online."""
    if not base.startswith(("http://", "https://")):
        return ["the address starts with http:// or https://"], 2
    base = base.rstrip("/")
    path = "/healthz"
    try:
        health = read_json(base + path, None, timeout)
        path = "/api/v1/info"
        info = read_json(base + path, token, timeout)
        path = "/api/v1/nodes"
        nodes = read_json(base + path, token, timeout)["nodes"]
        lines = [f"health   {health['status']}", f"server   {info['name']} {info['version']}", f"nodes    {len(nodes)}"]
        offline = 0
        for node in nodes:
            offline += not node["online"]
            lines.append(f"  {str(node['node_id']):32} {'online' if node['online'] else 'offline':8} {node['last_message']}")
    except urllib.error.HTTPError as error:
        error.close()
        hint = " (set NEXUSWAVE_READ_TOKEN)" if error.code == 401 else ""
        return [f"{path} answered {error.code}{hint}"], 2
    except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
        return [f"{path} cannot be reached"], 2
    except (ValueError, KeyError, TypeError):
        return [f"{path} answered something else than expected"], 2
    return lines, 1 if offline or health["status"] != "ok" else 0
