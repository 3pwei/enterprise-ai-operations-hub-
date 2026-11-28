import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from agents import RunContextWrapper, function_tool

from backend.mcp_client import call_tool

ToolCaller = Callable[[str, str, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class Context:
    capability: str
    role: str
    trace: list[dict[str, Any]] = field(default_factory=list)
    caller: ToolCaller = call_tool
    include_payloads: bool = True


async def _invoke(ctx: Context, name: str, params: dict[str, Any]) -> dict[str, Any]:
    result = await ctx.caller(name, ctx.capability, params)
    if ctx.include_payloads:
        ctx.trace.append({"tool": name, "input": params, "source": result["source"], "output": result["data"]})
    return result


@function_tool
async def production_kpi(ctx: RunContextWrapper[Context]) -> dict:
    """Compute production totals and yield from manufacturing batches."""
    return await _invoke(ctx.context, "production_kpi", {})


@function_tool
async def quality_issues(ctx: RunContextWrapper[Context]) -> dict:
    """Fetch quality anomalies and their severity."""
    return await _invoke(ctx.context, "quality_issues", {})


@function_tool
async def sales_analysis(ctx: RunContextWrapper[Context]) -> dict:
    """Compute sales count, units and revenue from order records."""
    return await _invoke(ctx.context, "sales_analysis", {})


@function_tool
async def inventory(ctx: RunContextWrapper[Context], sku: str) -> dict:
    """Fetch inventory and reorder threshold for a product SKU (e.g. P-100)."""
    return await _invoke(ctx.context, "inventory", {"sku": sku})


@function_tool
async def order_status(ctx: RunContextWrapper[Context], order_id: int) -> dict:
    """Fetch fulfillment status for an ERP sales order by its sales order ID. Does not read EIP approvals or purchase requests."""
    return await _invoke(ctx.context, "order_status", {"order_id": order_id})


@function_tool
async def approval_rules(ctx: RunContextWrapper[Context]) -> dict:
    """Read the general purchase approval policy. Does not read individual approval records."""
    return await _invoke(ctx.context, "approval_rules", {})


@function_tool
async def approval_status(ctx: RunContextWrapper[Context], approval_id: int) -> dict:
    """Read the decision or review status of an individual EIP approval by its approval ID."""
    return await _invoke(ctx.context, "approval_status", {"approval_id": approval_id})


TOOLS = [production_kpi, quality_issues, sales_analysis, inventory, order_status, approval_rules,
         approval_status]


async def respond(message: str, capability: str, role: str, caller: ToolCaller = call_tool) -> dict:
    ctx = Context(capability=capability, role=role, caller=caller)
    # Clearly labelled deterministic routing. Ambiguous queries produce no invented figures.
    normalized = message.lower()
    selected: list[tuple[str, dict[str, Any]]] = []
    if any(word in normalized for word in ("良率", "生產", "production", "yield", "kpi")):
        selected.append(("production_kpi", {}))
    if any(word in normalized for word in ("品質", "異常", "quality", "anomal")):
        selected.append(("quality_issues", {}))
    if any(word in normalized for word in ("銷售", "營收", "sales", "revenue")):
        selected.append(("sales_analysis", {}))
    if any(word in normalized for word in ("庫存", "inventory", "stock")):
        match = re.search(r"\bP-\d+\b", message, re.IGNORECASE)
        if match:
            selected.append(("inventory", {"sku": match.group(0).upper()}))
    if any(word in normalized for word in ("訂單", "order")):
        match = re.search(r"(?:訂單|order)\s*#?\s*(\d+)", message, re.IGNORECASE)
        if match:
            selected.append(("order_status", {"order_id": int(match.group(1))}))
    if any(word in normalized for word in ("簽核", "approval", "核准")):
        match = re.search(r"(?:簽核|approval)\s*#?\s*(\d+)", message, re.IGNORECASE)
        selected.append(("approval_status", {"approval_id": int(match.group(1))}) if match
                        else ("approval_rules", {}))
    if not selected:
        return {"mode": "mock", "answer": "Mock Mode：無法判斷查詢類型，請指定良率、品質、銷售、庫存 SKU、訂單編號或簽核。", "trace": []}
    for name, params in selected:
        if name == "approval_status" and role != "manager":
            raise PermissionError("Manager role required")
        await _invoke(ctx, name, params)
    summary = "；".join(f"{t['tool']}（{t['source']}）：{t['output']}" for t in ctx.trace)
    return {"mode": "mock", "answer": "Mock Mode（固定規則摘要，非 LLM 解讀）：" + summary,
            "trace": ctx.trace}
