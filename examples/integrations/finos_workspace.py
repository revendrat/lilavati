"""A credit app for FINOS Workspace: three widgets and the MCP tools behind them, from one local backend.

    uv run python examples/integrations/finos_workspace.py            # http://localhost:9100

In FINOS Workspace (https://workspace.finos.org, self-hosted): Connections > Connect Backend, endpoint URL
http://localhost:9100. That reads `/widgets.json` and `/apps.json`, and registers the MCP server at `/mcp`
(streamable HTTP, the only MCP transport Workspace accepts).

Each widget calls the same Python function that its linked MCP tool runs, by keyword, so a widget and the
agent's tool call cannot disagree on the same inputs. With `raw=true` a widget returns rows instead of HTML,
which is what the Workspace agent reads.

The default inputs are illustrative, not a real company. The server binds to 127.0.0.1 and has no login:
do not expose it. On Linux, Workspace's containers cannot reach 127.0.0.1 on the host; see the README here.

Written against the FINOS Workspace v0.1.0 documentation and tested against its published contract
(`tests/test_finos_workspace.py`); it has not been run inside a Workspace deployment.
"""

from __future__ import annotations

import argparse
import html
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response
from starlette.routing import Route

from lilavati.mcp_servers import fixed_income_server as tools

HOST, PORT = "127.0.0.1", 9100
MCP_SERVER = "Lilavati fixed income"
# The names Workspace's API container and a local browser use for this machine. Other Host headers are
# refused, so a web page that rebinds its own domain to 127.0.0.1 cannot read this server.
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "host.docker.internal"]
Rows = list[dict[str, Any]]

# name -> (label, illustrative default, description); amounts in USD millions
COVENANT_INPUTS: dict[str, tuple[str, float, str]] = {
    "total_debt": ("Total debt", 420.0, "Total debt, USD millions"),
    "cash": ("Cash", 60.0, "Cash that the credit agreement nets against debt, USD millions"),
    "ebitda": ("EBITDA", 90.0, "EBITDA over the covenant's test period, USD millions"),
    "interest_expense": ("Interest expense", 30.0, "Interest expense over the same period, USD millions"),
    "max_net_leverage": ("Max net leverage", 3.5, "Highest net leverage allowed, in times EBITDA"),
    "min_interest_coverage": ("Min interest coverage", 3.0, "Lowest EBITDA / interest allowed, in times"),
}
MERTON_INPUTS: dict[str, tuple[str, float, str]] = {
    "equity_value": ("Equity value", 300.0, "Market value of equity, USD millions"),
    "equity_volatility": ("Equity volatility", 0.45, "Annualised, decimal (0.45 = 45%)"),
    "debt_face_value": ("Debt face value", 420.0, "One zero-coupon debt payment due at maturity, USD millions"),
    "risk_free_rate": ("Risk-free rate", 0.04, "Annual, continuously compounded, decimal (0.04 = 4%)"),
    "maturity_years": ("Maturity", 5.0, "Years to the debt payment, also the default horizon"),
}


def params(inputs: dict[str, tuple[str, float, str]]) -> list[dict[str, Any]]:
    return [{"paramName": name, "type": "number", "label": label, "value": value, "description": text}
            for name, (label, value, text) in inputs.items()]


def widget(name: str, description: str, route: str, inputs: dict[str, tuple[str, float, str]],
           tool: str, args: dict[str, str]) -> dict[str, Any]:
    return {
        "name": name, "description": description, "category": "Lilavati", "subCategory": "Credit",
        "type": "html", "endpoint": route, "raw": True, "data": {"rawDataKey": "results"},
        "source": "Lilavati, illustrative inputs", "gridData": {"w": 20, "h": 12}, "params": params(inputs),
        "mcp_tool": {"mcp_server": MCP_SERVER, "tool_id": tool, "args": args},
    }


# A point check is a range check whose low and high ends are equal, so the agent can widen the range:
# "does it still comply if EBITDA is anywhere from 80 to 100?"
POINT_AS_RANGE = {f"{name}_{end}": f"${name}" for name in ("total_debt", "cash", "ebitda", "interest_expense")
                  for end in ("low", "high")}
