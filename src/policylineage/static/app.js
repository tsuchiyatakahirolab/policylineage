const $ = (selector) => document.querySelector(selector);
let payload;
let runtimeConfig = { writeback_enabled: false };
let staticMode = false;
let sessionRecords = [];

const shortUrn = (urn) => urn.split(",").at(-1).replace(")", "");
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;",
})[character]);

function captureStaticRecord(decision, overrides = {}) {
  const record = {
    id: decision.id,
    status: decision.status,
    policy_title: decision.policy_title,
    affected_asset_count: decision.affected_assets.length,
    writeback_state: "NOT_STARTED",
    superseded_by: null,
    ...overrides,
  };
  const existing = sessionRecords.findIndex((item) => item.id === decision.id);
  if (existing >= 0) sessionRecords[existing] = { ...sessionRecords[existing], ...record };
  else sessionRecords.unshift(record);
}

function renderRegistry(records) {
  $("#registry-records").innerHTML = records.map((record) => `
    <div class="registry-row" role="row">
      <strong class="registry-status ${escapeHtml(record.status.toLowerCase())}">${escapeHtml(record.status)}</strong>
      <span>${escapeHtml(record.policy_title)}</span>
      <span>${escapeHtml(record.affected_asset_count)}</span>
      <span>${escapeHtml(record.writeback_state)}</span>
      <code title="${escapeHtml(record.id)}">${escapeHtml(record.id)}</code>
    </div>
  `).join("");
}

async function refreshRegistry() {
  if (staticMode) {
    renderRegistry(sessionRecords);
    return;
  }
  const response = await fetch("/api/decisions?limit=8", { headers: apiHeaders() });
  if (!response.ok) return;
  renderRegistry((await response.json()).decisions);
}

async function loadDemo() {
  const [response, statusResponse] = await Promise.allSettled([
    fetch("/api/demo"),
    fetch("/api/status"),
  ]);
  if (response.status === "fulfilled" && response.value.ok) {
    payload = await response.value.json();
    if (statusResponse.status === "fulfilled" && statusResponse.value.ok) {
      runtimeConfig = await statusResponse.value.json();
    }
  } else {
    staticMode = true;
    const fallback = await fetch("./static/fixtures/block.json");
    if (!fallback.ok) throw new Error("Could not load the demo scenario");
    payload = await fallback.json();
  }
  $("#policy-text").value = payload.scenario.policy_text;
  $("#disclaimer").textContent = payload.scenario.disclaimer;
  $("#live-auth").classList.toggle("hidden", runtimeConfig.catalog_mode !== "datahub");
  $("#live-approval").classList.toggle("hidden", !runtimeConfig.writeback_enabled);
  updateRuntimeStatus();
}

function apiHeaders() {
  const headers = { "Content-Type": "application/json" };
  if (runtimeConfig.catalog_mode === "datahub") {
    headers.Authorization = `Bearer ${$("#api-token").value}`;
  }
  return headers;
}

function updateRuntimeStatus() {
  const source = payload?.runtime?.catalog_source ?? "unknown";
  const complete = payload?.runtime?.graph_complete;
  $("#runtime-status").textContent = source === "datahub-mcp"
    ? `DataHub MCP ${complete ? "verified" : "partial"}`
    : staticMode ? "Static verified rehearsal" : "Demo context loaded";
}

function renderDecision() {
  const { decision, catalog } = payload;
  const maxHop = decision.exposures.length
    ? Math.max(...decision.exposures.map((item) => item.hops))
    : 0;
  $("#decision-state").dataset.status = decision.status;
  $("#status").textContent = decision.status;
  $("#status-icon").textContent = decision.status === "ALLOW"
    ? "✓"
    : decision.status === "REVIEW" ? "!" : "×";
  $("#decision-id").textContent = decision.id;
  $("#rationale").textContent = decision.findings[0]?.rationale
    ?? "No controlled asset matches the compiled policy predicates.";
  $("#affected-count").textContent = decision.affected_assets.length;
  $("#exposure-score").textContent = Math.round(decision.exposure_score);
  $("#confidence").textContent = `${Math.round(decision.evidence_confidence * 100)}%`;
  $("#max-hops").textContent = maxHop;
  $("#digest").textContent = decision.digest;
  $("#graph-caption").textContent = `${catalog.edges.length} EDGES / ${decision.exposures.length} OBSERVED EXPOSURES`;
  $("#extraction-trace").textContent = payload.runtime.extraction_trace.join(" · ");
  $("#context-trace").textContent = payload.runtime.context_calls.join(" → ");
  $("#coverage-state").textContent = decision.graph_complete
    ? "COMPLETE"
    : `PARTIAL · ${decision.graph_warnings.join(" · ")}`;

  const exposureByUrn = new Map(decision.exposures.map((item) => [item.affected_urn, item]));
  const levels = Array.from({ length: maxHop + 1 }, (_, hop) =>
    decision.affected_assets.filter((asset) => exposureByUrn.get(asset.urn)?.hops === hop)
  );
  $("#lineage").innerHTML = decision.exposures.length ? levels.map((assets, hop) => `
    <div class="lineage-level">
      <span class="hop-label">${hop === 0 ? "MATCH" : `HOP ${hop}`}</span>
      ${assets.map((asset) => `
        <article class="asset-node ${hop === 0 ? "root" : ""} ${asset.properties.external_access ? "external" : ""}">
          <span class="asset-kind">${asset.kind.toUpperCase()} / ${asset.platform.toUpperCase()}</span>
          <h3>${asset.name}</h3>
          <p>Owner: ${asset.owners[0] ?? "Unassigned"}</p>
          <p>${asset.properties.external_access ? "External transfer surface" : shortUrn(asset.urn)}</p>
        </article>
      `).join("")}
    </div>
  `).join("") : `
    <div class="clear-state">
      <strong>No governed exposure path remains</strong>
      <span>The replacement catalog was recompiled against the same policy evidence.</span>
    </div>
  `;

  const evidence = [...decision.supporting_evidence, ...decision.challenging_evidence];
  $("#evidence-list").innerHTML = evidence.map((item) => `
    <article class="evidence-item">
      <span class="polarity ${item.polarity.toLowerCase()}">${item.polarity}</span>
      <div><h3>${item.title}</h3><p>${item.excerpt}</p><small>${item.locator} · ${Math.round(item.confidence * 100)}% source confidence</small></div>
    </article>
  `).join("");

  const grouped = Object.groupBy(decision.writeback_plan, (item) => item.tool);
  $("#writeback-list").innerHTML = Object.entries(grouped).map(([tool, items]) => `
    <div class="writeback-item"><span>${tool}</span><span>${items.length} proposed action${items.length > 1 ? "s" : ""}</span></div>
  `).join("");
  $("#remediation-button").classList.toggle("hidden", decision.status !== "BLOCK");
}

