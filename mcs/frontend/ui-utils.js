// 공용 DOM 생성 헬퍼 + 포맷터 + 토스트 알림.

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (v !== undefined && v !== null) node.setAttribute(k, v);
  }
  for (const child of [].concat(children)) {
    if (child === undefined || child === null || child === false) continue;
    node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

let toastRoot = null;
export function toast(message, kind = "info") {
  if (!toastRoot) {
    toastRoot = document.getElementById("toast-root");
  }
  const item = el("div", { class: `toast toast-${kind}` }, message);
  toastRoot.appendChild(item);
  requestAnimationFrame(() => item.classList.add("show"));
  setTimeout(() => {
    item.classList.remove("show");
    setTimeout(() => item.remove(), 220);
  }, kind === "error" ? 4200 : 2600);
}

export function errMsg(e) {
  return e && e.code ? `[${e.code}] ${e.message}` : (e && e.message) || String(e);
}

// ---- 표시용 매핑 테이블 (백엔드 ammr_decode.py / RMS API 문서와 동일한 값) --------
export const NAV_STATE_NAMES = {
  0: "작업없음", 1: "대기", 2: "이동중", 3: "일시정지", 4: "완료", 5: "실패", 6: "종료",
};
export const AMR_STATUS_NAMES = {
  MOV: "이동중", WAIT: "상부작업대기", STP: "정지", ERR: "에러",
};
export const RUN_STATE_NAMES = {
  RUN: "진행중", DONE: "완료", FAIL: "실패", CNCL: "취소됨", INTR: "재시작중단",
};
export const RUN_STATE_KIND = {
  RUN: "info", DONE: "ok", FAIL: "error", CNCL: "muted", INTR: "muted",
};

export function fmtNum(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return Number(v).toFixed(digits);
}

export function fmtTime(ms) {
  if (!ms) return "—";
  const d = new Date(ms);
  return d.toLocaleTimeString("ko-KR", { hour12: false });
}

export function badge(text, kind = "muted") {
  return el("span", { class: `badge badge-${kind}` }, text);
}