WIDGETS: dict[str, dict[str, Any]] = {
    "covenant_headroom": widget(
        "Covenant headroom",
        "Net leverage and interest coverage of one borrower against its covenant limits, with the headroom in times",
        "widgets/covenant_headroom", COVENANT_INPUTS, "check_covenants_over_ranges",
        {**POINT_AS_RANGE, "max_net_leverage": "$max_net_leverage",
         "min_interest_coverage": "$min_interest_coverage"}),
    "covenant_cure": widget(
        "Smallest curing repayment",
        "The smallest debt repayment, from outside the cash balance, that brings one borrower within both covenants",
        "widgets/covenant_cure", COVENANT_INPUTS, "find_minimum_debt_repayment",
        {name: f"${name}" for name in COVENANT_INPUTS}),
    "merton_default": widget(
        "Merton default probability",
        "Risk-neutral default probability, distance to default and credit spread of one firm in Merton's model",
        "widgets/merton_default", MERTON_INPUTS, "evaluate_credit_risk_merton",
        {name: f"${name}" for name in MERTON_INPUTS}),
}


def apps(base_url: str) -> list[dict[str, Any]]:
    covenant_widgets = ["covenant_headroom", "covenant_cure"]
    names = list(COVENANT_INPUTS)
    return [{
        "templateId": "lilavati-credit", "name": "Lilavati credit",
        "description": "Covenant headroom, the smallest curing repayment and Merton default risk, computed by "
                       "Lilavati's engines. Inputs are illustrative.",
        "allowCustomization": True,
        # one group per input, so that both covenant widgets always describe the same borrower
        "groups": [{"name": COVENANT_INPUTS[n][0], "type": "param", "paramName": n,
                    "widgetIds": covenant_widgets, "defaultValue": COVENANT_INPUTS[n][1]} for n in names],
        "tabs": {"credit": {"id": "credit", "name": "Credit", "layout": [
            {"i": "covenant_headroom", "x": 0, "y": 0, "w": 20, "h": 12,
             "groups": [COVENANT_INPUTS[n][0] for n in names]},
            {"i": "covenant_cure", "x": 20, "y": 0, "w": 20, "h": 12,
             "groups": [COVENANT_INPUTS[n][0] for n in names]},
            {"i": "merton_default", "x": 0, "y": 12, "w": 20, "h": 12},
        ]}},
        "prompts": ["Which covenant does the borrower breach, and by how much?",
                    "Does the borrower comply for any EBITDA between 80 and 110?",
                    "What is the smallest repayment that cures the breach?"],
        # no authType: this local server has no login, and the contract allows only "oauth" or "token"
        "mcpServers": [{"name": MCP_SERVER, "url": f"{base_url}/mcp",
                        "description": "Deterministic bond, covenant and default-risk tools"}],
    }]


def covenant_headroom_rows(result: dict[str, Any], x: dict[str, float]) -> Rows:
    leverage = (x["total_debt"] - x["cash"]) / x["ebitda"]
    coverage = x["ebitda"] / x["interest_expense"] if x["interest_expense"] else None  # None: no interest due
    return [
        {"covenant": "net leverage", "value": leverage, "limit": x["max_net_leverage"],
         "headroom": x["max_net_leverage"] - leverage, "complies": "net leverage" not in result["violated"]},
        {"covenant": "interest coverage", "value": coverage, "limit": x["min_interest_coverage"],
         "headroom": None if coverage is None else coverage - x["min_interest_coverage"],
         "complies": "interest coverage" not in result["violated"]},
    ]


def result_rows(result: dict[str, Any], units: dict[str, str]) -> Rows:
    return [{"measure": key.replace("_", " "), "value": result[key], "unit": unit} for key, unit in units.items()]


PALETTES = {"dark": ("#0b2432", "#e7f2f8", "#355867"), "light": ("#ffffff", "#1a3248", "#b7cdd8")}