$("#analyze-button").addEventListener("click", async () => {
  $("#idle-state").classList.add("hidden");
  $("#decision-state").classList.add("hidden");
  $("#loading-state").classList.remove("hidden");
  $("#approval-message").textContent = "";
  try {
    if (staticMode) {
      const [response] = await Promise.all([
        fetch("./static/fixtures/block.json"),
        new Promise((resolve) => setTimeout(resolve, 900)),
      ]);
      if (!response.ok) throw new Error("Static evidence bundle unavailable");
      payload = await response.json();
    } else {
      const [response] = await Promise.all([
        fetch("/api/analyze", {
          method: "POST",
          headers: apiHeaders(),
          body: JSON.stringify({
            query: "/q tag:ControlledTechnicalData",
            policy_text: $("#policy-text").value,
          }),
        }),
        new Promise((resolve) => setTimeout(resolve, 900)),
      ]);
      if (!response.ok) throw new Error(`Analysis failed (${response.status})`);
      payload = await response.json();
    }
    if (staticMode) captureStaticRecord(payload.decision);
    updateRuntimeStatus();
    renderDecision();
    await refreshRegistry();
    $("#decision-state").classList.remove("hidden");
    $("#details").classList.remove("hidden");
    $("#details").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    $("#idle-state").classList.remove("hidden");
    $("#disclaimer").textContent = error.message;
  } finally {
    $("#loading-state").classList.add("hidden");
  }
});

$("#approval-button").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Recording reviewed bundle…";
  try {
    const decision = payload.decision;
    if (staticMode) {
      captureStaticRecord(payload.decision, { writeback_state: "APPROVED_PREVIEW" });
      renderRegistry(sessionRecords);
      button.textContent = "Approval recorded — static rehearsal only";
      button.classList.add("approved");
      $("#approval-message").textContent = "Run the FastAPI app for the durable SQLite and DataHub writeback path.";
      return;
    }
    const response = await fetch(`/api/decisions/${decision.id}/approve`, {
      method: "POST",
      headers: apiHeaders(),
      body: JSON.stringify({
        approved_by: "demo.responsible.officer",
        digest: decision.digest,
        approval_secret: runtimeConfig.writeback_enabled
          ? $("#approval-secret").value
          : null,
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail ?? "Approval failed");
    button.textContent = result.state === "COMPLETED"
      ? "Approved and written back to DataHub"
      : "Approval recorded — live writeback paused";
    button.classList.add("approved");
    $("#approval-message").textContent = result.message ?? "Governed action completed.";
    await refreshRegistry();
  } catch (error) {
    button.disabled = false;
    button.textContent = "Retry responsible-officer approval";
    $("#approval-message").textContent = error.message;
  }
});

$("#remediation-button").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Replacing source and recompiling lineage…";
  try {
    const prior = payload.decision;
    const response = staticMode
      ? await fetch("./static/fixtures/allow.json")
      : await fetch(`/api/decisions/${prior.id}/remediate`, {
        method: "POST",
        headers: apiHeaders(),
        body: JSON.stringify({
          digest: prior.digest,
          policy_text: $("#policy-text").value,
          remediation: "replace_with_public_benchmark",
        }),
      });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail ?? "Revalidation failed");
    payload = result;
    if (staticMode) {
      const previous = sessionRecords.find((item) => item.id === prior.id);
      if (previous) previous.superseded_by = result.decision.id;
      captureStaticRecord(result.decision);
    }
    renderDecision();
    await refreshRegistry();
    $("#revalidation-message").textContent = `${result.revalidation.status_transition} · prior evidence bundle superseded`;
    $("#approval-button").disabled = false;
    $("#approval-button").classList.remove("approved");
    $("#approval-button").textContent = "Approve new evidence bundle";
  } catch (error) {
    button.disabled = false;
    button.textContent = "Retry public-data replacement";
    $("#revalidation-message").textContent = error.message;
  }
});

$("#download-button").addEventListener("click", () => {
  const bundle = {
    exported_at: new Date().toISOString(),
    scenario: payload.scenario,
    runtime: payload.runtime,
    catalog: payload.catalog,
    decision: payload.decision,
    revalidation: payload.revalidation ?? null,
  };
  const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${payload.decision.id}-evidence-bundle.json`;
  link.click();
  URL.revokeObjectURL(url);
});

loadDemo().catch((error) => {
  $("#disclaimer").textContent = error.message;
  $("#analyze-button").disabled = true;
});
