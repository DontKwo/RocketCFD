import * as THREE from "./vendor/three.module.min.js";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { isStaticDeployment, handleOfflineGet, handleOfflinePost } from "./offline_engine.js";

const state = {
  images: {},
  mesh3d: null,
  activeTab: "viewport3d",
  theme: "dark",
  resultsCsv: "",
  comparisonRows: [],
  resultsSynthetic: false,
  autoExportDragCurve: false,
  lastCondition: null,
  currentJobId: null,
  pollTimer: null,
  geometrySource: "parametric",
  extraGeom: {},
  viewer: {
    renderer: null,
    scene: null,
    camera: null,
    controls: null,
    meshObj: null,
    wireObj: null,
    resizeBound: false
  }
};

let pendingCount = 0;

function setPending(delta) {
  pendingCount = Math.max(0, pendingCount + delta);
  const isLoading = pendingCount > 0;
  document.body.dataset.pending = isLoading ? "true" : "false";
}

function pulseConfirm(elementId) {
  const el = document.getElementById(elementId) || document.querySelector('[data-testid="' + elementId + '"]');
  if (!el) return;
  el.classList.remove("ui-pulse-confirm");
  void el.offsetWidth;
  el.classList.add("ui-pulse-confirm");
}

function morphThemeControl(theme) {
  const toggle = document.querySelector('[data-testid="header.theme_toggle"]');
  if (!toggle) return;
  toggle.classList.add("ui-icon-morph");
  toggle.classList.add("is-morphing");
  toggle.textContent = theme === "light" ? "Dark Theme" : "Light Theme";
  toggle.setAttribute("aria-pressed", String(theme === "light"));
  setTimeout(function () {
    toggle.classList.remove("is-morphing");
  }, 90);
}

function applyTheme(theme) {
  const root = document.documentElement;
  if (theme === "light") root.setAttribute("data-theme", "light");
  else root.removeAttribute("data-theme");
  morphThemeControl(theme);
  state.theme = theme;
}

function initialTheme() {
  const saved = window.localStorage.getItem("rocketcfd.theme");
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function themeColor(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function updateDragCurveButton() {
  const btn = document.getElementById("results.export_drag_curve_btn");
  if (!btn) return;
  const isDisabled = state.comparisonRows.length === 0 || state.resultsSynthetic === true;
  btn.disabled = isDisabled;
  btn.setAttribute("title", "Available after a real sweep or an imported case.");
}

function setSyntheticNote(isSynthetic) {
  const note = document.getElementById("results.synthetic_note");
  if (note) note.hidden = !isSynthetic;
  state.resultsSynthetic = Boolean(isSynthetic);
  updateDragCurveButton();
}

function renderSolverKpi(solverName, solverVerified) {
  const el = document.getElementById("kpi.solver");
  if (!el) return;
  el.textContent = String(solverName || "--");
  if (solverVerified === false) {
    el.appendChild(document.createTextNode(" "));
    const badge = document.createElement("span");
    badge.className = "envelope-badge is-caution";
    badge.textContent = "Experimental";
    badge.title = "The generated case for this solver has not yet completed a run in continuous integration.";
    el.appendChild(badge);
  }
}

async function withBusy(testId, busyText, action) {
  const button = document.querySelector('[data-testid="' + testId + '"]');
  if (!button) return await action();
  const label = button.textContent;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  button.textContent = busyText;
  try {
    return await action();
  } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
    button.textContent = label;
  }
}

const RUNNER_STORAGE_KEY = "rocketcfd.runner.v1";

function updateRunnerFieldVisibility() {
  const backendSel = document.getElementById("runner.backend_select");
  const mode = backendSel ? backendSel.value : "wsl";
  const wslWrap = document.getElementById("runner.wsl_distro_wrap");
  const dockerWrap = document.getElementById("runner.docker_image_wrap");
  if (wslWrap) wslWrap.hidden = mode !== "wsl";
  if (dockerWrap) dockerWrap.hidden = mode !== "docker";
}

function saveRunnerSettings() {
  try {
    const data = {
      openfoam_bashrc: (document.getElementById("runner.bashrc_input") || {}).value || "",
      wsl_distro: (document.getElementById("runner.wsl_distro_input") || {}).value || "",
      docker_image: (document.getElementById("runner.docker_image_input") || {}).value || "",
      case_root: (document.getElementById("runner.case_root_input") || {}).value || "",
      dialect: (document.getElementById("runner.dialect_select") || {}).value || "esi",
      turbulence_model: (document.getElementById("runner.turbulence_select") || {}).value || "",
      max_iterations: (document.getElementById("runner.iterations_input") || {}).value || ""
    };
    window.localStorage.setItem(RUNNER_STORAGE_KEY, JSON.stringify(data));
  } catch (err) {
    setRunnerLog(String(err));
  }
}

function restoreRunnerSettings() {
  try {
    const raw = window.localStorage.getItem(RUNNER_STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (saved && typeof saved === "object") {
      if (saved.openfoam_bashrc) document.getElementById("runner.bashrc_input").value = saved.openfoam_bashrc;
      if (saved.wsl_distro) document.getElementById("runner.wsl_distro_input").value = saved.wsl_distro;
      if (saved.docker_image) document.getElementById("runner.docker_image_input").value = saved.docker_image;
      if (saved.case_root) document.getElementById("runner.case_root_input").value = saved.case_root;
      if (saved.dialect && document.getElementById("runner.dialect_select")) document.getElementById("runner.dialect_select").value = saved.dialect;
      if (saved.turbulence_model) document.getElementById("runner.turbulence_select").value = saved.turbulence_model;
      if (saved.max_iterations) document.getElementById("runner.iterations_input").value = saved.max_iterations;
    }
  } catch (err) {
    setRunnerLog(String(err));
  }
}

function readNumInput(id) {
  const el = document.getElementById(id);
  if (!el) return "";
  const raw = String(el.value || "").trim();
  return raw === "" ? "" : Number(raw);
}

function setHtml(el, html) {
  const isTable = html.startsWith("<thead");
  const doc = new DOMParser().parseFromString(isTable ? "<table>" + html + "</table>" : html, "text/html");
  el.replaceChildren(...(isTable ? doc.querySelector("table") : doc.body).childNodes);
}

function setStatus(message) {
  const banner = document.getElementById("status.banner");
  if (banner) banner.textContent = message;
}

function setRunnerLog(text) {
  const box = document.getElementById("runner.log_box");
  if (box) box.textContent = text || "Ready.";
}

window.addEventListener("error", function (event) {
  setStatus("Unexpected interface error: " + (event.message || "Unknown failure"));
});

window.addEventListener("unhandledrejection", function (event) {
  setStatus("Request did not finish cleanly: " + (event.reason ? String(event.reason) : "Unknown error"));
});

async function apiGet(url) {
  setPending(1);
  try {
    if (isStaticDeployment()) {
      return await handleOfflineGet(url);
    }
    const resp = await fetch(url, { cache: "no-store" });
    const data = await resp.json();
    if (!resp.ok && data && data.error) throw new Error(data.error);
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    return data;
  } finally {
    setPending(-1);
  }
}

async function apiPost(url, payload) {
  setPending(1);
  try {
    if (isStaticDeployment()) {
      return await handleOfflinePost(url, payload);
    }
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });
    const data = await resp.json();
    if (!resp.ok && data && data.error) throw new Error(data.error);
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    return data;
  } finally {
    setPending(-1);
  }
}

