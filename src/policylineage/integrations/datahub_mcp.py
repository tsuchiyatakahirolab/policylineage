from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from typing import Any

from policylineage.domain import Asset, CatalogSnapshot, LineageEdge
from policylineage.integrations.mcp_client import MCPToolError, ToolSession

READ_TOOLS = {"search", "get_entities", "get_lineage"}
WRITE_TOOLS = {"add_tags", "add_structured_properties", "save_document"}


class DataHubCapabilityError(RuntimeError):
    pass


class DataHubContextCollector:
    """Collect a policy-relevant, replayable DataHub snapshot through MCP."""

    async def collect(
        self,
        session: ToolSession,
        *,
        query: str = "/q tag:ControlledTechnicalData",
        filter_expression: str | None = None,
        max_hops: int = 3,
        max_results: int = 50,
    ) -> CatalogSnapshot:
        available = await session.list_tools()
        missing = READ_TOOLS - available
        if missing:
            raise DataHubCapabilityError(
                f"DataHub MCP server is missing required read tools: {sorted(missing)}"
            )

        search_arguments: dict[str, Any] = {
            "query": query,
            "num_results": max_results,
        }
        if filter_expression:
            search_arguments["filter"] = filter_expression
        context_calls = [
            f"search(query={query!r}, filter={filter_expression!r}, num_results={max_results})"
        ]
        search_payload = await session.call_tool("search", search_arguments)
        warnings: list[str] = []
        if _has_more(search_payload):
            warnings.append(
                f"Search response was truncated at max_results={max_results}; "
                "root set is incomplete"
            )
        root_entities = list(_search_entities(search_payload))
        root_urns = [entity["urn"] for entity in root_entities if entity.get("urn")]
        if not root_urns:
            return CatalogSnapshot(
                assets=[],
                edges=[],
                source="datahub-mcp",
                collection_scope={
                    "query": query,
                    "filter": filter_expression,
                    "max_hops": max_hops,
                    "max_results": max_results,
                },
                complete=not warnings,
                warnings=warnings,
                context_calls=context_calls,
            )

        stubs = {entity["urn"]: entity for entity in root_entities if entity.get("urn")}
        edges: dict[tuple[str, str], LineageEdge] = {}
        frontier = deque((urn, 0) for urn in root_urns)
        queried: set[str] = set()
        while frontier:
            current_urn, depth = frontier.popleft()
            if current_urn in queried:
                continue
            queried.add(current_urn)
            context_calls.append(f"get_lineage(urn={current_urn!r}, upstream=False, max_hops=1)")
            try:
                lineage_payload = await session.call_tool(
                    "get_lineage",
                    {
                        "urn": current_urn,
                        "upstream": False,
                        "max_hops": 1,
                        "max_results": max_results,
                    },
                )
            except MCPToolError as exc:
                warnings.append(str(exc))
                continue

            if _has_more(lineage_payload):
                warnings.append(f"Lineage response for {current_urn} was truncated")

            downstream_results = _lineage_results(lineage_payload, "downstreams")
            if depth >= max_hops:
                if downstream_results or _has_more(lineage_payload):
                    warnings.append(
                        f"Lineage from {current_urn} continues beyond max_hops={max_hops}"
                    )
                continue
            for result in downstream_results:
                entity = result.get("entity") or {}
                target_urn = entity.get("urn")
                if target_urn:
                    stubs[target_urn] = entity
                path_edges = _edges_from_paths(result.get("paths", []))
                if path_edges:
                    for upstream, downstream in path_edges:
                        edges[(upstream, downstream)] = LineageEdge(
                            upstream=upstream,
                            downstream=downstream,
                            transformation="DataHub lineage",
                        )
                        stubs.setdefault(upstream, {"urn": upstream})
                        stubs.setdefault(downstream, {"urn": downstream})
                elif target_urn and result.get("degree") == 1:
                    edges[(current_urn, target_urn)] = LineageEdge(
                        upstream=current_urn,
                        downstream=target_urn,
                        transformation="DataHub lineage",
                    )
                if target_urn:
                    frontier.append((target_urn, depth + 1))

        entity_urns = [urn for urn in stubs if not urn.startswith("urn:li:schemaField:")]
        context_calls.append(f"get_entities(urns={len(entity_urns)} assets)")
        details_payload = await session.call_tool("get_entities", {"urns": entity_urns})
        detail_entities = (
            details_payload if isinstance(details_payload, list) else [details_payload]
        )
        details = {
            entity["urn"]: entity
            for entity in detail_entities
            if isinstance(entity, dict) and entity.get("urn") and not entity.get("error")
        }
        unresolved_details = sorted(set(entity_urns) - set(details))
        warnings.extend(f"Entity details unresolved for {urn}" for urn in unresolved_details)

        assets = [
            _asset_from_entity(details.get(urn, stubs[urn]))
            for urn in entity_urns
            if urn in details or urn in stubs
        ]
        asset_urns = {asset.urn for asset in assets}
        valid_edges = [
            edge
            for edge in edges.values()
            if edge.upstream in asset_urns and edge.downstream in asset_urns
        ]
        dropped_edges = len(edges) - len(valid_edges)
        if dropped_edges:
            warnings.append(f"Dropped {dropped_edges} lineage edges with unresolved entities")

        return CatalogSnapshot(
            assets=assets,
            edges=valid_edges,
            source="datahub-mcp",
            collection_scope={
                "query": query,
                "filter": filter_expression,
                "max_hops": max_hops,
                "max_results": max_results,
            },
            complete=not warnings,
            warnings=warnings,
            context_calls=context_calls,
        )