def cell(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "NO"
    if value is None:
        return "n/a"
    return f"{value:,.4f}" if isinstance(value, float) else html.escape(str(value))


def page(rows: Rows, note: str, status: str, theme: str) -> str:
    background, text, border = PALETTES.get(theme, PALETTES["dark"])
    head = "".join(f"<th>{html.escape(k)}</th>" for k in rows[0])
    body = "".join("<tr>" + "".join(f"<td>{cell(v)}</td>" for v in row.values()) + "</tr>" for row in rows)
    return (f'<!doctype html><html><head><meta charset="utf-8"><style>body{{margin:0;padding:16px;'
            f"background:{background};color:{text};font:14px/1.5 system-ui,sans-serif}}"
            f"table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid {border};padding:4px 8px;"
            f"text-align:left}}</style></head><body><table><tr>{head}</tr>{body}</table>"
            f"<p>{html.escape(note)}</p><footer>Engine status: {html.escape(status)}. "
            f"Default inputs are illustrative.</footer></body></html>")


def answer(rows: Rows, result: dict[str, Any], note: str, theme: str, raw: bool) -> Any:
    status = result["validation"]["status"]
    if raw:
        return {"results": [{**row, "validation_status": status} for row in rows]}
    return HTMLResponse(page(rows, note, status, theme))


def call(tool: Any, **arguments: float) -> dict[str, Any]:
    """Run a tool; an input it rejects becomes HTTP 422 with its message, never an empty widget."""
    try:
        result: dict[str, Any] = tool(**arguments)
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    if "error" in result:
        raise HTTPException(422, result["error"])
    return result


# NaN and infinity are refused here: they pass comparisons, and JSON cannot carry them back.
Amount = Annotated[float, Query(ge=0, allow_inf_nan=False)]
Finite = Annotated[float, Query(allow_inf_nan=False)]


def create_app(base_url: str = f"http://localhost:{PORT}") -> FastAPI:
    """The backend; ``base_url`` is the address Workspace is given, used for the MCP server's URL."""
    mcp_app = tools.mcp.http_app(path="/mcp", stateless_http=True, host_origin_protection=True,
                                 allowed_hosts=[f"{h}:*" for h in ALLOWED_HOSTS] + ALLOWED_HOSTS)
    app = FastAPI(title="Lilavati for FINOS Workspace", lifespan=mcp_app.lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

    @app.get("/widgets.json")
    def widgets_json() -> dict[str, Any]:
        return WIDGETS

    @app.get("/apps.json")
    def apps_json() -> list[dict[str, Any]]:
        return apps(base_url)

    @app.get("/widgets/covenant_headroom", response_model=None)
    def covenant_headroom(total_debt: Amount, cash: Amount, ebitda: Finite, interest_expense: Amount,
                          max_net_leverage: Amount, min_interest_coverage: Amount,
                          theme: str = "dark", raw: bool = False) -> Response | dict[str, Any]:
        x = {"total_debt": total_debt, "cash": cash, "ebitda": ebitda, "interest_expense": interest_expense,
             "max_net_leverage": max_net_leverage, "min_interest_coverage": min_interest_coverage}
        link = WIDGETS["covenant_headroom"]["mcp_tool"]["args"]  # the mapping Workspace gives the agent
        result = call(tools.check_covenants_over_ranges, **{arg: x[ref[1:]] for arg, ref in link.items()})
        note = "Within both covenants." if result["holds_for_all"] else "Breach: " + ", ".join(result["violated"]) + "."
        return answer(covenant_headroom_rows(result, x), result, note + " Ratios in times; a ratio at its limit complies.",
                      theme, raw)

    @app.get("/widgets/covenant_cure", response_model=None)
    def covenant_cure(total_debt: Amount, cash: Amount, ebitda: Finite, interest_expense: Amount,
                      max_net_leverage: Amount, min_interest_coverage: Amount,
                      theme: str = "dark", raw: bool = False) -> Response | dict[str, Any]:
        result = call(tools.find_minimum_debt_repayment, total_debt=total_debt, cash=cash, ebitda=ebitda,
                      interest_expense=interest_expense, max_net_leverage=max_net_leverage,
                      min_interest_coverage=min_interest_coverage)
        rows = result_rows(result, {"required_repayment": "USD millions", "net_leverage_after": "times",
                                    "interest_coverage_after": "times"})
        return answer(rows, result, result["detail"].capitalize() + ".", theme, raw)

    @app.get("/widgets/merton_default", response_model=None)
    def merton_default(equity_value: Finite, equity_volatility: Finite, debt_face_value: Finite,
                       risk_free_rate: Finite, maturity_years: Finite,
                       theme: str = "dark", raw: bool = False) -> Response | dict[str, Any]:
        result = call(tools.evaluate_credit_risk_merton, equity_value=equity_value,
                      equity_volatility=equity_volatility, debt_face_value=debt_face_value,
                      risk_free_rate=risk_free_rate, maturity_years=maturity_years)
        rows = result_rows(result, {"default_probability": "decimal", "distance_to_default": "standard deviations",
                                    "asset_value": "USD millions", "asset_volatility": "decimal, annual",
                                    "theoretical_credit_spread_bps": "basis points"})
        return answer(rows, result, "Risk-neutral, not a real-world default frequency.", theme, raw)

    # A route, not a mount at "/": Workspace checks widget routes with OPTIONS, and a mount at "/" would
    # answer those with 404, which it reads as "no such route".
    app.router.routes.append(Route("/mcp", mcp_app))
    return app


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Serve the Lilavati credit app for FINOS Workspace.")
    parser.add_argument("--port", type=int, default=PORT)
    port = parser.parse_args().port
    print(f"FINOS Workspace > Connections > Connect Backend: http://localhost:{port}")
    uvicorn.run(create_app(f"http://localhost:{port}"), host=HOST, port=port)


if __name__ == "__main__":
    main()