function scalarColor(normVal) {
  const clamped = Math.max(0, Math.min(1, normVal));
  const color = new THREE.Color();
  if (clamped < 0.5) {
    color.setRGB(0.15 + clamped * 0.7, 0.45 + clamped * 0.9, 0.96 - clamped * 0.4);
  } else {
    const upper = (clamped - 0.5) * 2;
    color.setRGB(0.5 + upper * 0.48, 0.9 - upper * 0.65, 0.76 - upper * 0.68);
  }
  return color;
}

function orbitViewportByKey(key) {
  const camera = state.viewer.camera;
  const controls = state.viewer.controls;
  if (!camera || !controls) return false;
  const offset = new THREE.Vector3().subVectors(camera.position, controls.target);
  const spherical = new THREE.Spherical().setFromVector3(offset);
  const stepRad = Math.PI / 24;
  if (key === "ArrowLeft") spherical.theta -= stepRad;
  else if (key === "ArrowRight") spherical.theta += stepRad;
  else if (key === "ArrowUp") spherical.phi = Math.max(0.08, spherical.phi - stepRad);
  else if (key === "ArrowDown") spherical.phi = Math.min(Math.PI - 0.08, spherical.phi + stepRad);
  else if (key === "+" || key === "=") spherical.radius = Math.max(0.15, spherical.radius * 0.85);
  else if (key === "-" || key === "_") spherical.radius = Math.min(120.0, spherical.radius * 1.18);
  else return false;
  offset.setFromSpherical(spherical);
  camera.position.copy(controls.target).add(offset);
  camera.lookAt(controls.target);
  controls.update();
  if (state.viewer.renderer && state.viewer.scene) {
    state.viewer.renderer.render(state.viewer.scene, camera);
  }
  return true;
}

function updateViewportAriaLabel(description) {
  const host = document.getElementById("viewport3d.host");
  if (host) host.setAttribute("aria-label", description);
}

function ensureThreeViewport(host) {
  if (!host.dataset.kbdBound) {
    host.dataset.kbdBound = "1";
    host.addEventListener("keydown", function (ev) {
      if (orbitViewportByKey(ev.key)) ev.preventDefault();
    });
  }
  if (state.viewer.renderer) return true;
  const width = Math.max(host.clientWidth || 900, 320);
  const height = Math.max(host.clientHeight || 410, 260);
  try {
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    host.textContent = "";
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(themeColor("--viewport-bg"));

    const camera = new THREE.PerspectiveCamera(42, width / height, 0.01, 200);
    camera.position.set(2.4, 1.35, 1.1);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;

    const hemiLight = new THREE.HemisphereLight(0xe2e8f0, 0x1e293b, 1.15);
    scene.add(hemiLight);
    const keyLight = new THREE.DirectionalLight(0xffffff, 1.3);
    keyLight.position.set(4, 6, 5);
    scene.add(keyLight);
    const fillLight = new THREE.DirectionalLight(0x38bdf8, 0.55);
    fillLight.position.set(-4, -3, -2);
    scene.add(fillLight);

    const axes = new THREE.AxesHelper(0.45);
    axes.position.set(-0.25, -0.35, -0.35);
    scene.add(axes);

    const grid = new THREE.GridHelper(4.0, 20, 0x334155, 0x1e293b);
    grid.position.y = -0.35;
    scene.add(grid);

    state.viewer.renderer = renderer;
    state.viewer.scene = scene;
    state.viewer.camera = camera;
    state.viewer.controls = controls;

    function animate() {
      requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    }
    animate();

    if (!state.viewer.resizeBound) {
      state.viewer.resizeBound = true;
      window.addEventListener("resize", function () {
        if (!state.viewer.renderer || !host.clientWidth) return;
        const nextW = Math.max(host.clientWidth, 320);
        const nextH = Math.max(host.clientHeight, 260);
        state.viewer.camera.aspect = nextW / nextH;
        state.viewer.camera.updateProjectionMatrix();
        state.viewer.renderer.setSize(nextW, nextH);
      });
    }
    return true;
  } catch (err) {
    return false;
  }
}

function renderCanvas2DFallback(host, meshData) {
  host.textContent = "";
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(host.clientWidth || 900, 640);
  canvas.height = 410;
  host.appendChild(canvas);
  const ctx = canvas.getContext("2d");
  if (!ctx || !meshData) return;
  ctx.fillStyle = themeColor("--viewport-bg");
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const pos = meshData.positions || [];
  const idx = meshData.indices || [];
  const bounds = meshData.bounds || [0, 2, -0.2, 0.2, -0.2, 0.2];
  const spanX = Math.max(bounds[1] - bounds[0], 0.1);
  const spanZ = Math.max(bounds[5] - bounds[4], 0.1);
  const scale = Math.min((canvas.width * 0.76) / spanX, (canvas.height * 0.65) / spanZ);
  const offsetX = canvas.width * 0.12 - bounds[0] * scale;
  const offsetY = canvas.height * 0.52;

  ctx.strokeStyle = themeColor("--viewport-line");
  ctx.lineWidth = 0.7;
  ctx.beginPath();
  for (let triIdx = 0; triIdx + 2 < idx.length; triIdx += 3) {
    const a = idx[triIdx] * 3;
    const b = idx[triIdx + 1] * 3;
    const c = idx[triIdx + 2] * 3;
    const ax = offsetX + pos[a] * scale - pos[a + 1] * scale * 0.22;
    const ay = offsetY - pos[a + 2] * scale + pos[a + 1] * scale * 0.18;
    const bx = offsetX + pos[b] * scale - pos[b + 1] * scale * 0.22;
    const by = offsetY - pos[b + 2] * scale + pos[b + 1] * scale * 0.18;
    const cx = offsetX + pos[c] * scale - pos[c + 1] * scale * 0.22;
    const cy = offsetY - pos[c + 2] * scale + pos[c + 1] * scale * 0.18;
    ctx.moveTo(ax, ay);
    ctx.lineTo(bx, by);
    ctx.lineTo(cx, cy);
    ctx.lineTo(ax, ay);
  }
  ctx.stroke();
}

function resetCameraToMesh(meshData) {
  if (!meshData || !state.viewer.camera || !state.viewer.controls) return;
  const bounds = meshData.bounds || [0, 2, -0.2, 0.2, -0.2, 0.2];
  const centerX = (bounds[0] + bounds[1]) * 0.5;
  const centerY = (bounds[2] + bounds[3]) * 0.5;
  const centerZ = (bounds[4] + bounds[5]) * 0.5;
  const diag = Math.max(bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4], 0.5);
  const host = document.getElementById("viewport3d.host");
  const distFactor = host && host.clientWidth > 0 && host.clientWidth < 600 ? 1.6 : 1.0;
  state.viewer.controls.target.set(centerX, centerY, centerZ);
  state.viewer.camera.position.set(
    centerX + diag * 0.55 * distFactor,
    centerY + diag * 0.42 * distFactor,
    centerZ + diag * 0.78 * distFactor
  );
  state.viewer.camera.updateProjectionMatrix();
  state.viewer.controls.update();
}

