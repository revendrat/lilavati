"""The FINOS Workspace example against Workspace's published contract, with no Docker.

Rules are from the v0.1.0 documentation, read 2026-12-30: https://workspace.finos.org/reference/schemas/widgets-json,
.../apps-json, /tutorials/build-a-backend/link-a-widget-to-an-mcp-tool and .../review-and-debug-a-backend. The
project's own JSON Schema for widgets.json is checked too when its file is in `data/raw/finos/` (git-ignored;
skipped otherwise). Nothing here runs Workspace itself.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib
import inspect
import json
import random
import sys
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "integrations"))
fw = importlib.import_module("finos_workspace")

BASE = "http://localhost:9100"
DEFAULTS = {wid: {p["paramName"]: p["value"] for p in w["params"]} for wid, w in fw.WIDGETS.items()}
IDS = list(fw.WIDGETS)
# frontend/tests/mocks/widgets-schema.json at finos-labs/finos-workspace commit 981b71f (2026-12-23)
SCHEMA = ROOT / "data" / "raw" / "finos" / "widgets-schema.json"
SCHEMA_SHA256 = "d67558aba89d583ece988d0a5c671935fdf8af7648059e964605c73e48967b70"


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(fw.create_app(BASE), base_url=BASE) as c:
        yield c


def rows(client: TestClient, wid: str, **changes: float) -> list[dict[str, Any]]:
    r = client.get("/" + fw.WIDGETS[wid]["endpoint"], params={**DEFAULTS[wid], **changes, "raw": "true"})
    assert r.status_code == 200, r.text
    result: list[dict[str, Any]] = r.json()["results"]
    return result


def call_mcp(tool: str, arguments: dict[str, Any], host: str = "host.docker.internal:9100") -> dict[str, Any]:
    """Call a tool over streamable HTTP, in process, with the Host header a Workspace container would send."""
    app = fw.create_app(BASE)

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("transport", None)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), **kwargs)

    async def go() -> dict[str, Any]:
        async with app.router.lifespan_context(app):
            transport = StreamableHttpTransport(f"{BASE}/mcp", headers={"Host": host}, httpx_client_factory=factory)
            async with Client(transport) as c:
                out: dict[str, Any] = (await c.call_tool(tool, arguments)).structured_content
                return out

    return asyncio.run(go())


# --- the contract ------------------------------------------------------------------------------


@pytest.mark.parametrize("wid", IDS)
def test_widget_definition_follows_the_contract(client: TestClient, wid: str) -> None:
    w = client.get("/widgets.json").json()[wid]
    allowed = {"name", "description", "category", "subCategory", "type", "endpoint", "raw", "data", "source",
               "gridData", "params", "mcp_tool"}
    assert set(w) <= allowed and {"name", "description", "type"} <= set(w)
    assert w["type"] == "html" and w["raw"] is True
    assert "?" not in w["endpoint"] and "#" not in w["endpoint"]
    assert set(w["gridData"]) == {"w", "h"} and 1 <= w["gridData"]["w"] <= 40 and 1 <= w["gridData"]["h"] <= 100
    names = [p["paramName"] for p in w["params"]]
    assert len(names) == len(set(names)) and not {"theme", "raw"} & set(names)  # both names are reserved
    assert all(set(p) == {"paramName", "type", "label", "value", "description"} and p["type"] == "number"
               for p in w["params"])


def test_app_follows_the_contract(client: TestClient) -> None:
    (app,) = client.get("/apps.json").json()
    assert set(app) == {"templateId", "name", "description", "allowCustomization", "groups", "tabs", "prompts",
                        "mcpServers"}
    for tab_id, tab in app["tabs"].items():
        assert set(tab) == {"id", "name", "layout"} and tab["id"] == tab_id
        assert all(item["i"] in fw.WIDGETS and item["x"] + item["w"] <= 40 for item in tab["layout"])
    placed = {item["i"]: item.get("groups", []) for tab in app["tabs"].values() for item in tab["layout"]}
    assert set(placed) == set(IDS)
    for g in app["groups"]:  # the group, its widgets and their parameter must agree in three places
        assert set(g) == {"name", "type", "paramName", "widgetIds", "defaultValue"} and g["type"] == "param"
        assert {wid for wid, groups in placed.items() if g["name"] in groups} == set(g["widgetIds"])
        assert all(DEFAULTS[wid][g["paramName"]] == g["defaultValue"] for wid in g["widgetIds"])
    (server,) = app["mcpServers"]
    assert set(server) <= {"name", "description", "url", "authType"}
    assert server.get("authType", "token") in {"oauth", "token"}  # "none" makes Workspace drop the app
    assert urlsplit(server["url"]).path == "/mcp"


def test_covenant_widgets_share_every_input() -> None:
    (app,) = fw.apps(BASE)
    assert {g["paramName"] for g in app["groups"]} == set(DEFAULTS["covenant_headroom"])
    assert DEFAULTS["covenant_headroom"] == DEFAULTS["covenant_cure"]


@pytest.mark.parametrize("wid", IDS)
def test_mcp_link_names_a_real_tool_and_fills_its_arguments(wid: str) -> None:
    link = fw.WIDGETS[wid]["mcp_tool"]
    (app,) = fw.apps(BASE)
    assert link["mcp_server"] in {s["name"] for s in app["mcpServers"]}
    signature = inspect.signature(getattr(fw.tools, link["tool_id"]))
    assert set(link["args"]) == set(signature.parameters)
    assert {ref[1:] for ref in link["args"].values()} == set(DEFAULTS[wid])
    assert all(ref.startswith("$") for ref in link["args"].values())


def test_widgets_pass_the_projects_own_json_schema(client: TestClient) -> None:
    if not SCHEMA.exists():
        pytest.skip("Workspace's widgets.json schema is not in data/raw/finos/")
    assert hashlib.sha256(SCHEMA.read_bytes()).hexdigest() == SCHEMA_SHA256
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft7Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    served = client.get("/widgets.json").json()
    assert [e.message for e in validator.iter_errors(served)] == []
    served[IDS[0]]["mcp_tool"].pop("tool_id")
    assert list(validator.iter_errors(served)), "the schema must be able to fail"


def test_route_check_finds_every_widget(client: TestClient) -> None:
    """Workspace's "Validate widgets": OPTIONS on an unknown path is 404, on a widget's route anything else."""
    assert client.options("/no-such-route").status_code == 404
    for w in fw.WIDGETS.values():
        assert client.options("/" + w["endpoint"]).status_code != 404


# --- the numbers -------------------------------------------------------------------------------


def test_defaults_against_hand_calculation(client: TestClient) -> None:
    leverage, coverage = rows(client, "covenant_headroom")
    assert (leverage["value"], leverage["headroom"], leverage["complies"]) == (4.0, -0.5, False)  # (420-60)/90
    assert (coverage["value"], coverage["headroom"], coverage["complies"]) == (3.0, 0.0, True)  # 90/30, at its limit
    cure = {r["measure"]: r["value"] for r in rows(client, "covenant_cure")}
    assert cure["required repayment"] == 45.0  # 420 - 60 - 3.5 * 90
    assert cure["net leverage after"] == 3.5
    assert cure["interest coverage after"] == pytest.approx(3.36, abs=1e-12)  # 90 / (30 * 375/420)


def test_covenant_widgets_agree_with_each_other_and_exact_arithmetic(client: TestClient) -> None:
    rng = random.Random(20261230)
    seen = set()
    for _ in range(60):
        x = {"total_debt": rng.randint(50, 900), "cash": rng.randint(0, 100), "ebitda": rng.randint(20, 200),
             "interest_expense": rng.randint(0, 60), "max_net_leverage": rng.choice([2.5, 3.0, 3.5, 4.0]),
             "min_interest_coverage": rng.choice([2.0, 2.5, 3.0])}
        q = {k: Fraction(str(v)) for k, v in x.items()}
        want = [q["total_debt"] - q["cash"] <= q["max_net_leverage"] * q["ebitda"],
                q["ebitda"] >= q["min_interest_coverage"] * q["interest_expense"]]
        assert [r["complies"] for r in rows(client, "covenant_headroom", **x)] == want
        assert (rows(client, "covenant_cure", **x)[0]["value"] == 0) == all(want)
        seen.add(tuple(want))
    assert len(seen) == 4, "the cases must cover both covenants met, each breached, and both breached"


@pytest.mark.parametrize("wid", IDS)
def test_widget_and_linked_mcp_tool_agree(client: TestClient, wid: str) -> None:
    """The call the agent makes from the widget's link, over HTTP, gives the figures the widget shows."""
    link = fw.WIDGETS[wid]["mcp_tool"]
    out = call_mcp(link["tool_id"], {arg: DEFAULTS[wid][ref[1:]] for arg, ref in link["args"].items()})
    shown = rows(client, wid)
    assert {r["validation_status"] for r in shown} == {out["validation"]["status"]}
    if wid == "covenant_headroom":
        assert [r["covenant"] for r in shown if not r["complies"]] == out["violated"] == ["net leverage"]
    else:
        assert all(r["value"] == out[r["measure"].replace(" ", "_")] for r in shown)


