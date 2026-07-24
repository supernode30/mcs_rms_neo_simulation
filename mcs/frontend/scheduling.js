import { api } from "./api.js";
import { el, clear, toast, errMsg, RUN_STATE_NAMES, RUN_STATE_KIND } from "./ui-utils.js";

export function mountScheduling(root) {
  clear(root);
  root.appendChild(el("div", { class: "view-header" }, [
    el("h2", {}, "작업 스케줄링"),
    el("p", { class: "muted" }, "Action → Unit → Scenario 3계층 카탈로그를 등록/조회/삭제합니다. 일반 운영에서는 편집할 필요 없이 등록된 scenario_id 로 run 만 하면 됩니다."),
  ]));

  const actionsSection = buildActionsSection();
  const unitsSection = buildUnitsSection();
  const scenariosSection = buildScenariosSection();
  const zonesSection = buildZonesSection();
  const policySection = buildPolicySection();
  const historySection = buildHistorySection();

  root.appendChild(actionsSection.node);
  root.appendChild(unitsSection.node);
  root.appendChild(scenariosSection.node);
  root.appendChild(zonesSection.node);
  root.appendChild(policySection.node);
  root.appendChild(historySection.node);

  let actionsCache = [];
  let unitsCache = [];

  async function refreshAll() {
    try {
      actionsCache = await api.listActions();
      actionsSection.render(actionsCache);
    } catch (e) { toast(errMsg(e), "error"); }
    try {
      unitsCache = await api.listUnits();
      unitsSection.render(unitsCache, actionsCache);
    } catch (e) { toast(errMsg(e), "error"); }
    try {
      const scenarios = await api.listScenarios();
      scenariosSection.render(scenarios, unitsCache);
    } catch (e) { toast(errMsg(e), "error"); }
    try {
      const zones = await api.listZones();
      zonesSection.render(zones);
    } catch (e) { toast(errMsg(e), "error"); }
    try {
      const policy = await api.getChargePolicy();
      const runConfig = await api.getRunConfig();
      policySection.render(policy, runConfig);
    } catch (e) { toast(errMsg(e), "error"); }
    try {
      const history = await api.runHistory();
      historySection.render(history);
    } catch (e) { toast(errMsg(e), "error"); }
  }

  refreshAll();
  return { refresh: refreshAll };

  // =======================================================================
  function buildActionsSection() {
    const node = el("section", { class: "card" });
    node.appendChild(el("h3", {}, "1. Action"));
    const nameInput = el("input", { type: "text", placeholder: "name (예: gripper_close)" });
    const descInput = el("input", { type: "text", placeholder: "description" });
    const ctrlInput = el("input", { type: "number", placeholder: "ctrl_value" });
    let editingId = null;
    const submitBtn = el("button", { class: "btn primary" }, "등록");
    const cancelBtn = el("button", { class: "btn ghost hidden" }, "취소");

    const form = el("div", { class: "row gap wrap" }, [nameInput, descInput, ctrlInput, submitBtn, cancelBtn]);
    node.appendChild(form);
    const table = el("table", { class: "data-table" });
    node.appendChild(table);

    function resetForm() {
      editingId = null;
      nameInput.value = ""; descInput.value = ""; ctrlInput.value = "";
      submitBtn.textContent = "등록";
      cancelBtn.classList.add("hidden");
    }
    cancelBtn.addEventListener("click", resetForm);

    submitBtn.addEventListener("click", async () => {
      const body = {
        name: nameInput.value.trim(),
        description: descInput.value.trim() || undefined,
        ctrl_value: ctrlInput.value === "" ? undefined : Number(ctrlInput.value),
      };
      if (!body.name) return toast("name 은 필수입니다", "error");
      try {
        if (editingId) { await api.updateAction(editingId, body); toast("Action 수정됨", "ok"); }
        else { await api.createAction(body); toast("Action 등록됨", "ok"); }
        resetForm();
        refreshAll();
      } catch (e) { toast(errMsg(e), "error"); }
    });

    function render(actions) {
      clear(table);
      table.appendChild(el("tr", {}, [
        el("th", {}, "id"), el("th", {}, "name"), el("th", {}, "description"), el("th", {}, "ctrl_value"), el("th", {}, ""),
      ]));
      for (const a of actions) {
        table.appendChild(el("tr", {}, [
          el("td", {}, String(a.action_id)),
          el("td", {}, a.name),
          el("td", {}, a.description || "—"),
          el("td", {}, String(a.ctrl_value ?? "—")),
          el("td", { class: "row gap" }, [
            el("button", { class: "btn small", onclick: () => {
              editingId = a.action_id;
              nameInput.value = a.name; descInput.value = a.description || ""; ctrlInput.value = a.ctrl_value ?? "";
              submitBtn.textContent = "수정 저장"; cancelBtn.classList.remove("hidden");
            } }, "수정"),
            el("button", { class: "btn small danger", onclick: async () => {
              try { await api.deleteAction(a.action_id); toast("Action 삭제됨", "ok"); refreshAll(); }
              catch (e) { toast(errMsg(e), "error"); }
            } }, "삭제"),
          ]),
        ]));
      }
    }
    return { node, render };
  }

  // =======================================================================
  function buildUnitsSection() {
    const node = el("section", { class: "card" });
    node.appendChild(el("h3", {}, "2. Unit"));
    const nameInput = el("input", { type: "text", placeholder: "name (예: pickup_A)" });
    const zoneInput = el("input", { type: "number", placeholder: "move_zone" });
    const descInput = el("input", { type: "text", placeholder: "description" });
    const actionsBox = el("div", { class: "checkbox-row" });
    let editingId = null;
    const submitBtn = el("button", { class: "btn primary" }, "등록");
    const cancelBtn = el("button", { class: "btn ghost hidden" }, "취소");

    node.appendChild(el("div", { class: "row gap wrap" }, [nameInput, zoneInput, descInput]));
    node.appendChild(el("div", {}, [el("label", { class: "field-label" }, "포함 Action"), actionsBox]));
    node.appendChild(el("div", { class: "row gap" }, [submitBtn, cancelBtn]));
    const table = el("table", { class: "data-table" });
    node.appendChild(table);

    function resetForm() {
      editingId = null;
      nameInput.value = ""; zoneInput.value = ""; descInput.value = "";
      actionsBox.querySelectorAll("input[type=checkbox]").forEach((c) => (c.checked = false));
      submitBtn.textContent = "등록"; cancelBtn.classList.add("hidden");
    }
    cancelBtn.addEventListener("click", resetForm);

    submitBtn.addEventListener("click", async () => {
      const selectedActions = [...actionsBox.querySelectorAll("input[type=checkbox]:checked")].map((c) => Number(c.value));
      const body = {
        name: nameInput.value.trim(),
        move_zone: zoneInput.value === "" ? undefined : Number(zoneInput.value),
        description: descInput.value.trim() || undefined,
        actions: selectedActions.length ? selectedActions : undefined,
      };
      if (!body.name) return toast("name 은 필수입니다", "error");
      try {
        if (editingId) { await api.updateUnit(editingId, body); toast("Unit 수정됨", "ok"); }
        else { await api.createUnit(body); toast("Unit 등록됨", "ok"); }
        resetForm();
        refreshAll();
      } catch (e) { toast(errMsg(e), "error"); }
    });

    function render(units, actions) {
      const checkedActionIds = new Set(
        [...actionsBox.querySelectorAll("input[type=checkbox]:checked")].map((c) => c.value)
      );
      clear(actionsBox);
      for (const a of actions) {
        const cb = el("input", { type: "checkbox", value: a.action_id, id: `u-act-${a.action_id}` });
        if (checkedActionIds.has(String(a.action_id))) cb.checked = true;
        actionsBox.appendChild(el("label", { class: "checkbox-label" }, [cb, ` ${a.name} (#${a.action_id})`]));
      }

      clear(table);
      table.appendChild(el("tr", {}, [
        el("th", {}, "id"), el("th", {}, "name"), el("th", {}, "move_zone"), el("th", {}, "actions"), el("th", {}, ""),
      ]));
      for (const u of units) {
        const actionNames = (u.actions || []).map((x) => (typeof x === "object" ? x.name : x)).join(", ");
        table.appendChild(el("tr", {}, [
          el("td", {}, String(u.unit_id)),
          el("td", {}, u.name),
          el("td", {}, String(u.move_zone ?? "—")),
          el("td", {}, actionNames || "—"),
          el("td", { class: "row gap" }, [
            el("button", { class: "btn small", onclick: () => {
              editingId = u.unit_id;
              nameInput.value = u.name; zoneInput.value = u.move_zone ?? ""; descInput.value = u.description || "";
              const ids = new Set((u.actions || []).map((x) => (typeof x === "object" ? x.action_id : x)));
              actionsBox.querySelectorAll("input[type=checkbox]").forEach((c) => (c.checked = ids.has(Number(c.value))));
              submitBtn.textContent = "수정 저장"; cancelBtn.classList.remove("hidden");
            } }, "수정"),
            el("button", { class: "btn small danger", onclick: async () => {
              try { await api.deleteUnit(u.unit_id); toast("Unit 삭제됨", "ok"); refreshAll(); }
              catch (e) { toast(errMsg(e), "error"); }
            } }, "삭제"),
          ]),
        ]));
      }
    }
    return { node, render };
  }

  // =======================================================================
  function buildScenariosSection() {
    const node = el("section", { class: "card" });
    node.appendChild(el("h3", {}, "3. Scenario"));
    const nameInput = el("input", { type: "text", placeholder: "name (예: pickup_and_dropoff)" });
    const descInput = el("input", { type: "text", placeholder: "description" });
    const unitsBox = el("div", { class: "checkbox-row" });
    let editingId = null;
    const submitBtn = el("button", { class: "btn primary" }, "등록");
    const cancelBtn = el("button", { class: "btn ghost hidden" }, "취소");

    node.appendChild(el("div", { class: "row gap wrap" }, [nameInput, descInput]));
    node.appendChild(el("div", {}, [el("label", { class: "field-label" }, "포함 Unit (순서대로 실행됨)"), unitsBox]));
    node.appendChild(el("div", { class: "row gap" }, [submitBtn, cancelBtn]));
    const table = el("table", { class: "data-table" });
    node.appendChild(table);

    function resetForm() {
      editingId = null;
      nameInput.value = ""; descInput.value = "";
      unitsBox.querySelectorAll("input[type=checkbox]").forEach((c) => (c.checked = false));
      submitBtn.textContent = "등록"; cancelBtn.classList.add("hidden");
    }
    cancelBtn.addEventListener("click", resetForm);

    submitBtn.addEventListener("click", async () => {
      const selectedUnits = [...unitsBox.querySelectorAll("input[type=checkbox]:checked")].map((c) => Number(c.value));
      const body = {
        name: nameInput.value.trim(),
        description: descInput.value.trim() || undefined,
        units: selectedUnits.length ? selectedUnits : undefined,
      };
      if (!body.name) return toast("name 은 필수입니다", "error");
      try {
        if (editingId) { await api.updateScenario(editingId, body); toast("Scenario 수정됨", "ok"); }
        else { await api.createScenario(body); toast("Scenario 등록됨", "ok"); }
        resetForm();
        refreshAll();
      } catch (e) { toast(errMsg(e), "error"); }
    });

    function render(scenarios, units) {
      const checkedUnitIds = new Set(
        [...unitsBox.querySelectorAll("input[type=checkbox]:checked")].map((c) => c.value)
      );
      clear(unitsBox);
      for (const u of units) {
        const cb = el("input", { type: "checkbox", value: u.unit_id, id: `s-unit-${u.unit_id}` });
        if (checkedUnitIds.has(String(u.unit_id))) cb.checked = true;
        unitsBox.appendChild(el("label", { class: "checkbox-label" }, [cb, ` ${u.name} (#${u.unit_id})`]));
      }

      clear(table);
      table.appendChild(el("tr", {}, [
        el("th", {}, "id"), el("th", {}, "name"), el("th", {}, "units"), el("th", {}, ""),
      ]));
      for (const s of scenarios) {
        const unitNames = (s.units || []).map((x) => (typeof x === "object" ? x.name : x)).join(" → ");
        table.appendChild(el("tr", {}, [
          el("td", {}, String(s.scenario_id)),
          el("td", {}, s.name),
          el("td", {}, unitNames || "—"),
          el("td", { class: "row gap" }, [
            el("button", { class: "btn small", onclick: () => {
              editingId = s.scenario_id;
              nameInput.value = s.name; descInput.value = s.description || "";
              const ids = new Set((s.units || []).map((x) => (typeof x === "object" ? x.unit_id : x)));
              unitsBox.querySelectorAll("input[type=checkbox]").forEach((c) => (c.checked = ids.has(Number(c.value))));
              submitBtn.textContent = "수정 저장"; cancelBtn.classList.remove("hidden");
            } }, "수정"),
            el("button", { class: "btn small danger", onclick: async () => {
              try { await api.deleteScenario(s.scenario_id); toast("Scenario 삭제됨", "ok"); refreshAll(); }
              catch (e) { toast(errMsg(e), "error"); }
            } }, "삭제"),
          ]),
        ]));
      }
    }
    return { node, render };
  }

  // =======================================================================
  function buildZonesSection() {
    const node = el("section", { class: "card" });
    node.appendChild(el("h3", {}, "Zone (참고용, 생성/삭제 없음 — type/label 만 수정 가능)"));
    node.appendChild(el("p", { class: "muted small", style: "margin:-4px 0 8px" },
      "좌표를 지도 위에서 보려면 상단 \"지도\" 탭을 사용하세요."));
    const table = el("table", { class: "data-table" });
    node.appendChild(table);

    function render(zones) {
      clear(table);
      table.appendChild(el("tr", {}, [
        el("th", {}, "zone_no"), el("th", {}, "type"), el("th", {}, "label"),
        el("th", {}, "x"), el("th", {}, "y"), el("th", {}, "heading"), el("th", {}, ""),
      ]));
      for (const z of zones) {
        const typeInput = el("input", { type: "text", value: z.type, class: "compact" });
        const labelInput = el("input", { type: "text", value: z.label, class: "compact" });
        table.appendChild(el("tr", {}, [
          el("td", {}, String(z.zone_no)),
          el("td", {}, typeInput),
          el("td", {}, labelInput),
          el("td", { class: "mono" }, z.x.toFixed(2)),
          el("td", { class: "mono" }, z.y.toFixed(2)),
          el("td", { class: "mono" }, z.heading.toFixed(2)),
          el("td", {}, el("button", { class: "btn small", onclick: async () => {
            try {
              await api.setZone(z.zone_no, { type: typeInput.value, label: labelInput.value });
              toast(`Zone ${z.zone_no} 수정됨`, "ok");
            } catch (e) { toast(errMsg(e), "error"); }
          } }, "저장")),
        ]));
      }
    }
    return { node, render };
  }

  // =======================================================================
  function buildPolicySection() {
    const node = el("section", { class: "card" });
    node.appendChild(el("h3", {}, "정책 설정 (배터리 / 실행 타임아웃)"));
    const box = el("div", { class: "grid-2" });
    node.appendChild(box);

    function render(policy, runConfig) {
      clear(box);
      const chargeFields = {
        low_battery_threshold: policy.low_battery_threshold,
        full_charge_threshold: policy.full_charge_threshold,
        critical_threshold: policy.critical_threshold,
        charge_timeout: policy.charge_timeout,
      };
      const inputs = {};
      const chargeBox = el("div", { class: "stack" }, [el("h4", {}, "배터리 자동충전 정책")]);
      for (const [k, v] of Object.entries(chargeFields)) {
        const input = el("input", { type: "number", value: v });
        inputs[k] = input;
        chargeBox.appendChild(el("label", { class: "field-label" }, k));
        chargeBox.appendChild(input);
      }
      const autoResume = el("input", { type: "checkbox" });
      autoResume.checked = !!policy.auto_resume;
      chargeBox.appendChild(el("label", { class: "checkbox-label" }, [autoResume, " auto_resume"]));
      chargeBox.appendChild(el("button", { class: "btn primary", onclick: async () => {
        try {
          await api.setChargePolicy({
            low_battery_threshold: Number(inputs.low_battery_threshold.value),
            full_charge_threshold: Number(inputs.full_charge_threshold.value),
            critical_threshold: Number(inputs.critical_threshold.value),
            charge_timeout: Number(inputs.charge_timeout.value),
            auto_resume: autoResume.checked,
          });
          toast("배터리 정책 저장됨", "ok");
        } catch (e) { toast(errMsg(e), "error"); }
      } }, "저장"));

      const rcFields = { ...runConfig };
      const rcInputs = {};
      const rcBox = el("div", { class: "stack" }, [el("h4", {}, "실행 재시도 / 타임아웃")]);
      for (const [k, v] of Object.entries(rcFields)) {
        const input = el("input", { type: "number", step: "any", value: v });
        rcInputs[k] = input;
        rcBox.appendChild(el("label", { class: "field-label" }, k));
        rcBox.appendChild(input);
      }
      rcBox.appendChild(el("button", { class: "btn primary", onclick: async () => {
        try {
          const body = {};
          for (const k of Object.keys(rcInputs)) body[k] = Number(rcInputs[k].value);
          await api.setRunConfig(body);
          toast("실행 설정 저장됨", "ok");
        } catch (e) { toast(errMsg(e), "error"); }
      } }, "저장"));

      box.appendChild(chargeBox);
      box.appendChild(rcBox);
    }
    return { node, render };
  }

  // =======================================================================
  function buildHistorySection() {
    const node = el("section", { class: "card" });
    node.appendChild(el("h3", {}, "Run 누적 이력"));
    const table = el("table", { class: "data-table" });
    node.appendChild(table);

    function render(history) {
      clear(table);
      table.appendChild(el("tr", {}, [
        el("th", {}, "run_id"), el("th", {}, "amr_id"), el("th", {}, "scenario_id"), el("th", {}, "state"), el("th", {}, "fail_code"),
      ]));
      const rows = [...history].reverse().slice(0, 50);
      for (const r of rows) {
        table.appendChild(el("tr", {}, [
          el("td", {}, String(r.run_id)),
          el("td", {}, String(r.amr_id ?? "—")),
          el("td", {}, String(r.scenario_id ?? "—")),
          el("td", {}, [el("span", { class: `badge badge-${RUN_STATE_KIND[r.state] || "muted"}` }, RUN_STATE_NAMES[r.state] || r.state || "—")]),
          el("td", {}, r.fail_code || "—"),
        ]));
      }
    }
    return { node, render };
  }
}
