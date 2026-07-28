from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path

from fastapi.testclient import TestClient

from policylineage.api import app

ROOT = Path(__file__).parents[1]
INDEX = ROOT / "src" / "policylineage" / "static" / "index.html"


class SurfaceParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.local_assets: list[str] = []
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(values["id"] or "")
        source = values.get("src") or values.get("href")
        if source and source.startswith(("./assets/", "./static/")):
            self.local_assets.append(source)
        meta_key = values.get("property") or values.get("name")
        if tag == "meta" and meta_key and values.get("content"):
            self.meta[meta_key] = values["content"] or ""


def test_public_surface_has_unique_controls_and_resolvable_assets() -> None:
    parser = SurfaceParser()
    parser.feed(INDEX.read_text(encoding="utf-8"))

    assert len(parser.ids) == len(set(parser.ids))
    assert {"motion-field", "proof-video", "video-toggle", "compiler"} <= set(parser.ids)
    assert parser.meta["og:image"].endswith("/static/og.png")
    assert parser.meta["twitter:card"] == "summary_large_image"

    for reference in parser.local_assets:
        if reference.startswith("./assets/"):
            resolved = ROOT / "docs" / "assets" / reference.removeprefix("./assets/")
        else:
            resolved = (
                ROOT / "src" / "policylineage" / "static" / reference.removeprefix("./static/")
            )
        assert resolved.is_file(), f"Missing public asset: {reference}"


def test_motion_surface_preserves_reduced_motion_and_product_boundary() -> None:
    html = INDEX.read_text(encoding="utf-8")
    css = (INDEX.parent / "styles.css").read_text(encoding="utf-8")
    javascript = (INDEX.parent / "app.js").read_text(encoding="utf-8")

    assert "Extraction proposes typed rules" in html
    assert "Tested code owns the verdict" in html
    assert "Exposure and evidence confidence are never collapsed" in html
    assert "docs/judge-guide.md" in html
    assert "prefers-reduced-motion: reduce" in css
    assert "IntersectionObserver" in javascript
    assert "document.hidden" in javascript


def test_public_proof_numbers_match_captured_live_datahub_evidence() -> None:
    html = INDEX.read_text(encoding="utf-8")
    evidence = json.loads((ROOT / "examples" / "live-datahub-evidence.json").read_text())

    assert evidence["mcp_context"]["catalog_assets_resolved"] == 8
    assert evidence["mcp_context"]["lineage_edges_resolved"] == 7
    assert len(evidence["approved_writeback"]["results"]) == 3
    assert evidence["decision"]["exposure_score"] == 100
    assert evidence["decision"]["evidence_confidence"] == 0.84
    assert "Live DataHub assets resolved" in html
    assert "Lineage edges verified" in html
    assert "Approved mutation tools" in html


def test_fastapi_serves_motion_assets() -> None:
    client = TestClient(app)
    assert client.get("/").status_code == 200

    social = client.get("/static/og.png")
    assert social.status_code == 200
    assert social.headers["content-type"] == "image/png"

    video = client.get("/assets/policylineage-demo.mp4")
    assert video.status_code == 200
    assert video.headers["content-type"] == "video/mp4"
