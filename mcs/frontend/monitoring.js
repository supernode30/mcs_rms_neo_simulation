import { api } from "./api.js";
import { el, clear, toast, errMsg, NAV_STATE_NAMES, AMR_STATUS_NAMES, RUN_STATE_NAMES, RUN_STATE_KIND, fmtNum, fmtTime, badge } from "./ui-utils.js";

export function mountMonitoring(root) {
  let selectedAmrId = 1;
  let knownAmrIds = [1];
  let scenarios = [];
  let zones = [];

  clear(root);

  // ---- 레이아웃 뼈대 ------------------------------------------------------
  const amrSelect = el("select", { id: "mon-amr-select" });
  const topBar = el("div", { class: "row wrap gap between" }, [
    el("div", { class: "row gap" }, [
      el("label", { class: "field-label" }, "AMR"),
      amrSelect,
    ]),
    el("div", { class: "row gap" }, [
      el("button", { class: "btn ghost", onclick: () => refresh(true) }, "지금 새로고침"),
    ]),
  ]);

  const rmsCard = el("div", { class: "card" });
  const ammrCard = el("div", { class: "card" });
  const controlCard = el("div", { class: "card" });
  const runCard = el("div", { class: "card" });
  const activeRunsBox = el("div", { class: "stack" });
  const eventsCard = el("div", { class: "card" });
  const eventsBox = el("div", { class: "log-box" });

  root.appendChild(el("div", { class: "view-header" }, [
    el("h2", {}, "모니터링"),
    el("p", { class: "muted" }, "RMS(주행/작업 스케줄링)와 AMMR(로봇 실측 상태) 두 채널을 각각 표시합니다. 값이 다르면 정상입니다 — 서로 다른 소스입니다."),
  ]));
  root.appendChild(topBar);

  const grid = el("div", { class: "grid-2" }, [rmsCard, ammrCard]);
  root.appendChild(grid);
  root.appendChild(controlCard);

  runCard.appendChild(el("h3", {}, "Run 실행"));
  root.appendChild(runCard);

  eventsCard.appendChild(el("h3", {}, "최근 이벤트 로그"));
  eventsCard.appendChild(eventsBox);
  root.appendChild(eventsCard);

  amrSelect.addEventListener("change", () => {
    selectedAmrId = Number(amrSelect.value);
    refresh(true);
  });

  // ---- RMS 카드 -----------------------------------------------------------
  function renderRmsCard(amr) {
    clear(rmsCard);
    rmsCard.appendChild(el("h3", {}, "RMS 관점 (주행/작업 스케줄링)"));
    if (!amr) {
      rmsCard.appendChild(el("p", { class: "muted" }, "데이터 없음"));
      return;
    }
    const statusKind = amr.status === "ERR" ? "error" : amr.status === "STP" ? "muted" : "info";
    rmsCard.appendChild(el("div", { class: "kv-grid" }, [
      el("span", { class: "k" }, "주행 상태"),
      el("span", { class: "v" }, [badge(`${amr.status} · ${AMR_STATUS_NAMES[amr.status] || amr.status}`, statusKind)]),
      el("span", { class: "k" }, "배터리 (RMS)"),
      el("span", { class: "v" }, `${fmtNum(amr.battery, 0)}%`),
      el("span", { class: "k" }, "현재 Zone"),
      el("span", { class: "v" }, String(amr.zone_no ?? "—")),
      el("span", { class: "k" }, "진행중 시나리오"),
      el("span", { class: "v" }, amr.active_run_name || "—"),
    ]));
  }

  // ---- AMMR 카드 ----------------------------------------------------------
  function gaugeSVG(percent, color, size = 92, label = "") {
    const r = size / 2 - 7;
    const c = 2 * Math.PI * r;
    const pct = Math.max(0, Math.min(100, percent));
    const offset = c * (1 - pct / 100);
    return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="#E4E9E6" stroke-width="7"/>
      <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="7"
        stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${offset}"
        transform="rotate(-90 ${size / 2} ${size / 2})"/>
      <text x="${size / 2}" y="${size / 2 - 2}" text-anchor="middle" font-size="17" font-weight="700" fill="#242A28">${pct.toFixed(0)}%</text>
      <text x="${size / 2}" y="${size / 2 + 16}" text-anchor="middle" font-size="9.5" fill="#5B6663">${label}</text>
    </svg>`;
  }

  function compassSVG(headingRad, size = 92) {
    const deg = (headingRad * 180) / Math.PI;
    return `<svg width="${size}" height="${size}" viewBox="0 0 100 100">
      <circle cx="50" cy="50" r="45" fill="none" stroke="#D6DDD8" stroke-width="1.5"/>
      <text x="50" y="15" text-anchor="middle" font-size="10" fill="#5B6663">0°</text>
      <text x="50" y="94" text-anchor="middle" font-size="9" fill="#8B958F">180°</text>
      <text x="9" y="54" text-anchor="middle" font-size="9" fill="#8B958F">90°</text>
      <text x="91" y="54" text-anchor="middle" font-size="9" fill="#8B958F">-90°</text>
      <g transform="rotate(${-deg} 50 50)">
        <polygon points="50,12 44,54 50,46 56,54" fill="#A34B3E"/>
        <circle cx="50" cy="50" r="4" fill="#45607C"/>
      </g>
      <text x="50" y="70" text-anchor="middle" font-size="10" font-weight="700" fill="#242A28">${deg.toFixed(0)}°</text>
    </svg>`;
  }

  function tile(label, value, valueClass = "") {
    return el("div", { class: "stat-tile" }, [
      el("div", { class: "stat-tile-label" }, label),
      el("div", { class: `stat-tile-value ${valueClass}` }, value),
    ]);
  }

  function renderAmmrCard(sys, raw) {
    clear(ammrCard);
    ammrCard.appendChild(el("h3", {}, "AMMR 관점 (로봇 실측 상태 — 전체)"));
    const connected = sys && sys.connection && sys.connection.is_connected;

    const headerRow = el("div", { class: "row gap wrap", style: "margin-bottom:10px" }, [
      badge(connected ? "CONNECTED" : "DISCONNECTED", connected ? "ok" : "error"),
      el("span", { class: "muted small" }, `마지막 heartbeat: ${sys ? fmtTime(sys.connection && sys.connection.last_heartbeat) : "—"}`),
      el("span", { class: "muted small" }, sys ? `프로토콜 ${sys.version}` : ""),
    ]);
    ammrCard.appendChild(headerRow);

    if (!raw || !raw.navigation_status) {
      ammrCard.appendChild(el("p", { class: "muted" }, "데이터 없음 (AMMR 미연결이거나 아직 프레임을 받지 못했습니다)"));
      return;
    }

    const battPct = raw.battery_status?.battery_percent ?? 0;
    const battColor = battPct < 15 ? "#A34B3E" : battPct < 35 ? "#9C7530" : "#2F6B66";
    const confPct = (raw.localization_confidence?.confidence ?? 0) * 100;

    const gaugeRow = el("div", { class: "row gap wrap gauge-row" }, [
      el("div", { class: "gauge-box", html: gaugeSVG(battPct, battColor, 92, "배터리") }),
      el("div", { class: "gauge-box", html: gaugeSVG(confPct, "#45607C", 92, "위치신뢰도") }),
      el("div", { class: "gauge-box", html: compassSVG(raw.pose_update?.yaw ?? 0, 92) }),
    ]);
    ammrCard.appendChild(gaugeRow);

    const nav = raw.navigation_status || {};
    const work = raw.work_status || {};
    const vel = raw.velocity || {};
    const mode = raw.robot_mode || {};
    const loc = raw.localization_status || {};
    const chg = raw.charging_status || {};
    const obs = raw.obstacle_status || {};
    const pose = raw.pose_update || {};

    const navKind = nav.status === 2 ? "info" : nav.status === 5 ? "error" : "muted";
    const obsKind = obs.obstacle && obs.obstacle !== 0 ? "error" : "ok";

    ammrCard.appendChild(el("div", { class: "stat-tile-grid" }, [
      tile("위치 (x, y)", `${fmtNum(pose.x)}, ${fmtNum(pose.y)}`),
      tile("헤딩", `${fmtNum(pose.yaw)} rad`),
      tile("선속도", `${fmtNum(vel.linear_velocity)} m/s`),
      tile("각속도", `${fmtNum(vel.angular_velocity)} rad/s`),
      tile("내비게이션 상태", el("span", {}, [badge(nav.status_name || "—", navKind)])),
      tile("작업 상태", work.work_status_name || "—"),
      tile("동작 모드", mode.mode || "—"),
      tile("위치추정", loc.localization_status_name || "—"),
      tile("충전 상태", chg.charging ? "충전중" : "OFF"),
      tile("장애물", el("span", {}, [badge(obs.obstacle_name || "NONE", obsKind)])),
    ]));
  }

  // ---- 제어 카드 -----------------------------------------------------------
  const zoneSelect = el("select", { id: "mon-zone-select" });
  function renderControlCard() {
    clear(controlCard);
    controlCard.appendChild(el("h3", {}, "AMR 제어"));
    const moveRow = el("div", { class: "row gap wrap" }, [
      zoneSelect,
      el("button", { class: "btn primary", onclick: onMove }, "이동"),
      el("button", { class: "btn", onclick: onHalt }, "비상정지 (Halt)"),
      el("button", { class: "btn", onclick: onSuspend }, "일시중지"),
      el("button", { class: "btn", onclick: onResume }, "재개"),
      el("button", { class: "btn", onclick: onCharge }, "충전소 귀환"),
    ]);
    controlCard.appendChild(moveRow);
  }

  async function onMove() {
    const zone = Number(zoneSelect.value);
    if (!zone) return toast("Zone 을 선택하세요", "error");
    try {
      await api.moveToZone(selectedAmrId, zone);
      toast(`AMR ${selectedAmrId} → Zone ${zone} 이동 지시 전송됨`, "ok");
    } catch (e) { toast(errMsg(e), "error"); }
  }
  async function onHalt() {
    try { await api.halt(selectedAmrId); toast("비상정지 지시 전송됨", "ok"); }
    catch (e) { toast(errMsg(e), "error"); }
  }
  async function onSuspend() {
    try { await api.suspend(selectedAmrId); toast("일시중지 지시 전송됨", "ok"); }
    catch (e) { toast(errMsg(e), "error"); }
  }
  async function onResume() {
    try { await api.resume(selectedAmrId); toast("재개 지시 전송됨", "ok"); }
    catch (e) { toast(errMsg(e), "error"); }
  }
  async function onCharge() {
    try { await api.charge(selectedAmrId); toast("충전소 귀환 지시 전송됨", "ok"); }
    catch (e) { toast(errMsg(e), "error"); }
  }

  // ---- Run 실행 카드 --------------------------------------------------------
  const scenarioSelect = el("select", { id: "mon-scenario-select" });
  function renderRunForm() {
    const existing = runCard.querySelector(".run-form-row");
    if (existing) existing.remove();
    const row = el("div", { class: "row gap wrap run-form-row" }, [
      el("label", { class: "field-label" }, "시나리오"),
      scenarioSelect,
      el("button", { class: "btn primary", onclick: onRunStart }, "Run 시작"),
    ]);
    runCard.insertBefore(row, activeRunsBox);
  }
  runCard.appendChild(activeRunsBox);

  async function onRunStart() {
    const scenarioId = Number(scenarioSelect.value);
    if (!scenarioId) return toast("시나리오를 선택하세요", "error");
    try {
      const res = await api.runStart(selectedAmrId, scenarioId);
      toast(`Run 시작됨 (run_id=${res.run_id})`, "ok");
      refresh(true);
    } catch (e) { toast(errMsg(e), "error"); }
  }

  async function onCancelRun(runId) {
    try { await api.cancelRun(runId); toast(`Run ${runId} 취소 요청됨`, "ok"); refresh(true); }
    catch (e) { toast(errMsg(e), "error"); }
  }

  function renderActiveRuns(runs) {
    clear(activeRunsBox);
    if (!runs.length) {
      activeRunsBox.appendChild(el("p", { class: "muted" }, "진행 중인 Run 없음"));
      return;
    }
    for (const r of runs) {
      const pct = r.total ? Math.round((r.step_index / r.total) * 100) : 0;
      activeRunsBox.appendChild(el("div", { class: "run-item" }, [
        el("div", { class: "row between" }, [
          el("span", {}, [
            el("strong", {}, `run_id ${r.run_id}`), ` · AMR ${r.amr_id} · scenario ${r.scenario_id} `,
            badge(RUN_STATE_NAMES[r.state] || r.state, RUN_STATE_KIND[r.state] || "muted"),
          ]),
          el("button", { class: "btn small", onclick: () => onCancelRun(r.run_id) }, "취소"),
        ]),
        el("div", { class: "progress" }, [
          el("div", { class: "progress-bar", style: `width:${pct}%` }),
        ]),
        el("div", { class: "muted small" }, `${r.step_index}/${r.total} 단계 (${pct}%) · 시작: ${r.started_at || "—"}`),
      ]));
    }
  }

  function renderEvents(events) {
    clear(eventsBox);
    const recent = events.slice(-30).reverse();
    if (!recent.length) {
      eventsBox.appendChild(el("p", { class: "muted" }, "이벤트 없음"));
      return;
    }
    for (const e of recent) {
      eventsBox.appendChild(el("div", { class: "log-line" }, [
        el("span", { class: "log-tag" }, e.event || e.type || "EVT"),
        el("span", { class: "mono small" }, JSON.stringify(e.data || e)),
      ]));
    }
  }

  async function refreshDropdowns() {
    try {
      const amrs = await api.listAmrs();
      knownAmrIds = amrs.map((a) => a.amr_id);
      const prevAmr = amrSelect.value;
      clear(amrSelect);
      for (const id of knownAmrIds) amrSelect.appendChild(el("option", { value: id }, `AMR ${id}`));
      if (prevAmr && knownAmrIds.includes(Number(prevAmr))) amrSelect.value = prevAmr;
      else if (knownAmrIds.length) selectedAmrId = knownAmrIds[0];
    } catch (e) { toast("AMR 목록: " + errMsg(e), "error"); }

    try {
      zones = await api.listZones();
      const prevZone = zoneSelect.value;
      clear(zoneSelect);
      for (const z of zones) zoneSelect.appendChild(el("option", { value: z.zone_no }, `${z.zone_no} · ${z.label} (${z.type}) — (${z.x.toFixed(1)}, ${z.y.toFixed(1)})`));
      if (prevZone) zoneSelect.value = prevZone;
    } catch (e) { toast("Zone 목록: " + errMsg(e), "error"); }

    try {
      scenarios = await api.listScenarios();
      const prevScenario = scenarioSelect.value;
      clear(scenarioSelect);
      for (const s of scenarios) scenarioSelect.appendChild(el("option", { value: s.scenario_id }, `${s.scenario_id} · ${s.name}`));
      if (prevScenario) scenarioSelect.value = prevScenario;
    } catch (e) { toast("Scenario 목록: " + errMsg(e), "error"); }
  }

  renderControlCard();
  renderRunForm();

  async function refresh(force = false) {
    try {
      const [amrList, activeRuns, events] = await Promise.all([
        api.listAmrs().catch(() => []),
        api.listActiveRuns().catch(() => []),
        api.events().catch(() => []),
      ]);
      const amr = amrList.find((a) => a.amr_id === selectedAmrId);
      renderRmsCard(amr);
      renderActiveRuns(activeRuns);
      renderEvents(events);
    } catch (e) {
      toast(errMsg(e), "error");
    }

    try {
      const [sys, statusResp] = await Promise.all([
        api.ammrSystem(selectedAmrId).catch(() => null),
        api.ammrRawAmr(selectedAmrId).catch(() => null),
      ]);
      renderAmmrCard(sys, statusResp ? statusResp.amr : null);
    } catch (e) {
      // AMMR 미접속은 흔한 상태라 토스트로 시끄럽게 하지 않는다
    }

    if (force) await refreshDropdowns();
  }

  refreshDropdowns().then(() => refresh(true));

  return { refresh };
}