function update3DViewport() {
  const host = document.getElementById("viewport3d.host");
  const meshData = state.mesh3d;
  if (!host || !meshData) return;

  const fallbackNote = document.getElementById("viewport.fallback_note");
  const shadingWrap = document.querySelector('label[for="viewport.mode_select"]');
  if (!ensureThreeViewport(host)) {
    if (fallbackNote) fallbackNote.hidden = false;
    if (shadingWrap) shadingWrap.hidden = true;
    renderCanvas2DFallback(host, meshData);
    return;
  }
  if (fallbackNote) fallbackNote.hidden = true;
  if (shadingWrap) shadingWrap.hidden = false;
  if (state.viewer.scene) {
    state.viewer.scene.background = new THREE.Color(themeColor("--viewport-bg"));
  }
  const rectW = Math.max(host.clientWidth || 720, 320);
  const rectH = Math.max(host.clientHeight || 465, 260);
  if (state.viewer.renderer && state.viewer.camera) {
    state.viewer.camera.aspect = rectW / rectH;
    state.viewer.camera.updateProjectionMatrix();
    state.viewer.renderer.setSize(rectW, rectH);
  }

  const scene = state.viewer.scene;
  if (state.viewer.meshObj) {
    scene.remove(state.viewer.meshObj);
    state.viewer.meshObj.geometry.dispose();
    state.viewer.meshObj.material.dispose();
  }
  if (state.viewer.wireObj) {
    scene.remove(state.viewer.wireObj);
    state.viewer.wireObj.geometry.dispose();
    state.viewer.wireObj.material.dispose();
  }

  const mode = document.getElementById("viewport.mode_select").value || "cp";
  const geometry = new THREE.BufferGeometry();
  const positions = new Float32Array(meshData.positions);
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setIndex(meshData.indices);
  geometry.computeVertexNormals();

  if (mode === "cp" || mode === "axial") {
    const rawScalars = mode === "cp" ? meshData.cpScalars : meshData.axialScalars;
    const cpRange = Array.isArray(meshData.cpRange) && meshData.cpRange.length === 2 ? meshData.cpRange : [0.0, 1.4];
    const minVal = mode === "cp" ? Number(cpRange[0]) : 0.0;
    const maxVal = mode === "cp" ? Number(cpRange[1]) : 1.0;
    const colors = new Float32Array(positions.length);
    for (let idx = 0; idx < rawScalars.length; idx++) {
      const col = scalarColor((rawScalars[idx] - minVal) / Math.max(maxVal - minVal, 1e-6));
      colors[idx * 3] = col.r;
      colors[idx * 3 + 1] = col.g;
      colors[idx * 3 + 2] = col.b;
    }
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  }

  const legendBar = document.getElementById("viewport.cp_legend");
  if (legendBar) {
    if (mode === "cp" || mode === "axial") {
      const cpRange = Array.isArray(meshData.cpRange) && meshData.cpRange.length === 2 ? meshData.cpRange : [0.0, 1.4];
      const minNum = mode === "cp" ? Number(cpRange[0]) : 0.0;
      const maxNum = mode === "cp" ? Number(cpRange[1]) : 1.0;
      const baseCpSource = meshData.cpSource || "Modified-Newtonian Preview";
      document.getElementById("viewport.cp_source").textContent = mode === "cp"
        ? (state.resultsSynthetic ? baseCpSource + " (synthetic demo)" : baseCpSource)
        : "Axial Station Normalized";
      document.getElementById("viewport.cp_min").textContent = minNum.toFixed(2);
      document.getElementById("viewport.cp_max").textContent = maxNum.toFixed(2);
      legendBar.hidden = false;
    } else {
      legendBar.hidden = true;
    }
  }

  const material = new THREE.MeshStandardMaterial({
    color: (mode === "cp" || mode === "axial") ? 0xffffff : 0x38bdf8,
    vertexColors: mode === "cp" || mode === "axial",
    roughness: 0.38,
    metalness: 0.18,
    wireframe: mode === "wireframe",
    side: THREE.DoubleSide
  });

  const mesh = new THREE.Mesh(geometry, material);
  scene.add(mesh);
  state.viewer.meshObj = mesh;

  const wireMat = new THREE.MeshBasicMaterial({
    color: 0x0f172a,
    wireframe: true,
    transparent: true,
    opacity: mode === "wireframe" ? 0.0 : 0.22
  });
  const wireMesh = new THREE.Mesh(geometry, wireMat);
  scene.add(wireMesh);
  state.viewer.wireObj = wireMesh;

  resetCameraToMesh(meshData);
  state.viewer.renderer.render(scene, state.viewer.camera);
}

function currentPayload() {
  const dialectSel = document.getElementById("runner.dialect_select");
  const payload = Object.assign({}, state.extraGeom, {
    theme: state.theme,
    geometry_source: state.geometrySource,
    nosecone_shape: document.getElementById("rocket.nosecone_shape").value,
    nosecone_length: readNumInput("rocket.nosecone_length"),
    body_length: readNumInput("rocket.body_length"),
    diameter: readNumInput("rocket.diameter"),
    fin_count: readNumInput("rocket.fin_count"),
    fin_span: readNumInput("rocket.fin_span"),
    altitude_m: readNumInput("flow.altitude_input"),
    velocity_mps: readNumInput("flow.velocity_input"),
    alpha_deg: readNumInput("flow.alpha_input"),
    mesh_preset: document.getElementById("flow.mesh_preset").value || "Medium",
    backend: document.getElementById("runner.backend_select").value || "wsl",
    dialect: (dialectSel && dialectSel.value) || "esi",
    cores: Number(document.getElementById("runner.cores_input").value || 4),
    sweep_velocities: document.getElementById("runner.sweep_velocities").value || "420",
    sweep_alphas: document.getElementById("runner.sweep_alphas").value || "2.5"
  });
  const bashrcVal = (document.getElementById("runner.bashrc_input") || {}).value || "";
  const distroVal = (document.getElementById("runner.wsl_distro_input") || {}).value || "";
  const dockerVal = (document.getElementById("runner.docker_image_input") || {}).value || "";
  const rootVal = (document.getElementById("runner.case_root_input") || {}).value || "";
  const turbSel = document.getElementById("runner.turbulence_select");
  const iterInput = document.getElementById("runner.iterations_input");
  if (bashrcVal.trim()) payload.openfoam_bashrc = bashrcVal.trim();
  if (distroVal.trim()) payload.wsl_distro = distroVal.trim();
  if (dockerVal.trim()) payload.docker_image = dockerVal.trim();
  if (rootVal.trim()) payload.case_root = rootVal.trim();
  if (turbSel && turbSel.value) payload.turbulence_model = turbSel.value;
  if (iterInput && String(iterInput.value || "").trim()) payload.max_iterations = Number(iterInput.value);
  return payload;
}