# --- what a reader sees, and what is refused -----------------------------------------------------


@pytest.mark.parametrize("wid", IDS)
def test_html_shows_status_and_theme(client: TestClient, wid: str) -> None:
    pages = {t: client.get("/" + fw.WIDGETS[wid]["endpoint"], params={**DEFAULTS[wid], "theme": t})
             for t in ("dark", "light", "<script>")}
    assert all(r.status_code == 200 and r.headers["content-type"].startswith("text/html") for r in pages.values())
    assert pages["dark"].text != pages["light"].text and pages["<script>"].text == pages["dark"].text
    assert "Engine status: reference-checked" in pages["dark"].text and "illustrative" in pages["dark"].text
    assert "<script" not in pages["<script>"].text


@pytest.mark.parametrize(("wid", "bad", "message"), [
    ("covenant_headroom", {"ebitda": 0}, "EBITDA must be positive"),
    ("covenant_cure", {"ebitda": -5}, "EBITDA must be positive"),
    ("covenant_cure", {"total_debt": 0}, "total_debt must be positive"),
    ("covenant_headroom", {"cash": -1}, "greater than or equal to 0"),
    ("covenant_headroom", {"ebitda": "nan"}, "finite"),
    ("merton_default", {"risk_free_rate": "inf"}, "finite"),
    ("merton_default", {"equity_value": 0}, "positive equity_value"),
])
def test_bad_inputs_are_refused_with_the_reason(client: TestClient, wid: str, bad: dict[str, Any], message: str) -> None:
    for raw in ("true", "false"):
        r = client.get("/" + fw.WIDGETS[wid]["endpoint"], params={**DEFAULTS[wid], **bad, "raw": raw})
        assert r.status_code == 422 and message in r.text


def test_no_interest_gives_no_coverage_ratio(client: TestClient) -> None:
    coverage = rows(client, "covenant_headroom", interest_expense=0)[1]
    assert coverage["value"] is None and coverage["headroom"] is None and coverage["complies"] is True


@pytest.mark.parametrize("path", ["/widgets.json", "/mcp"])
def test_unknown_hosts_are_refused(client: TestClient, path: str) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    headers = {"Accept": "application/json, text/event-stream"}
    for host, refused in [("localhost:9100", False), ("host.docker.internal:9100", False), ("evil.example", True)]:
        r = (client.post(path, json=body, headers={**headers, "Host": host}) if path == "/mcp"
             else client.get(path, headers={"Host": host}))
        assert (r.status_code >= 400) == refused, (host, r.status_code, r.text[:200])
