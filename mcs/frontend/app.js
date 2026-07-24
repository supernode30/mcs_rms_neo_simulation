import { api, getBaseUrl, setBaseUrl } from "./api.js";
import { mountMap } from "./mapview.js";
import { mountMonitoring } from "./monitoring.js";
import { mountScheduling } from "./scheduling.js";
import { el, toast, errMsg, badge } from "./ui-utils.js";

const POLL_KEY = "ammr_ui_poll_ms";
const view = document.getElementById("view");
const tabButtons = document.querySelectorAll(".tab-btn");
const rmsBadge = document.getElementById("rms-badge");
const ammrBadge = document.getElementById("ammr-badge");
const pollSelect = document.getElementById("poll-interval");
const settingsBtn = document.getElementById("settings-btn");
const settingsPanel = document.getElementById("settings-panel");
const baseUrlInput = document.getElementById("base-url-input");

let currentTab = "monitoring";
let currentMount = null;
let pollTimer = null;

function switchTab(tab) {
  if (currentMount && currentMount.unmount) currentMount.unmount();
  currentTab = tab;
  tabButtons.forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  if (tab === "monitoring") currentMount = mountMonitoring(view);
  else if (tab === "map") currentMount = mountMap(view);
  else currentMount = mountScheduling(view);
}

tabButtons.forEach((btn) => btn.addEventListener("click", () => {
  switchTab(btn.dataset.tab);
  history.replaceState(null, "", "#" + btn.dataset.tab);
}));

// URL 해시(예: /ui/#scheduling)로 들어오면 그 탭부터 시작 — 대시보드의 "작업설정" 링크가 이걸로 동작함.
const initialTab = location.hash.replace("#", "");
if (["monitoring", "map", "scheduling"].includes(initialTab)) {
  switchTab(initialTab);
} else {
  switchTab("monitoring");
}

async function pollHealth() {
  try {
    const h = await api.health();
    rmsBadge.className = "conn-badge " + (h.rms_connected ? "ok" : "error");
    rmsBadge.textContent = "RMS " + (h.rms_connected ? "연결됨" : "끊김");
  } catch (e) {
    rmsBadge.className = "conn-badge error";
    rmsBadge.textContent = "RMS 확인불가";
  }
  try {
    const h = await api.ammrHealth();
    const anyConnected = h.ammr_connected;
    ammrBadge.className = "conn-badge " + (anyConnected ? "ok" : "muted");
    ammrBadge.textContent = "AMMR " + (anyConnected ? `연결됨 (${h.frames_total} frames)` : "대기중");
  } catch (e) {
    ammrBadge.className = "conn-badge error";
    ammrBadge.textContent = "AMMR 확인불가";
  }
}

function schedulePoll() {
  if (pollTimer) clearInterval(pollTimer);
  const ms = Number(pollSelect.value);
  localStorage.setItem(POLL_KEY, ms);
  pollTimer = setInterval(() => {
    pollHealth();
    if (currentMount && currentMount.refresh) currentMount.refresh(false);
  }, ms);
}

pollSelect.value = localStorage.getItem(POLL_KEY) || "1000";
pollSelect.addEventListener("change", schedulePoll);

settingsBtn.addEventListener("click", () => settingsPanel.classList.toggle("hidden"));
baseUrlInput.value = getBaseUrl();
baseUrlInput.addEventListener("change", () => {
  setBaseUrl(baseUrlInput.value.trim());
  toast("API base URL 변경됨 — 새로고침합니다", "info");
  setTimeout(() => location.reload(), 700);
});

pollHealth();
schedulePoll();
