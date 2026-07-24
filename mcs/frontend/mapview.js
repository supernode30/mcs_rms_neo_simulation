import * as THREE from "three";
import { OrbitControls } from "./vendor/three/examples/jsm/controls/OrbitControls.js";
import { api } from "./api.js";
import { buildRobotModel } from "./robotModel.js";
import { el, clear, toast, errMsg } from "./ui-utils.js";

const ZONE_COLOR = 0x2f6b66;
const ZONE_COLOR_HL = 0x9c7530;
const NAV_NAME = { 0: "NONE", 1: "WAIT", 2: "MOVING", 3: "PAUSED", 4: "DONE", 5: "FAILED", 6: "TERM" };

// ROS 월드 좌표(x, y[, z높이]) -> three.js 씬 좌표. 지면 텍스처 배치와 반드시 같은
// 규칙을 써야 정렬이 맞는다 (worldToScene 하나만 바꾸면 전체가 같이 바뀜).
function worldToScene(wx, wy, h = 0) {
  return new THREE.Vector3(wx, h, -wy);
}

function makeLabelSprite(text, color) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const fontSize = 24;
  ctx.font = `bold ${fontSize}px sans-serif`;
  const w = Math.ceil(ctx.measureText(text).width) + 20;
  const h = fontSize + 14;
  canvas.width = w;
  canvas.height = h;
  ctx.font = `bold ${fontSize}px sans-serif`;
  ctx.fillStyle = "rgba(255,255,255,0.88)";
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = color;
  ctx.textBaseline = "middle";
  ctx.fillText(text, 10, h / 2);
  const texture = new THREE.CanvasTexture(canvas);
  texture.minFilter = THREE.LinearFilter;
  const material = new THREE.SpriteMaterial({ map: texture, depthTest: false, transparent: true });
  const sprite = new THREE.Sprite(material);
  const scale = 0.0038;
  sprite.scale.set(w * scale, h * scale, 1);
  return sprite;
}

function makeZoneMarker(zone, isHighlight) {
  const group = new THREE.Group();
  const pole = new THREE.Mesh(
    new THREE.CylinderGeometry(0.012, 0.012, 0.34, 8),
    new THREE.MeshStandardMaterial({ color: isHighlight ? ZONE_COLOR_HL : ZONE_COLOR, roughness: 0.5 }),
  );
  pole.position.y = 0.17;
  group.add(pole);

  const flag = new THREE.Mesh(
    new THREE.ConeGeometry(0.06, 0.12, 4),
    new THREE.MeshStandardMaterial({ color: isHighlight ? ZONE_COLOR_HL : ZONE_COLOR, roughness: 0.4 }),
  );
  flag.position.y = 0.4;
  group.add(flag);

  const label = makeLabelSprite(`${zone.zone_no}·${zone.label}`, isHighlight ? "#9C7530" : "#0F6E56");
  label.position.y = 0.58;
  group.add(label);

  const p = worldToScene(zone.x, zone.y);
  group.position.set(p.x, 0, p.z);
  return group;
}