function showTab(tabKey) {
  state.activeTab = tabKey;
  const tabMap = {
    viewport3d: "tabs.viewport3d_btn",
    geometry: "tabs.geometry_btn",
    solver: "tabs.solver_btn",
    results: "tabs.results_btn",
    validation: "tabs.validation_btn"
  };
  Object.keys(tabMap).forEach(function (key) {
    const btn = document.querySelector('[data-testid="' + tabMap[key] + '"]');
    if (btn) btn.classList.toggle("active", key === tabKey);
  });

  document.getElementById("panel.viewport3d").hidden = tabKey !== "viewport3d";
  document.getElementById("panel.imageView").hidden = !(tabKey === "geometry" || tabKey === "solver");
  document.getElementById("panel.resultsView").hidden = tabKey !== "results";
  document.getElementById("panel.validationView").hidden = tabKey !== "validation";

  if (tabKey === "viewport3d") {
    update3DViewport();
  } else if (tabKey === "geometry" || tabKey === "solver") {
    const img = document.getElementById("preview.image");
    const empty = document.getElementById("preview.empty");
    const src = state.images[tabKey];
    if (src) {
      img.src = src;
      img.hidden = false;
      empty.hidden = true;
    } else {
      img.hidden = true;
      empty.hidden = false;
    }
  }
}

