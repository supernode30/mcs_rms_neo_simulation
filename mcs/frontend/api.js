// MCS REST API 클라이언트. 같은 오리진에서 서빙되므로 상대경로만 사용한다.
const BASE_KEY = "ammr_ui_base_url";

export function getBaseUrl() {
  return localStorage.getItem(BASE_KEY) || "";
}
export function setBaseUrl(url) {
  localStorage.setItem(BASE_KEY, url || "");
}

async function request(method, path, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(getBaseUrl() + path, opts);
  } catch (e) {
    const err = new Error("네트워크 오류: MCS 서버에 접속할 수 없습니다 (" + e.message + ")");
    err.code = "NETWORK_ERROR";
    throw err;
  }
  let data = null;
  const text = await res.text();
  if (text) {
    try { data = JSON.parse(text); } catch (_) { data = text; }
  }
  if (!res.ok) {
    // FastAPI 오류 응답은 {"detail": {"code": "...", "message": "..."}} 형태
    const detail = (data && typeof data === "object" && data.detail) || {};
    const err = new Error(detail.message || (typeof data === "string" ? data : res.statusText) || "요청 실패");
    err.code = detail.code || `HTTP_${res.status}`;
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  // ---- system ----------------------------------------------------------
  health: () => request("GET", "/api/system/health"),
  heartbeat: () => request("POST", "/api/system/heartbeat"),
  events: () => request("GET", "/api/system/events"),

  // ---- amr 제어 (RMS 경유) ------------------------------------------------
  listAmrs: () => request("GET", "/api/amr"),
  getAmr: (id) => request("GET", `/api/amr/${id}`),
  getAmrCached: (id) => request("GET", `/api/amr/${id}/cached`),
  listZones: () => request("GET", "/api/amr/zones/list"),
  moveToZone: (id, zone) => request("POST", `/api/amr/${id}/move`, { zone }),
  halt: (id) => request("POST", `/api/amr/${id}/halt`),
  suspend: (id) => request("POST", `/api/amr/${id}/suspend`),
  resume: (id) => request("POST", `/api/amr/${id}/resume`),
  charge: (id) => request("POST", `/api/amr/${id}/charge`),

  // ---- 카탈로그 (action/unit/scenario/zone) --------------------------------
  listActions: () => request("GET", "/api/catalog/actions"),
  createAction: (body) => request("POST", "/api/catalog/actions", body),
  updateAction: (id, body) => request("PUT", `/api/catalog/actions/${id}`, body),
  deleteAction: (id) => request("DELETE", `/api/catalog/actions/${id}`),

  listUnits: () => request("GET", "/api/catalog/units"),
  createUnit: (body) => request("POST", "/api/catalog/units", body),
  updateUnit: (id, body) => request("PUT", `/api/catalog/units/${id}`, body),
  deleteUnit: (id) => request("DELETE", `/api/catalog/units/${id}`),

  listScenarios: () => request("GET", "/api/catalog/scenarios"),
  createScenario: (body) => request("POST", "/api/catalog/scenarios", body),
  updateScenario: (id, body) => request("PUT", `/api/catalog/scenarios/${id}`, body),
  deleteScenario: (id) => request("DELETE", `/api/catalog/scenarios/${id}`),

  setZone: (zoneNo, body) => request("PUT", `/api/catalog/zones/${zoneNo}`, body),

  // ---- run --------------------------------------------------------------
  runStart: (amrId, scenarioId) => request("POST", "/api/run/start", { amr_id: amrId, scenario_id: scenarioId }),
  getRun: (runId) => request("GET", `/api/run/${runId}`),
  listActiveRuns: () => request("GET", "/api/run/active/list"),
  cancelRun: (runId) => request("POST", `/api/run/${runId}/cancel`),
  runHistory: () => request("GET", "/api/run/history/all"),

  // ---- 정책 ---------------------------------------------------------------
  getChargePolicy: () => request("GET", "/api/policy/charge"),
  setChargePolicy: (body) => request("PUT", "/api/policy/charge", body),
  getRunConfig: () => request("GET", "/api/policy/run-config"),
  setRunConfig: (body) => request("PUT", "/api/policy/run-config", body),

  // ---- AMMR (0x1B 로봇 실시간 상태) ------------------------------------------
  ammrHealth: () => request("GET", "/api/ammr/health"),
  ammrSystem: (id) => request("GET", `/api/ammr/${id}/amr/system`),
  ammrNavigation: (id) => request("GET", `/api/ammr/${id}/amr/navigation`),
  ammrStatus: (id) => request("GET", `/api/ammr/${id}/amr/status`),
  ammrBms: (id) => request("GET", `/api/ammr/${id}/amr/bms`),
  ammrRawAmr: (id) => request("GET", `/api/ammr/${id}/status`),
};