export function mountMap(root) {
  clear(root);

  let meta = null;
  let zones = [];
  let selectedAmrId = 1;
  let highlightZoneNo = null;

  root.appendChild(el("div", { class: "view-header" }, [
    el("h2", {}, "지도"),
    el("p", { class: "muted" }, "map.yaml/map.pgm 를 바닥 텍스처로 깔고, 그 위에 등록된 Zone과 선택한 AMR의 실측 위치(/amcl_pose)를 3D 로봇 모델로 표시합니다. 드래그로 회전, 휠로 확대/축소합니다."),
  ]));

  const topBar = el("div", { class: "row gap wrap" });
  const amrSelect = el("select", { id: "map-amr-select" });
  topBar.appendChild(el("label", { class: "field-label" }, "AMR"));
  topBar.appendChild(amrSelect);
  topBar.appendChild(el("button", { class: "btn ghost", onclick: () => resetCamera() }, "화면 초기화"));
  root.appendChild(topBar);
  amrSelect.addEventListener("change", () => { selectedAmrId = Number(amrSelect.value); });

  const layout = el("div", { class: "map-layout" });
  root.appendChild(layout);

  const sceneCard = el("div", { class: "card map-scene-card" });
  const sceneContainer = el("div", { class: "map3d-container" });
  sceneCard.appendChild(sceneContainer);
  const tooltip = el("div", { class: "robot-tooltip hidden" });
  sceneCard.appendChild(tooltip);
  sceneCard.appendChild(el("p", { class: "muted small", style: "margin:8px 0 0" },
    "회색=미탐색 · 흰색=빈 공간 · 검정=장애물. 로봇 위에 마우스를 올리면 상세 정보가 표시됩니다. 로봇 모델은 실제 CAD가 아니라 형태만 근사했고, 헤딩(방향)만 실측값을 반영합니다."));
  layout.appendChild(sceneCard);

  const listCard = el("div", { class: "card map-list-card" });
  listCard.appendChild(el("h3", {}, "등록된 Zone"));
  const zoneTable = el("table", { class: "data-table" });
  listCard.appendChild(zoneTable);
  layout.appendChild(listCard);

  // ---- three.js 씬 구성 ---------------------------------------------------
  const width = 720, height = 560;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xdfe4e0);

  const camera = new THREE.PerspectiveCamera(48, width / height, 0.05, 200);
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(width, height);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  sceneContainer.appendChild(renderer.domElement);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.maxPolarAngle = Math.PI * 0.49; // 바닥 아래로 못 내려가게
  controls.minDistance = 0.35; // 너무 가까이 가서 바닥을 뚫고 들어가지 못하게
  controls.maxDistance = 30;   // 맵 로딩 전 기본 상한 (로딩 후 맵 크기에 맞춰 재조정)

  scene.add(new THREE.AmbientLight(0xffffff, 0.85));
  const dirLight = new THREE.DirectionalLight(0xffffff, 0.75);
  dirLight.position.set(4, 6, 3);
  scene.add(dirLight);

  const zoneGroup = new THREE.Group();
  scene.add(zoneGroup);

  const robotYaw = new THREE.Group();
  const robotModel = buildRobotModel();
  robotYaw.add(robotModel);
  robotYaw.visible = false; // 첫 pose 받기 전까지 숨김
  scene.add(robotYaw);

  let mapPlane = null;
  let defaultCamPos = new THREE.Vector3(4, 5, 5);
  let defaultTarget = new THREE.Vector3(0, 0, 0);

  // ---- 로봇 호버 툴팁 -------------------------------------------------------
  const raycaster = new THREE.Raycaster();
  const mouseNDC = new THREE.Vector2();
  let hovering = false;
  let lastTelemetry = null; // {id, speed, x, y, moving, statusName}

  function updateTooltipContent() {
    if (!lastTelemetry) return;
    const t = lastTelemetry;
    tooltip.innerHTML = "";
    tooltip.appendChild(el("div", { class: "tt-id" }, `Robot #${t.id}`));
    tooltip.appendChild(el("div", { class: "tt-row" }, [
      el("span", { class: "tt-label" }, "속도"), el("span", { class: "tt-speed" }, `${t.speed.toFixed(2)} m/s`),
    ]));
    tooltip.appendChild(el("div", { class: "tt-row" }, [
      el("span", { class: "tt-label" }, "좌표"), el("span", { class: "tt-coord" }, `(${t.x.toFixed(2)}, ${t.y.toFixed(2)})`),
    ]));
    tooltip.appendChild(el("div", { class: "tt-row" }, [
      el("span", { class: "tt-label" }, "상태"),
      el("span", { class: `tt-status ${t.moving ? "moving" : "idle"}` }, t.statusName),
    ]));
  }

  function positionTooltip() {
    if (!hovering || !lastTelemetry) { tooltip.classList.add("hidden"); return; }
    const p = worldToScene(lastTelemetry.x, lastTelemetry.y, 0.78);
    const proj = p.clone().project(camera);
    const rect = renderer.domElement.getBoundingClientRect();
    const sceneRect = sceneCard.getBoundingClientRect();
    const sx = (proj.x * 0.5 + 0.5) * rect.width + (rect.left - sceneRect.left);
    const sy = (-proj.y * 0.5 + 0.5) * rect.height + (rect.top - sceneRect.top);
    tooltip.style.left = `${sx}px`;
    tooltip.style.top = `${sy}px`;
    tooltip.classList.remove("hidden");
  }

  sceneContainer.addEventListener("mousemove", (e) => {
    const rect = renderer.domElement.getBoundingClientRect();
    mouseNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    mouseNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(mouseNDC, camera);
    const hits = robotYaw.visible ? raycaster.intersectObject(robotYaw, true) : [];
    hovering = hits.length > 0;
    updateTooltipContent();
    positionTooltip();
  });
  sceneContainer.addEventListener("mouseleave", () => {
    hovering = false;
    tooltip.classList.add("hidden");
  });

  function resetCamera() {
    camera.position.copy(defaultCamPos);
    controls.target.copy(defaultTarget);
    controls.update();
  }

  function animateCameraTo(targetPos, camOffset, durationMs = 550) {
    const startCam = camera.position.clone();
    const startTarget = controls.target.clone();
    const endTarget = targetPos.clone();
    const endCam = targetPos.clone().add(camOffset);
    const t0 = performance.now();
    function step(now) {
      const t = Math.min(1, (now - t0) / durationMs);
      const ease = 1 - Math.pow(1 - t, 3);
      camera.position.lerpVectors(startCam, endCam, ease);
      controls.target.lerpVectors(startTarget, endTarget, ease);
      controls.update();
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  function focusZone(zoneNo) {
    highlightZoneNo = zoneNo;
    renderZoneMarkers();
    const z = zones.find((zz) => zz.zone_no === zoneNo);
    if (z) {
      const p = worldToScene(z.x, z.y, 0.2);
      animateCameraTo(p, new THREE.Vector3(2.0, 2.2, 2.0));
    }
  }

  function renderZoneMarkers() {
    clear3D(zoneGroup);
    for (const z of zones) zoneGroup.add(makeZoneMarker(z, z.zone_no === highlightZoneNo));
  }
  function clear3D(group) {
    while (group.children.length) {
      const c = group.children.pop();
      c.traverse((o) => { if (o.material) { o.material.dispose?.(); } if (o.geometry) o.geometry.dispose?.(); });
    }
  }

  function loadMapPlane() {
    fetch("./map/map_meta.json").then((r) => r.json()).then((m) => {
      meta = m;
      const widthWorld = meta.width * meta.resolution;
      const heightWorld = meta.height * meta.resolution;
      const centerX = meta.origin[0] + widthWorld / 2;
      const centerY = meta.origin[1] + heightWorld / 2;

      new THREE.TextureLoader().load(`./map/${meta.image}`, (tex) => {
        tex.magFilter = THREE.NearestFilter;
        tex.colorSpace = THREE.SRGBColorSpace;
        const geo = new THREE.PlaneGeometry(widthWorld, heightWorld);
        const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.9 });
        mapPlane = new THREE.Mesh(geo, mat);
        mapPlane.rotation.x = -Math.PI / 2;
        const c = worldToScene(centerX, centerY);
        mapPlane.position.set(c.x, 0, c.z);
        scene.add(mapPlane);

        const maxDim = Math.max(widthWorld, heightWorld);
        controls.maxDistance = maxDim * 2.5;
        defaultCamPos = new THREE.Vector3(c.x + maxDim * 0.55, maxDim * 0.85, c.z + maxDim * 0.65);
        defaultTarget = new THREE.Vector3(c.x, 0, c.z);
        resetCamera();
      });
    }).catch((e) => toast("맵 메타데이터 로드 실패: " + errMsg(e), "error"));
  }

  function renderZoneTable() {
    clear(zoneTable);
    zoneTable.appendChild(el("tr", {}, [
      el("th", {}, "ID"), el("th", {}, "Name"), el("th", {}, "Type"),
      el("th", {}, "X"), el("th", {}, "Y"), el("th", {}, "Heading"), el("th", {}, ""),
    ]));
    for (const z of zones) {
      zoneTable.appendChild(el("tr", {}, [
        el("td", {}, String(z.zone_no)),
        el("td", {}, z.label),
        el("td", {}, z.type),
        el("td", { class: "mono" }, z.x.toFixed(2)),
        el("td", { class: "mono" }, z.y.toFixed(2)),
        el("td", { class: "mono" }, z.heading.toFixed(2)),
        el("td", {}, el("button", { class: "btn small", onclick: () => focusZone(z.zone_no) }, "보기")),
      ]));
    }
  }

  async function refreshZonesAndAmrs() {
    try {
      zones = await api.listZones();
      renderZoneMarkers();
      renderZoneTable();
    } catch (e) { toast("Zone 목록: " + errMsg(e), "error"); }

    try {
      const amrs = await api.listAmrs();
      const ids = amrs.map((a) => a.amr_id);
      const prev = amrSelect.value;
      clear(amrSelect);
      for (const id of ids) amrSelect.appendChild(el("option", { value: id }, `AMR ${id}`));
      if (prev && ids.includes(Number(prev))) amrSelect.value = prev;
    } catch (e) { /* 조용히 무시 */ }
  }

  async function refresh() {
    try {
      const nav = await api.ammrNavigation(selectedAmrId);
      const p = worldToScene(nav.pose.x, nav.pose.y, 0);
      robotYaw.position.copy(p);
      // heading(θ, ROS) -> three.js Y축 회전. 모델의 "정면"(스크린 쪽)은 로컬 +Z.
      robotYaw.rotation.y = nav.pose.theta + Math.PI / 2;
      robotYaw.visible = true;

      const moving = nav.status_code === 2;
      robotModel.userData.screenMat.emissiveIntensity = moving ? 0.9 : 0.35;
      robotModel.userData.screenMat.emissive.set(moving ? 0xe8a93c : 0x1f6fa8);

      let speed = 0;
      try {
        const status = await api.ammrStatus(selectedAmrId);
        speed = Math.abs(status.linear_velocity);
      } catch (e) { /* 속도 조회 실패는 툴팁에 0으로만 표시, 로봇 표시 자체는 계속 */ }

      lastTelemetry = {
        id: selectedAmrId, speed, x: nav.pose.x, y: nav.pose.y,
        moving, statusName: NAV_NAME[nav.status_code] || String(nav.status_code),
      };
      updateTooltipContent();
      positionTooltip();
    } catch (e) {
      robotYaw.visible = false; // AMMR 미접속이면 로봇만 숨김 (흔한 상태라 토스트 없음)
      lastTelemetry = null;
      tooltip.classList.add("hidden");
    }
  }

  function animate() {
    if (disposed) return;
    requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene, camera);
    if (hovering) positionTooltip();
  }
  let disposed = false;
  animate();

  function resize() {
    const w = sceneContainer.clientWidth || width;
    camera.aspect = w / height;
    camera.updateProjectionMatrix();
    renderer.setSize(w, height);
  }
  window.addEventListener("resize", resize);
  setTimeout(resize, 0);

  resetCamera();
  loadMapPlane();
  refreshZonesAndAmrs().then(() => refresh());

  return {
    refresh: async () => { await refresh(); },
    unmount: () => {
      disposed = true;
      window.removeEventListener("resize", resize);
      renderer.dispose();
    },
  };
}