function renderValidationTable(rows) {
  const host = document.getElementById("table.validation_host");
  if (!host) return;
  host.textContent = "";
  const table = document.createElement("table");
  setHtml(table, "<thead><tr><th>Benchmark</th><th>Metric</th><th>Reference Value</th></tr></thead><tbody></tbody>");
  const tbody = table.querySelector("tbody");
  (rows || []).forEach(function (item) {
    const tr = document.createElement("tr");
    [item.benchmark, item.metric, item.referenceValue].forEach(function (cellVal) {
      const td = document.createElement("td");
      td.textContent = String(cellVal);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  host.appendChild(table);
}

function renderSweepResults(rows, csvText, residualsPlot) {
  if (csvText) state.resultsCsv = csvText;
  const resImg = document.getElementById("residuals.image");
  const resEmpty = document.getElementById("residuals.empty");
  if (residualsPlot) {
    resImg.src = residualsPlot;
    resImg.hidden = false;
    resEmpty.hidden = true;
  } else {
    resImg.hidden = true;
    resEmpty.hidden = false;
  }

  const host = document.getElementById("results.table_host");
  host.textContent = "";
  if (!rows || rows.length === 0) {
    setHtml(host, "<p class='muted'>No solved aerodynamic coefficient rows yet.</p>");
    return;
  }
  const cols = Object.keys(rows[0]);
  const table = document.createElement("table");
  const headHtml = cols.map(function (col) { return "<th>" + col + "</th>"; }).join("");
  setHtml(table, "<thead><tr>" + headHtml + "</tr></thead><tbody></tbody>");
  const tbody = table.querySelector("tbody");
  rows.forEach(function (row) {
    const tr = document.createElement("tr");
    cols.forEach(function (col) {
      const td = document.createElement("td");
      td.textContent = String(row[col]);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  host.appendChild(table);
}

function renderAnalyticalComparison(comp) {
  const host = document.getElementById("results.analytical_host");
  if (!host) return;
  host.textContent = "";
  const rows = comp && Array.isArray(comp.rows) ? comp.rows : [];
  state.comparisonRows = rows;
  updateDragCurveButton();
  if (rows.length === 0) {
    setHtml(host, "<p class='muted'>CFD vs. Analytical (Barrowman / DATCOM) accuracy envelope appears after loading sample results, importing a case, or running a sweep.</p>");
    return;
  }
  const heading = document.createElement("h3");
  heading.className = "section-heading";
  heading.textContent = state.resultsSynthetic
    ? "Demo dataset vs. analytical estimate (synthetic, not a validation)"
    : "CFD vs. Analytical (Barrowman / DATCOM) Accuracy Envelope";
  host.appendChild(heading);

  const table = document.createElement("table");
  setHtml(table, "<thead><tr><th>Case</th><th>Mach</th><th>Alpha (deg)</th><th>CFD Cd</th><th>Analytical Cd</th><th>Delta %</th><th>CFD Cl</th><th>Analytical Cl</th><th>CFD Xcp (m)</th><th>Analytical Xcp (m)</th><th>Envelope Band</th><th>Status</th></tr></thead><tbody></tbody>");
  const tbody = table.querySelector("tbody");
  rows.forEach(function (item) {
    const tr = document.createElement("tr");
    const cfdXcp = item.cfdXcpMeters !== null && item.cfdXcpMeters !== undefined ? String(item.cfdXcpMeters) : "--";
    const deltaSign = Number(item.cdDeltaPct) >= 0 ? "+" : "";
    const cells = [
      item.caseName,
      item.mach,
      item.alphaDeg,
      item.cfdCd,
      item.analyticalCd,
      deltaSign + String(item.cdDeltaPct) + "%",
      item.cfdCl,
      item.analyticalCl,
      cfdXcp,
      item.analyticalXcpMeters,
      item.envelopeBand
    ];
    cells.forEach(function (val) {
      const td = document.createElement("td");
      td.textContent = String(val);
      tr.appendChild(td);
    });
    const statusTd = document.createElement("td");
    const badge = document.createElement("span");
    const isPass = item.badge === "PASS";
    badge.className = "envelope-badge " + (isPass ? "is-pass" : "is-caution");
    badge.textContent = String(item.badge || "CAUTION");
    badge.title = String(item.caution || "");
    statusTd.appendChild(badge);
    tr.appendChild(statusTd);
    tbody.appendChild(tr);
  });
  host.appendChild(table);
}

function renderLiveValidationRows(rows) {
  const host = document.getElementById("validation.live_host");
  host.textContent = "";
  if (!rows || rows.length === 0) return;
  const table = document.createElement("table");
  setHtml(table, "<thead><tr><th>Benchmark Case</th><th>Computed</th><th>Reference</th><th>Delta %</th><th>Status</th></tr></thead><tbody></tbody>");
  const tbody = table.querySelector("tbody");
  rows.forEach(function (item) {
    const tr = document.createElement("tr");
    [item.caseName, item.computedValue, item.referenceValue, item.deltaPct + "%", item.passed ? "PASS" : "CHECK"].forEach(function (val) {
      const td = document.createElement("td");
      td.textContent = String(val);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  host.appendChild(table);
}

async function buildGeometry() {
  state.geometrySource = "parametric";
  setStatus("Assembling parametric rocket panel mesh...");
  const res = await apiPost("/api/geometry", currentPayload());
  if (!res.ok) {
    setStatus(res.error || "Geometry build failed.");
    return;
  }
  state.images.geometry = res.previewImage;
  state.mesh3d = res.mesh3d;
  document.getElementById("kpi.panels").textContent = String(res.metrics.panelCount);
  const shapeVal = document.getElementById("rocket.nosecone_shape").value;
  const finsVal = document.getElementById("rocket.fin_count").value;
  updateViewportAriaLabel("Interactive 3D view of parametric rocket (" + shapeVal + " nosecone, " + finsVal + " fins, " + res.metrics.lengthMeters + " m long)");
  if (state.activeTab === "viewport3d") {
    update3DViewport();
  } else {
    showTab(state.activeTab);
  }
  const warningText = Array.isArray(res.warnings) && res.warnings.length > 0 ? " " + res.warnings.join(" ") : "";
  setStatus(res.message + warningText);
  pulseConfirm("rocket.build_btn");
}

async function applyCadImport() {
  const fileEl = document.getElementById("cad.file_input");
  const file = fileEl && fileEl.files ? fileEl.files[0] : null;
  if (!file) {
    setStatus("Select an STL, OBJ, or STEP file to import.");
    return;
  }
  setStatus("Importing and transforming " + file.name + "...");
  const buffer = await file.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binaryStr = "";
  for (let idx = 0; idx < bytes.length; idx++) {
    binaryStr += String.fromCharCode(bytes[idx]);
  }
  const b64 = btoa(binaryStr);
  const res = await apiPost("/api/import_cad", {
    fileName: file.name,
    fileBase64: b64,
    unit: document.getElementById("cad.unit_select").value,
    scale: Number(document.getElementById("cad.scale_input").value || 1.0),
    rot_x: Number(document.getElementById("cad.rot_x_input").value || 0),
    rot_y: Number(document.getElementById("cad.rot_y_input").value || 0),
    rot_z: Number(document.getElementById("cad.rot_z_input").value || 0)
  });
  state.geometrySource = "cad";
  state.images.geometry = res.previewImage;
  state.mesh3d = res.mesh3d;
  document.getElementById("kpi.panels").textContent = String(res.metrics.panelCount);
  updateViewportAriaLabel("Interactive 3D view of imported CAD geometry (" + file.name + ", " + res.metrics.panelCount + " panels)");
  showTab("viewport3d");
  setStatus(res.message);
}

async function applyOrkImport() {
  const fileEl = document.getElementById("ork.file_input");
  const file = fileEl && fileEl.files ? fileEl.files[0] : null;
  if (!file) {
    setStatus("Select an OpenRocket (.ork) file to import.");
    return;
  }
  setStatus("Importing OpenRocket design " + file.name + "...");
  const buffer = await file.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  let binaryStr = "";
  for (let idx = 0; idx < bytes.length; idx++) {
    binaryStr += String.fromCharCode(bytes[idx]);
  }
  const b64 = btoa(binaryStr);
  const res = await apiPost("/api/import_ork", {
    fileName: file.name,
    fileBase64: b64,
    theme: state.theme
  });
  const p = res.orkParams || {};
  if (p.nosecone_shape) document.getElementById("rocket.nosecone_shape").value = p.nosecone_shape;
  if (p.nosecone_length) document.getElementById("rocket.nosecone_length").value = p.nosecone_length;
  if (p.body_length) document.getElementById("rocket.body_length").value = p.body_length;
  if (p.diameter) document.getElementById("rocket.diameter").value = p.diameter;
  if (p.fin_count) document.getElementById("rocket.fin_count").value = p.fin_count;
  if (p.fin_span) document.getElementById("rocket.fin_span").value = p.fin_span;
  state.extraGeom = {
    fin_root_chord: p.fin_root_chord,
    fin_tip_chord: p.fin_tip_chord,
    fin_sweep: p.fin_sweep,
    boattail_enabled: p.boattail_enabled,
    boattail_length: p.boattail_length,
    boattail_aft_diameter: p.boattail_aft_diameter
  };
  state.geometrySource = "parametric";
  state.images.geometry = res.previewImage;
  state.mesh3d = res.mesh3d;
  document.getElementById("kpi.panels").textContent = String(res.metrics.panelCount);
  updateViewportAriaLabel("Interactive 3D view of OpenRocket design (" + (p.name || file.name) + ", " + (p.fin_count || 4) + " fins)");
  showTab("viewport3d");
  setStatus(res.message);
}

async function evaluateCondition() {
  setStatus("Evaluating US Standard Atmosphere and OpenFOAM solver regime...");
  const res = await apiPost("/api/condition", currentPayload());
  const cond = res.condition;
  state.lastCondition = cond;
  document.getElementById("kpi.mach").textContent = String(cond.mach);
  renderSolverKpi(cond.solver, cond.solverVerified);
  document.getElementById("kpi.pressure").textContent = cond.dynamicPressurePa.toLocaleString() + " Pa";
  state.images.solver = res.solverPlotImage;
  if (state.activeTab === "solver") showTab("solver");
  const warningText = Array.isArray(res.warnings) && res.warnings.length > 0 ? " " + res.warnings.join(" ") : "";
  setStatus(res.message + warningText);
  pulseConfirm("flow.compute_btn");
}

async function exportCase() {
  setStatus("Generating runnable OpenFOAM v2412 case and zip archive...");
  const res = await apiPost("/api/export_case", currentPayload());
  const host = document.getElementById("files.case_host");
  if (host) {
    host.textContent = "";
    const summary = document.createElement("div");
    summary.id = "export.summary";
    summary.className = "panel-surface export-summary";

    const titleRow = document.createElement("div");
    titleRow.className = "controls-bar";
    const titleStrong = document.createElement("strong");
    titleStrong.textContent = "Exported runnable " + String(res.solver || "OpenFOAM") + " case";
    titleRow.appendChild(titleStrong);
    if (res.solverVerified === false) {
      const badge = document.createElement("span");
      badge.className = "envelope-badge is-caution";
      badge.textContent = "Experimental";
      titleRow.appendChild(badge);
    }
    summary.appendChild(titleRow);

    const pathCode = document.createElement("code");
    pathCode.className = "export-path";
    pathCode.textContent = String(res.caseDir || res.caseDirName || "");
    summary.appendChild(pathCode);

    const actions = document.createElement("div");
    actions.className = "controls-bar";
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.id = "export.copy_path_btn";
    copyBtn.setAttribute("data-testid", "export.copy_path_btn");
    copyBtn.className = "btn-secondary";
    copyBtn.textContent = "Copy path";
    copyBtn.addEventListener("click", async function () {
      const targetPath = String(res.caseDir || res.caseDirName || "");
      try {
        await navigator.clipboard.writeText(targetPath);
        copyBtn.textContent = "Copied";
        setTimeout(function () { copyBtn.textContent = "Copy path"; }, 2000);
      } catch (err) {
        setStatus("Copy failed. Select the path and copy it manually.");
      }
    });
    actions.appendChild(copyBtn);

    if (res.downloadUrl) {
      const dlLink = document.createElement("a");
      dlLink.id = "export.download_btn";
      dlLink.setAttribute("data-testid", "export.download_btn");
      dlLink.className = "btn-secondary btn-link";
      dlLink.href = String(res.downloadUrl);
      dlLink.setAttribute("download", "");
      dlLink.textContent = "Download zip";
      actions.appendChild(dlLink);
    }
    summary.appendChild(actions);

    const hint = document.createElement("p");
    hint.className = "muted";
    hint.textContent = "Run it: source the OpenFOAM v2412 bashrc, cd into the folder, then ./Allrun. Open case.foam in ParaView to view results.";
    summary.appendChild(hint);
    host.appendChild(summary);

    const table = document.createElement("table");
    setHtml(table, "<thead><tr><th>Generated Case File</th></tr></thead><tbody></tbody>");
    const tbody = table.querySelector("tbody");
    (res.files || []).forEach(function (rel) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.textContent = String(rel);
      tr.appendChild(td);
      tbody.appendChild(tr);
    });
    host.appendChild(table);
  }
  setStatus(res.message);
}

async function pollActiveJob() {
  if (!state.currentJobId) return;
  const res = await apiGet("/api/jobs/" + encodeURIComponent(state.currentJobId));
  const job = res.job;
  if (!job) return;
  setStatus(job.message);
  if (job.logs && job.logs.length > 0) setRunnerLog(job.logs.join("\n"));
  if (job.kind === "sweep") {
    setSyntheticNote(false);
    renderSweepResults(job.rows, job.csv, job.residualsPlot);
    if (job.analyticalComparison) renderAnalyticalComparison(job.analyticalComparison);
  } else if (job.kind === "validation" && job.validationRows.length > 0) {
    renderLiveValidationRows(job.validationRows);
  }
  if (job.status === "running") {
    state.pollTimer = setTimeout(pollActiveJob, 800);
  } else {
    state.pollTimer = null;
    if (job.status === "completed" && state.autoExportDragCurve) {
      state.autoExportDragCurve = false;
      exportDragCurveCsv();
    } else if (job.status !== "running") {
      state.autoExportDragCurve = false;
    }
    if (job.status === "failed" && /bashrc|distro/i.test(String(job.message || ""))) {
      const settingsEl = document.getElementById("runner.settings");
      if (settingsEl) settingsEl.open = true;
    }
  }
}

async function runMachSweepPreset() {
  const condRes = await apiPost("/api/condition", currentPayload());
  const aMps = Number((condRes.condition && condRes.condition.speedOfSoundMps) || 340.3);
  const machPts = [0.3, 0.5, 0.7, 0.9, 1.05, 1.2, 1.5, 2.0];
  const velocities = machPts.map(function (m) { return (m * aMps).toFixed(1); });
  document.getElementById("runner.sweep_velocities").value = velocities.join(", ");
  document.getElementById("runner.sweep_alphas").value = "0";
  state.autoExportDragCurve = true;
  await startSweepJob();
}

function buildProjectSnapshot() {
  return {
    schema: "rocketcfd.project.v1",
    theme: state.theme,
    geometry: {
      source: document.getElementById("rocket.source_select").value,
      nosecone_shape: document.getElementById("rocket.nosecone_shape").value,
      nosecone_length: readNumInput("rocket.nosecone_length"),
      body_length: readNumInput("rocket.body_length"),
      diameter: readNumInput("rocket.diameter"),
      fin_count: readNumInput("rocket.fin_count"),
      fin_span: readNumInput("rocket.fin_span"),
      cad_unit: document.getElementById("cad.unit_select").value,
      cad_scale: readNumInput("cad.scale_input"),
      cad_rot_x: readNumInput("cad.rot_x_input"),
      cad_rot_y: readNumInput("cad.rot_y_input"),
      cad_rot_z: readNumInput("cad.rot_z_input"),
      extra: state.extraGeom
    },
    condition: {
      altitude_m: readNumInput("flow.altitude_input"),
      velocity_mps: readNumInput("flow.velocity_input"),
      alpha_deg: readNumInput("flow.alpha_input"),
      mesh_preset: document.getElementById("flow.mesh_preset").value
    },
    runner: {
      backend: document.getElementById("runner.backend_select").value,
      dialect: (document.getElementById("runner.dialect_select") || {}).value || "esi",
      cores: readNumInput("runner.cores_input"),
      sweep_velocities: document.getElementById("runner.sweep_velocities").value,
      sweep_alphas: document.getElementById("runner.sweep_alphas").value,
      openfoam_bashrc: document.getElementById("runner.bashrc_input").value,
      wsl_distro: document.getElementById("runner.wsl_distro_input").value,
      docker_image: document.getElementById("runner.docker_image_input").value,
      case_root: document.getElementById("runner.case_root_input").value,
      turbulence_model: document.getElementById("runner.turbulence_select").value,
      max_iterations: readNumInput("runner.iterations_input")
    }
  };
}

function applyProjectSnapshot(snap) {
  if (!snap || typeof snap !== "object" || snap.schema !== "rocketcfd.project.v1") {
    throw new Error("Unsupported project file format (expected rocketcfd.project.v1 JSON).");
  }
  const g = snap.geometry || {};
  const c = snap.condition || {};
  const r = snap.runner || {};
  const assign = function (id, val) {
    const el = document.getElementById(id);
    if (el && val !== undefined && val !== null && val !== "") el.value = String(val);
  };
  assign("rocket.source_select", g.source);
  assign("rocket.nosecone_shape", g.nosecone_shape);
  assign("rocket.nosecone_length", g.nosecone_length);
  assign("rocket.body_length", g.body_length);
  assign("rocket.diameter", g.diameter);
  assign("rocket.fin_count", g.fin_count);
  assign("rocket.fin_span", g.fin_span);
  assign("cad.unit_select", g.cad_unit);
  assign("cad.scale_input", g.cad_scale);
  assign("cad.rot_x_input", g.cad_rot_x);
  assign("cad.rot_y_input", g.cad_rot_y);
  assign("cad.rot_z_input", g.cad_rot_z);
  state.extraGeom = (g.extra && typeof g.extra === "object") ? g.extra : {};
  assign("flow.altitude_input", c.altitude_m);
  assign("flow.velocity_mps", c.velocity_mps);
  assign("flow.alpha_input", c.alpha_deg);
  assign("flow.mesh_preset", c.mesh_preset);
  assign("runner.backend_select", r.backend);
  assign("runner.dialect_select", r.dialect);
  assign("runner.cores_input", r.cores);
  assign("runner.sweep_velocities", r.sweep_velocities);
  assign("runner.sweep_alphas", r.sweep_alphas);
  assign("runner.bashrc_input", r.openfoam_bashrc);
  assign("runner.wsl_distro_input", r.wsl_distro);
  assign("runner.docker_image_input", r.docker_image);
  assign("runner.case_root_input", r.case_root);
  assign("runner.turbulence_select", r.turbulence_model);
  assign("runner.iterations_input", r.max_iterations);
  updateRunnerFieldVisibility();
  saveRunnerSettings();
}

async function startSweepJob() {
  if (state.pollTimer) clearTimeout(state.pollTimer);
  const expPrefix = state.lastCondition && state.lastCondition.solverVerified === false ? "Experimental regime. " : "";
  setStatus(expPrefix + "Starting OpenFOAM aerodynamic sweep...");
  const res = await apiPost("/api/sweep/start", currentPayload());
  state.currentJobId = res.jobId;
  setStatus(expPrefix + res.message);
  showTab("results");
  state.pollTimer = setTimeout(pollActiveJob, 600);
}

async function cancelActiveJob() {
  if (!state.currentJobId) {
    setStatus("No active OpenFOAM job running.");
    return;
  }
  const res = await apiPost("/api/jobs/" + encodeURIComponent(state.currentJobId) + "/cancel", {});
  setStatus(res.message || "Cancellation sent.");
}

async function importResultsFolder() {
  const dirStr = document.getElementById("results.import_path_input").value.trim();
  const res = await apiPost("/api/results/import", {
    directory: dirStr,
    geometry: currentPayload(),
    theme: state.theme
  });
  setSyntheticNote(false);
  renderSweepResults(res.rows || [], res.csv || "", res.residualsPlot || "");
  renderAnalyticalComparison(res.analyticalComparison);
  setStatus(res.message);
}

async function loadSampleResults() {
  const sampleSel = document.getElementById("results.sample_select");
  const sampleId = sampleSel ? sampleSel.value : "subsonic_simplefoam";
  setStatus("Loading synthetic demo dataset...");
  const res = await apiPost("/api/results/sample", { sampleId: sampleId, theme: state.theme });
  setSyntheticNote(res.synthetic === true);
  if (res.condition) {
    state.lastCondition = res.condition;
    document.getElementById("kpi.mach").textContent = String(res.condition.mach);
    renderSolverKpi(res.condition.solver, res.condition.solverVerified);
    document.getElementById("kpi.pressure").textContent = Number(res.condition.dynamicPressurePa || 0).toLocaleString() + " Pa";
  }
  if (res.logs && res.logs.length > 0) setRunnerLog(res.logs.join("\n"));
  if (res.mesh3d) {
    state.mesh3d = res.mesh3d;
    const modeSel = document.getElementById("viewport.mode_select");
    if (modeSel) modeSel.value = "cp";
    update3DViewport();
  }
  renderSweepResults(res.rows || [], res.csv || "", res.residualsPlot || "");
  renderAnalyticalComparison(res.analyticalComparison);
  setStatus(res.message);
}

async function runLiveValidation() {
  if (state.pollTimer) clearTimeout(state.pollTimer);
  setStatus("Starting live OpenFOAM canonical validation suite...");
  const res = await apiPost("/api/validation/run", currentPayload());
  state.currentJobId = res.jobId;
  setStatus(res.message);
  state.pollTimer = setTimeout(pollActiveJob, 600);
}

async function generateTaccScript() {
  const launcherSel = document.getElementById("slurm.launcher_select");
  const res = await apiPost("/api/tacc/script", {
    host: document.getElementById("tacc.host_input").value,
    allocation: document.getElementById("tacc.allocation_input").value,
    launcher: launcherSel ? launcherSel.value : "srun",
    application: (state.lastCondition && state.lastCondition.solver) || "rhoCentralFoam"
  });
  const box = document.getElementById("tacc.script_box");
  box.textContent = res.script || "";
  box.hidden = false;
  setStatus(res.message);
}

async function refreshThemedOutputs() {
  const geomPromise = buildGeometry();
  const condPromise = evaluateCondition();
  const valPromise = apiPost("/api/validation", { theme: state.theme }).then(function (valRes) {
    if (valRes && valRes.validationImage) {
      const valImg = document.getElementById("validation.image");
      if (valImg) {
        valImg.src = valRes.validationImage;
        valImg.hidden = false;
      }
    }
  });
  await Promise.all([geomPromise, condPromise, valPromise]);
  update3DViewport();
}

async function initializeStudio() {
  const defaults = await apiGet("/api/defaults");
  const shapeSel = document.getElementById("rocket.nosecone_shape");
  shapeSel.textContent = "";
  (defaults.noseconeShapes || []).forEach(function (shape) {
    const opt = document.createElement("option");
    opt.value = shape.id;
    opt.textContent = shape.label;
    shapeSel.appendChild(opt);
  });
  shapeSel.value = "ogive";

  const presetSel = document.getElementById("flow.mesh_preset");
  presetSel.textContent = "";
  (defaults.meshPresets || []).forEach(function (preset) {
    const opt = document.createElement("option");
    opt.value = preset.name;
    opt.textContent = preset.name + " (y+ " + preset.targetYPlus + ")";
    presetSel.appendChild(opt);
  });
  presetSel.value = "Medium";

  const envEl = document.getElementById("env.status");
  if (envEl && defaults.environment) {
    const env = defaults.environment;
    const wslList = env.wslDistros || [];
    const dockerStr = env.dockerAvailable ? "Docker CLI detected" : "Docker not found";
    const ofStatus = wslList.length > 0 ? ("WSL: " + wslList.join(", ")) : env.nativeOpenFoamBashrc;
    const targetPrefix = defaults.openfoamTarget
      ? ("Target: " + defaults.openfoamTarget + " (supports ESI & Foundation openfoam.org dialects). ")
      : "";
    envEl.textContent = targetPrefix + ofStatus + " | " + dockerStr + " | STEP/IGES CAD: " + (env.brepAvailable ? "Enabled" : "STL/OBJ/PLY");
  }

  const hasBrep = Boolean(defaults.brepAvailable || (defaults.environment && defaults.environment.brepAvailable));
  if (!hasBrep) {
    const cadOpt = document.querySelector('#rocket\\.source_select option[value="cad"]');
    if (cadOpt) cadOpt.textContent = "Import STL / OBJ / PLY";
    const cadInput = document.getElementById("cad.file_input");
    if (cadInput) cadInput.setAttribute("accept", ".stl,.obj,.ply");
    const cadLabelSpan = document.querySelector('label[for="cad.file_input"] span');
    if (cadLabelSpan) cadLabelSpan.textContent = "CAD File (.stl/.obj/.ply)";
  }

  if (defaults.validation) {
    renderValidationTable(defaults.validation.rows);
    const valImg = document.getElementById("validation.image");
    if (valImg && defaults.validation.validationImage) {
      valImg.src = defaults.validation.validationImage;
      valImg.hidden = false;
    }
  }

  const samplesRes = await apiGet("/api/results/samples");
  const sampleSel = document.getElementById("results.sample_select");
  if (sampleSel && Array.isArray(samplesRes.samples)) {
    sampleSel.textContent = "";
    samplesRes.samples.forEach(function (sample) {
      const opt = document.createElement("option");
      opt.value = sample.id;
      opt.textContent = sample.label;
      sampleSel.appendChild(opt);
    });
  }

  const turbSel = document.getElementById("runner.turbulence_select");
  if (turbSel) {
    turbSel.textContent = "";
    (defaults.turbulenceModels || []).forEach(function (modelName) {
      const opt = document.createElement("option");
      opt.value = modelName;
      opt.textContent = modelName;
      turbSel.appendChild(opt);
    });
  }
  const iterInput = document.getElementById("runner.iterations_input");
  if (iterInput && defaults.defaultMaxIterations) {
    iterInput.value = String(defaults.defaultMaxIterations);
  }
  restoreRunnerSettings();
  updateRunnerFieldVisibility();

  await evaluateCondition();
  await buildGeometry();
  updateDragCurveButton();
}

function downloadTextFile(content, filename, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function downloadCsvFile(content, filename) {
  downloadTextFile(content, filename, "text/csv;charset=utf-8");
}

function exportDragCurveCsv() {
  if (state.comparisonRows.length === 0 || state.resultsSynthetic) {
    setStatus("Available after a real sweep or an imported case.");
    return false;
  }
  const byMach = new Map();
  state.comparisonRows.forEach(function (row) {
    const mVal = Number(row.mach);
    const aAbs = Math.abs(Number(row.alphaDeg));
    if (!byMach.has(mVal) || aAbs < byMach.get(mVal).absAlpha) {
      byMach.set(mVal, { mach: mVal, absAlpha: aAbs, cd: Number(row.cfdCd) });
    }
  });
  const sorted = Array.from(byMach.values()).sort(function (a, b) { return a.mach - b.mach; });
  const csvLines = sorted.map(function (entry) { return String(entry.mach) + "," + String(entry.cd); });
  downloadCsvFile(csvLines.join("\n") + "\n", "drag_curve_mach_cd.csv");
  setStatus("Downloaded drag_curve_mach_cd.csv (" + sorted.length + " Mach points).");
  return true;
}

document.addEventListener("DOMContentLoaded", function () {
  applyTheme(initialTheme());

  document.querySelector('[data-testid="rocket.source_select"]').addEventListener("change", function (ev) {
    const sourceMode = ev.target.value;
    document.getElementById("cadControlsBar").hidden = sourceMode !== "cad";
    const orkBar = document.getElementById("orkControlsBar");
    if (orkBar) orkBar.hidden = sourceMode !== "ork";
  });

  document.querySelector('[data-testid="runner.backend_select"]').addEventListener("change", updateRunnerFieldVisibility);
  const runnerDetails = document.getElementById("runner.settings");
  const workspaceEl = document.querySelector(".studio-workspace");
  const runnerPanel = runnerDetails ? runnerDetails.closest(".panel-surface") : null;
  if (runnerDetails && workspaceEl && runnerPanel) {
    runnerDetails.addEventListener("toggle", function () {
      workspaceEl.classList.toggle("has-focus-dim", runnerDetails.open);
      runnerPanel.classList.toggle("is-focused-panel", runnerDetails.open);
    });
  }
  [
    "runner.bashrc_input",
    "runner.wsl_distro_input",
    "runner.docker_image_input",
    "runner.case_root_input",
    "runner.dialect_select",
    "runner.turbulence_select",
    "runner.iterations_input"
  ].forEach(function (id) {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", saveRunnerSettings);
  });

  document.querySelector('[data-testid="project.save_btn"]').addEventListener("click", function () {
    const jsonText = JSON.stringify(buildProjectSnapshot(), null, 2);
    downloadTextFile(jsonText + "\n", "rocketcfd_project.json", "application/json;charset=utf-8");
    setStatus("Saved rocketcfd_project.json (geometry, flight setup, and runner settings).");
  });
  document.querySelector('[data-testid="project.open_btn"]').addEventListener("click", function () {
    const fileInput = document.getElementById("project.file_input");
    if (fileInput) fileInput.click();
  });
  document.getElementById("project.file_input").addEventListener("change", async function (ev) {
    const file = ev.target.files && ev.target.files[0];
    if (!file) return;
    try {
      const text = await file.text();
      applyProjectSnapshot(JSON.parse(text));
      await Promise.all([buildGeometry(), evaluateCondition()]);
      setStatus("Loaded project file " + file.name + ".");
    } catch (err) {
      setStatus("Could not load project file: " + String(err));
    }
  });

  document.querySelector('[data-testid="tabs.viewport3d_btn"]').addEventListener("click", function () { showTab("viewport3d"); });
  document.querySelector('[data-testid="tabs.geometry_btn"]').addEventListener("click", function () { showTab("geometry"); });
  document.querySelector('[data-testid="tabs.solver_btn"]').addEventListener("click", function () { showTab("solver"); });
  document.querySelector('[data-testid="tabs.results_btn"]').addEventListener("click", function () { showTab("results"); });
  document.querySelector('[data-testid="tabs.validation_btn"]').addEventListener("click", function () { showTab("validation"); });

  document.querySelector('[data-testid="viewport.mode_select"]').addEventListener("change", update3DViewport);
  document.querySelector('[data-testid="viewport.reset_btn"]').addEventListener("click", function () {
    resetCameraToMesh(state.mesh3d);
  });

  document.querySelector('[data-testid="rocket.build_btn"]').addEventListener("click", function () {
    withBusy("rocket.build_btn", "Building...", buildGeometry).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="cad.apply_btn"]').addEventListener("click", function () {
    withBusy("cad.apply_btn", "Importing...", applyCadImport).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="ork.apply_btn"]').addEventListener("click", function () {
    withBusy("ork.apply_btn", "Importing .ork...", applyOrkImport).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="flow.compute_btn"]').addEventListener("click", function () {
    withBusy("flow.compute_btn", "Evaluating...", async function () {
      await evaluateCondition();
      showTab("solver");
    }).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="flow.export_btn"]').addEventListener("click", function () {
    withBusy("flow.export_btn", "Exporting...", exportCase).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="runner.mach_sweep_btn"]').addEventListener("click", function () {
    withBusy("runner.mach_sweep_btn", "Setting sweep...", runMachSweepPreset).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="runner.start_sweep_btn"]').addEventListener("click", function () {
    withBusy("runner.start_sweep_btn", "Starting...", startSweepJob).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="runner.cancel_btn"]').addEventListener("click", function () {
    if (state.currentJobId && !window.confirm("Cancel the running sweep? Finished cases are kept.")) {
      return;
    }
    cancelActiveJob().catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="results.import_btn"]').addEventListener("click", function () {
    withBusy("results.import_btn", "Importing...", importResultsFolder).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="results.load_sample_btn"]').addEventListener("click", function () {
    withBusy("results.load_sample_btn", "Loading...", loadSampleResults).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="results.export_csv_btn"]').addEventListener("click", function () {
    if (!state.resultsCsv) {
      setStatus("Run a sweep or import solved OpenFOAM results before exporting CSV.");
      return;
    }
    downloadCsvFile(state.resultsCsv, "rocketcfd_results.csv");
    setStatus("Downloaded rocketcfd_results.csv");
  });
  document.querySelector('[data-testid="results.export_drag_curve_btn"]').addEventListener("click", function () {
    exportDragCurveCsv();
  });
  document.querySelector('[data-testid="validation.run_live_btn"]').addEventListener("click", function () {
    withBusy("validation.run_live_btn", "Starting...", runLiveValidation).catch(function (err) { setStatus(String(err)); });
  });
  document.querySelector('[data-testid="tacc.generate_btn"]').addEventListener("click", function () {
    withBusy("tacc.generate_btn", "Generating...", generateTaccScript).catch(function (err) { setStatus(String(err)); });
  });

  document.querySelector('[data-testid="header.theme_toggle"]').addEventListener("click", function () {
    const nextTheme = state.theme === "light" ? "dark" : "light";
    applyTheme(nextTheme);
    window.localStorage.setItem("rocketcfd.theme", nextTheme);
    if (state.viewer.scene) {
      state.viewer.scene.background = new THREE.Color(themeColor("--viewport-bg"));
      if (state.viewer.renderer && state.viewer.camera) {
        state.viewer.renderer.render(state.viewer.scene, state.viewer.camera);
      }
    }
    if (state.activeTab === "viewport3d") {
      update3DViewport();
    }
    refreshThemedOutputs().catch(function (err) { setStatus(String(err)); });
  });

  initializeStudio().catch(function (err) {
    setStatus("Failed to initialize RocketCFD Studio: " + String(err));
  });
});