def _search_entities(payload: Any) -> Iterable[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    results = payload.get("searchResults", [])
    return [
        result.get("entity", result)
        for result in results
        if isinstance(result, dict) and isinstance(result.get("entity", result), dict)
    ]


def _lineage_results(payload: Any, direction: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    direction_payload = payload.get(direction) or {}
    results = direction_payload.get("searchResults", [])
    return [result for result in results if isinstance(result, dict)]


def _edges_from_paths(paths: Any) -> list[tuple[str, str]]:
    edges: list[tuple[str, str]] = []
    if not isinstance(paths, list):
        return edges
    for path_wrapper in paths:
        path = path_wrapper.get("path", []) if isinstance(path_wrapper, dict) else []
        urns = [_lineage_node_urn(node) for node in path]
        urns = [urn for urn in urns if urn]
        edges.extend(zip(urns, urns[1:], strict=False))
    return edges


def _lineage_node_urn(node: Any) -> str | None:
    if not isinstance(node, dict):
        return None
    if node.get("type") == "SCHEMA_FIELD":
        parent = node.get("parent") or {}
        return parent.get("urn")
    return node.get("urn")


def _asset_from_entity(entity: dict[str, Any]) -> Asset:
    urn = entity["urn"]
    properties = _custom_properties(entity)
    return Asset(
        urn=urn,
        name=_entity_name(entity, urn),
        kind=_entity_kind(entity),
        platform=_platform_name(entity),
        owners=_owners(entity),
        tags=_tags(entity),
        properties=properties,
    )


def _entity_name(entity: dict[str, Any], urn: str) -> str:
    properties = entity.get("properties") or {}
    return str(
        entity.get("name")
        or properties.get("name")
        or properties.get("displayName")
        or urn.rsplit(":", 1)[-1]
    )


def _entity_kind(entity: dict[str, Any]) -> str:
    raw = str(entity.get("type") or entity.get("__typename") or "Asset")
    return raw.replace("_", " ").title()


def _platform_name(entity: dict[str, Any]) -> str:
    platform = entity.get("platform") or {}
    if isinstance(platform, str):
        return platform.rsplit(":", 1)[-1]
    properties = platform.get("properties") or {}
    return str(properties.get("displayName") or platform.get("name") or "DataHub")


def _owners(entity: dict[str, Any]) -> list[str]:
    ownership = entity.get("ownership") or {}
    owners: list[str] = []
    for association in ownership.get("owners", []):
        owner = association.get("owner") or {}
        properties = owner.get("properties") or {}
        name = properties.get("displayName") or properties.get("fullName") or owner.get("urn")
        if name:
            owners.append(str(name))
    return owners


def _tags(entity: dict[str, Any]) -> list[str]:
    tags_payload = entity.get("tags") or {}
    tags: list[str] = []
    for association in tags_payload.get("tags", []):
        tag = association.get("tag") or {}
        properties = tag.get("properties") or {}
        name = properties.get("name") or properties.get("displayName")
        if not name and tag.get("urn"):
            name = str(tag["urn"]).rsplit(":", 1)[-1]
        if name:
            tags.append(str(name))
    return tags


def _custom_properties(entity: dict[str, Any]) -> dict[str, Any]:
    properties_payload = entity.get("properties") or {}
    custom = properties_payload.get("customProperties") or entity.get("customProperties") or []
    output: dict[str, Any] = {}
    if isinstance(custom, dict):
        output.update({str(key): _coerce_value(value) for key, value in custom.items()})
    elif isinstance(custom, list):
        for item in custom:
            if not isinstance(item, dict):
                continue
            key = item.get("key") or item.get("name")
            if key:
                output[str(key)] = _coerce_value(item.get("value"))

    structured = entity.get("structuredProperties") or {}
    for item in structured.get("properties", []):
        definition = item.get("structuredProperty") or {}
        key = definition.get("urn")
        values = item.get("values", [])
        if key and values:
            output[str(key).rsplit(":", 1)[-1]] = _structured_value(values[0])
    return output


def _structured_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    for key in ("stringValue", "numberValue", "string", "double"):
        if key in value:
            return _coerce_value(value[key])
    return value


def _coerce_value(value: Any) -> Any:
    if isinstance(value, str):
        lowered = value.lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return value


def _has_more(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            (key == "hasMore" and child is True) or _has_more(child) for key, child in value.items()
        )
    if isinstance(value, list):
        return any(_has_more(child) for child in value)
    return False
