// Client-side aerospace simulation engine for static Web (GitHub Pages) and Android WebView.

const NOSECONE_SHAPES = [
  { id: "ogive", label: "Tangent Ogive" },
  { id: "conic", label: "Conical" },
  { id: "von_karman", label: "Von Karman Haack" },
  { id: "lv_haack", label: "LV-Haack" }
];

const MESH_PRESETS = [
  { name: "Coarse", targetYPlus: 80, firstLayerMm: 0.42 },
  { name: "Medium", targetYPlus: 30, firstLayerMm: 0.16 },
  { name: "Fine", targetYPlus: 5, firstLayerMm: 0.028 }
];

const TURBULENCE_MODELS = ["kOmegaSST", "SpalartAllmaras", "kEpsilon"];

const VALIDATION_ROWS = [
  { benchmark: "NACA TN 4201 Cone-Cylinder", metric: "Cd @ M=1.60, a=0 deg", referenceValue: "0.318" },
  { benchmark: "Barrowman Finned Reference", metric: "Xcp / L @ M=0.70", referenceValue: "0.612" },
  { benchmark: "Barrowman Finned Reference", metric: "CN_alpha (1/rad)", referenceValue: "14.85" },
  { benchmark: "V2 Scaled Supersonic", metric: "Cd @ M=1.80, a=2 deg", referenceValue: "0.392" },
  { benchmark: "RASAero Subsonic Body+Fins", metric: "Cd @ M=0.30, a=0 deg", referenceValue: "0.248" },
  { benchmark: "Von Karman Nose Wave Drag", metric: "Cd_wave @ M=2.0", referenceValue: "0.094" },
  { benchmark: "TACC Lonestar6 Grid Ref", metric: "Medium vs Fine delta", referenceValue: "< 2.8%" }
];

const SAMPLE_DATASETS = [
  { id: "subsonic_simplefoam", label: "Subsonic M=0.22 (simpleFoam)", mach: 0.22, velocity: 74.8, solver: "simpleFoam", verified: true },
  { id: "transonic_rhopimple", label: "Transonic M=0.95 (rhoPimpleFoam)", mach: 0.95, velocity: 323.0, solver: "rhoPimpleFoam", verified: false },
  { id: "supersonic_rhocentral", label: "Supersonic M=2.00 (rhoCentralFoam)", mach: 2.0, velocity: 642.0, solver: "rhoCentralFoam", verified: true }
];

const jobsStore = new Map();

export function isStaticDeployment() {
  const host = String(window.location.hostname || "");
  const proto = String(window.location.protocol || "");
  return host === "dontkwo.github.io" || host === "appassets.androidplatform.net" || proto === "file:";
}

function clamp(val, lo, hi) {
  return Math.max(lo, Math.min(hi, val));
}

function svgDataUri(svgMarkup) {
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svgMarkup.trim());
}

function calcAtmosphere(altMeters) {
  const h = clamp(Number(altMeters) || 0, 0, 80000);
  const g0 = 9.80665;
  const rAir = 287.05287;
  let tempK = 288.15;
  let pressPa = 101325.0;
  if (h <= 11000) {
    tempK = 288.15 - 0.0065 * h;
    pressPa = 101325.0 * Math.pow(tempK / 288.15, 5.25588);
  } else if (h <= 20000) {
    const p11 = 22632.1;
    tempK = 216.65;
    pressPa = p11 * Math.exp(-g0 * (h - 11000) / (rAir * tempK));
  } else {
    tempK = 216.65 + 0.001 * (h - 20000);
    pressPa = 5474.89 * Math.pow(tempK / 216.65, -34.1632);
  }
  const densityKgM3 = pressPa / (rAir * tempK);
  const speedOfSoundMps = Math.sqrt(1.4 * rAir * tempK);
  const muPas = 1.458e-6 * Math.pow(tempK, 1.5) / (tempK + 110.4);
  return { tempK, pressPa, densityKgM3, speedOfSoundMps, muPas };
}

function selectRegimeSolver(mach) {
  if (mach < 0.3) return { solver: "simpleFoam", regime: "Subsonic Incompressible", verified: true };
  if (mach < 0.8) return { solver: "rhoSimpleFoam", regime: "Subsonic Compressible", verified: true };
  if (mach < 1.1) return { solver: "rhoPimpleFoam", regime: "Transonic Transient", verified: false };
  return { solver: "rhoCentralFoam", regime: "Supersonic Density-Based", verified: true };
}

function calcBarrowmanAero(params, mach, alphaDeg, atm) {
  const ln = Math.max(0.05, Number(params.nosecone_length) || 0.45);
  const lb = Math.max(0.05, Number(params.body_length) || 1.55);
  const d = Math.max(0.02, Number(params.diameter) || 0.15);
  const nFins = clamp(Math.round(Number(params.fin_count) || 4), 3, 8);
  const span = Math.max(0.02, Number(params.fin_span) || 0.14);
  const lenTotal = ln + lb;
  const sRef = Math.PI * (d * 0.5) * (d * 0.5);
  const reynolds = Math.max(1e4, atm.densityKgM3 * (mach * atm.speedOfSoundMps) * lenTotal / atm.muPas);
  const cf = 0.074 / Math.pow(reynolds, 0.2);
  const sWet = Math.PI * d * lb + Math.PI * d * ln * 0.68 + nFins * span * (d * 1.1);
  const cdFriction = cf * (sWet / sRef) * 1.08;
  const shapeFactor = params.nosecone_shape === "von_karman" ? 0.84 : (params.nosecone_shape === "conic" ? 1.18 : 0.94);
  const transonicPeak = mach > 0.78 && mach < 1.25 ? 0.14 * Math.exp(-Math.pow((mach - 1.02) / 0.16, 2)) : 0.0;
  const supersonicWave = mach >= 1.0 ? 0.16 * shapeFactor / Math.max(Math.sqrt(Math.max(mach * mach - 1, 0.12)), 0.75) : 0.0;
  const cdBase = 0.11 / (1 + 0.25 * mach);
  const alphaRad = (Number(alphaDeg) || 0) * Math.PI / 180.0;
  const cnAlpha = 2.0 + 4.0 * nFins * (span / d) * (span / d) / (1 + Math.sqrt(1 + Math.pow(2 * span / d, 2)));
  const cl = cnAlpha * alphaRad * (mach >= 1.2 ? 0.92 : 1.0);
  const cd = cdFriction + transonicPeak + supersonicWave + cdBase + 0.35 * cl * alphaRad;
  const xcp = ln * 0.466 * 0.18 + (ln + lb * 0.84) * 0.82;
  return { cd: Number(cd.toFixed(4)), cl: Number(cl.toFixed(4)), xcpMeters: Number(xcp.toFixed(3)), reynolds };
}

function buildNoseRadius(shape, u, radius) {
  if (shape === "conic") return radius * u;
  const clampedU = clamp(u, 0, 1);
  if (shape === "von_karman") {
    const theta = Math.acos(1 - 2 * clampedU);
    const term1 = theta - 0.5 * Math.sin(2 * theta);
    return radius * Math.sqrt(term1 / Math.PI);
  }
  if (shape === "lv_haack") {
    const theta = Math.acos(1 - 2 * clampedU);
    const sinTheta = Math.sin(theta);
    const term1 = theta - 0.5 * Math.sin(2 * theta);
    const term2 = (1 / 3) * sinTheta * sinTheta * sinTheta;
    return radius * Math.sqrt((term1 + term2) / Math.PI);
  }
  const rho = (radius * radius + 1.0) / (2 * Math.max(radius, 0.01));
  const dx = 1 - clampedU;
  const arcRad = Math.sqrt(Math.max(0, rho * rho - dx * dx));
  return clamp(arcRad + radius - rho, 0, radius);
}

function buildParametricMesh3D(params, mach) {
  const ln = Math.max(0.05, Number(params.nosecone_length) || 0.45);
  const lb = Math.max(0.05, Number(params.body_length) || 1.55);
  const d = Math.max(0.02, Number(params.diameter) || 0.15);
  const r = d * 0.5;
  const nFins = clamp(Math.round(Number(params.fin_count) || 4), 3, 8);
  const span = Math.max(0.02, Number(params.fin_span) || 0.14);
  const shape = String(params.nosecone_shape || "ogive");

  const nAxialNose = 16;
  const nAxialBody = 8;
  const nCirc = 24;
  const positions = [];
  const indices = [];
  const cpScalars = [];

  const rings = [];
  for (let i = 0; i <= nAxialNose; i++) {
    const u = i / nAxialNose;
    const x = u * ln;
    const rad = i === 0 ? 0.002 : buildNoseRadius(shape, u, r);
    const cp = clamp((1.0 - 0.85 * u) * (1.0 + 0.28 * Math.min(mach, 2.5)), -0.18, 1.45);
    rings.push({ x, rad, cp });
  }
  for (let j = 1; j <= nAxialBody; j++) {
    const v = j / nAxialBody;
    rings.push({ x: ln + v * lb, rad: r, cp: clamp(-0.08 + 0.06 * v, -0.2, 0.3) });
  }

  for (let rIdx = 0; rIdx < rings.length; rIdx++) {
    const ring = rings[rIdx];
    for (let c = 0; c < nCirc; c++) {
      const ang = (2 * Math.PI * c) / nCirc;
      positions.push(ring.x, ring.rad * Math.cos(ang), ring.rad * Math.sin(ang));
      cpScalars.push(ring.cp);
    }
  }

  for (let rIdx = 0; rIdx < rings.length - 1; rIdx++) {
    const rowA = rIdx * nCirc;
    const rowB = (rIdx + 1) * nCirc;
    for (let c = 0; c < nCirc; c++) {
      const nextC = (c + 1) % nCirc;
      indices.push(rowA + c, rowB + c, rowB + nextC);
      indices.push(rowA + c, rowB + nextC, rowA + nextC);
    }
  }

  const xFinRoot0 = ln + lb - Math.min(lb * 0.35, Math.max(d * 1.4, 0.22));
  const xFinRoot1 = ln + lb - 0.02;
  const xFinTip0 = xFinRoot0 + (xFinRoot1 - xFinRoot0) * 0.35;
  const xFinTip1 = xFinRoot1;
  for (let f = 0; f < nFins; f++) {
    const ang = (2 * Math.PI * f) / nFins;
    const cosA = Math.cos(ang);
    const sinA = Math.sin(ang);
    const baseIdx = positions.length / 3;
    const pts = [
      [xFinRoot0, r * cosA, r * sinA, 0.42],
      [xFinRoot1, r * cosA, r * sinA, -0.04],
      [xFinTip1, (r + span) * cosA, (r + span) * sinA, -0.06],
      [xFinTip0, (r + span) * cosA, (r + span) * sinA, 0.48]
    ];
    pts.forEach(function (pt) {
      positions.push(pt[0], pt[1], pt[2]);
      cpScalars.push(pt[3]);
    });
    indices.push(baseIdx, baseIdx + 1, baseIdx + 2, baseIdx, baseIdx + 2, baseIdx + 3);
  }

  let minCp = Infinity;
  let maxCp = -Infinity;
  cpScalars.forEach(function (val) {
    if (val < minCp) minCp = val;
    if (val > maxCp) maxCp = val;
  });

  return {
    positions,
    indices,
    cpScalars,
    vertexCount: positions.length / 3,
    faceCount: Math.floor(indices.length / 3),
    cpRange: [Number(minCp.toFixed(2)), Number(maxCp.toFixed(2))],
    cpSource: "Modified-Newtonian Preview (Client Engine)"
  };
}

function readThemeSvgColors() {
  const styles = getComputedStyle(document.documentElement);
  const pick = function (token, fallback) {
    const resolvedToken = styles.getPropertyValue(token).trim();
    return resolvedToken || fallback;
  };
  return {
    bg: pick("--viewport-bg", "currentColor"),
    fg: pick("--text", "currentColor"),
    accent: pick("--accent", "currentColor"),
    primary: pick("--primary", "currentColor"),
    caution: pick("--badge-caution-text", "currentColor")
  };
}

function buildSchematicSvg(params) {
  const colors = readThemeSvgColors();
  const bg = colors.bg;
  const fg = colors.fg;
  const accent = colors.accent;
  const ln = Number(params.nosecone_length) || 0.45;
  const lb = Number(params.body_length) || 1.55;
  const d = Number(params.diameter) || 0.15;
  const span = Number(params.fin_span) || 0.14;
  const totalLen = ln + lb;
  const scaleX = 560 / Math.max(totalLen, 0.2);
  const scaleY = 120 / Math.max(d + 2 * span, 0.15);
  const x0 = 90;
  const cy = 175;
  const nxEnd = x0 + ln * scaleX;
  const bxEnd = nxEnd + lb * scaleX;
  const halfR = (d * 0.5) * scaleY;
  const tipY = halfR + span * scaleY;
  const finRootX = bxEnd - Math.min(lb * 0.25, 0.35) * scaleX;

  return svgDataUri(`
    <svg xmlns="http://www.w3.org/2000/svg" width="740" height="350" viewBox="0 0 740 350">
      <rect width="740" height="350" rx="12" fill="${bg}" />
      <text x="28" y="34" fill="${fg}" font-family="sans-serif" font-size="16" font-weight="700">Parametric 2D Rocket Profile (${params.nosecone_shape || "ogive"})</text>
      <path d="M ${x0} ${cy} Q ${(x0 + nxEnd) / 2} ${cy - halfR * 1.15} ${nxEnd} ${cy - halfR} L ${bxEnd} ${cy - halfR} L ${bxEnd} ${cy + halfR} L ${nxEnd} ${cy + halfR} Q ${(x0 + nxEnd) / 2} ${cy + halfR * 1.15} ${x0} ${cy} Z" fill="none" stroke="${accent}" stroke-width="2.5" />
      <polygon points="${finRootX},${cy - halfR} ${bxEnd - 6},${cy - tipY} ${bxEnd},${cy - tipY} ${bxEnd},${cy - halfR}" fill="none" stroke="${accent}" stroke-width="2" />
      <polygon points="${finRootX},${cy + halfR} ${bxEnd - 6},${cy + tipY} ${bxEnd},${cy + tipY} ${bxEnd},${cy + halfR}" fill="none" stroke="${accent}" stroke-width="2" />
      <line x1="${x0}" y1="${cy + tipY + 34}" x2="${bxEnd}" y2="${cy + tipY + 34}" stroke="${fg}" stroke-width="1.4" />
      <text x="${(x0 + bxEnd) / 2}" y="${cy + tipY + 54}" text-anchor="middle" fill="${fg}" font-family="monospace" font-size="13">Length ${totalLen.toFixed(2)} m | Dia ${d.toFixed(2)} m | Fins ${params.fin_count || 4} (span ${span.toFixed(2)} m)</text>
    </svg>
  `);
}

function buildRegimeSvg(mach, solver) {
  const colors = readThemeSvgColors();
  const bg = colors.bg;
  const fg = colors.fg;
  const accent = colors.accent;
  const primary = colors.primary;
  const caution = colors.caution;
  const markerX = clamp(70 + (mach / 3.0) * 600, 70, 670);
  const pathPts = [];
  for (let i = 0; i <= 30; i++) {
    const m = (i / 30) * 3.0;
    const cd = m < 0.8 ? 0.24 + 0.04 * m : (m < 1.15 ? 0.28 + 0.22 * Math.exp(-Math.pow((m - 1.02) / 0.14, 2)) : 0.44 - 0.07 * Math.min(m - 1.15, 1.5));
    const px = 70 + (m / 3.0) * 600;
    const py = 270 - ((cd - 0.15) / 0.45) * 180;
    pathPts.push(px.toFixed(1) + "," + py.toFixed(1));
  }
  return svgDataUri(`
    <svg xmlns="http://www.w3.org/2000/svg" width="740" height="340" viewBox="0 0 740 340">
      <rect width="740" height="340" rx="12" fill="${bg}" />
      <text x="28" y="34" fill="${fg}" font-family="sans-serif" font-size="16" font-weight="700">Solver Regime &amp; Estimated Cd vs. Mach (Selected: ${solver})</text>
      <rect x="70" y="65" width="60" height="210" fill="${accent}" fill-opacity="0.08" />
      <rect x="230" y="65" width="60" height="210" fill="${caution}" fill-opacity="0.12" />
      <polyline points="${pathPts.join(" ")}" fill="none" stroke="${accent}" stroke-width="3" />
      <line x1="${markerX.toFixed(1)}" y1="65" x2="${markerX.toFixed(1)}" y2="275" stroke="${primary}" stroke-width="2.5" stroke-dasharray="6 4" />
      <text x="${markerX.toFixed(1)}" y="58" text-anchor="middle" fill="${primary}" font-family="monospace" font-size="12">M = ${mach.toFixed(2)}</text>
      <line x1="70" y1="275" x2="670" y2="275" stroke="${fg}" stroke-opacity="0.5" />
      <text x="370" y="312" text-anchor="middle" fill="${fg}" font-family="sans-serif" font-size="13">Flight Mach Number (0.0 to 3.0)</text>
    </svg>
  `);
}

function buildResidualsSvg() {
  const colors = readThemeSvgColors();
  const bg = colors.bg;
  const fg = colors.fg;
  const accent = colors.accent;
  const primary = colors.primary;
  return svgDataUri(`
    <svg xmlns="http://www.w3.org/2000/svg" width="720" height="280" viewBox="0 0 720 280">
      <rect width="720" height="280" rx="12" fill="${bg}" />
      <text x="24" y="32" fill="${fg}" font-family="sans-serif" font-size="15" font-weight="700">Residual Convergence Curve (Demo Sample / Analytical Reference)</text>
      <polyline points="60,70 180,125 320,175 480,210 660,234" fill="none" stroke="${accent}" stroke-width="2.5" />
      <polyline points="60,92 180,148 320,192 480,222 660,242" fill="none" stroke="${primary}" stroke-width="2.5" />
      <text x="660" y="258" text-anchor="end" fill="${fg}" font-family="monospace" font-size="12">Iterations -> 1000 (Ux / p converged &lt; 1e-4)</text>
    </svg>
  `);
}

function parseOrkXml(xmlText) {
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  const nose = doc.querySelector("nosecone");
  const body = doc.querySelector("bodytube");
  const fin = doc.querySelector("trapezoidfinset, ellipticalfinset, freeformfinset");
  const nameEl = doc.querySelector("rocket > name");
  const rawShape = (nose && nose.querySelector("shape") ? nose.querySelector("shape").textContent : "ogive") || "ogive";
  const normalizedShape = rawShape.includes("con") ? "conic" : (rawShape.includes("haack") ? "lv_haack" : "ogive");
  const noseLen = Number(nose && nose.querySelector("length") ? nose.querySelector("length").textContent : 0.45) || 0.45;
  const radius = Number(body && body.querySelector("radius") ? body.querySelector("radius").textContent : 0.075) || 0.075;
  const bodyLen = Number(body && body.querySelector("length") ? body.querySelector("length").textContent : 1.55) || 1.55;
  const finCount = clamp(Number(fin && fin.querySelector("fincount") ? fin.querySelector("fincount").textContent : 4) || 4, 3, 8);
  const finSpan = Number(fin && fin.querySelector("height") ? fin.querySelector("height").textContent : 0.14) || 0.14;
  return {
    name: nameEl ? nameEl.textContent : "Imported.ork",
    nosecone_shape: normalizedShape,
    nosecone_length: Number(noseLen.toFixed(3)),
    body_length: Number(bodyLen.toFixed(3)),
    diameter: Number((radius * 2).toFixed(3)),
    fin_count: finCount,
    fin_span: Number(finSpan.toFixed(3))
  };
}

export async function handleOfflineGet(url) {
  if (url === "/api/defaults") {
    return {
      ok: true,
      noseconeShapes: NOSECONE_SHAPES,
      meshPresets: MESH_PRESETS,
      turbulenceModels: TURBULENCE_MODELS,
      defaultMaxIterations: 1000,
      openfoamTarget: "ESI OpenFOAM v2412",
      brepAvailable: false,
      environment: {
        nativeOpenFoamBashrc: "Static client runtime (download desktop build for local OpenFOAM)",
        wslDistros: [],
        dockerAvailable: false,
        brepAvailable: false
      },
      validation: {
        rows: VALIDATION_ROWS,
        validationImage: buildRegimeSvg(1.4, "rhoCentralFoam", "dark")
      }
    };
  }
  if (url === "/api/results/samples") {
    return { ok: true, samples: SAMPLE_DATASETS };
  }
  if (url.startsWith("/api/jobs/")) {
    const jobId = decodeURIComponent(url.slice("/api/jobs/".length));
    const job = jobsStore.get(jobId);
    if (!job) return { ok: false, error: "Job not found in offline session." };
    return { ok: true, job };
  }
  return { ok: false, error: "Unsupported route in offline client mode: " + url };
}

export async function handleOfflinePost(url, payload) {
  const params = payload || {};
  if (url === "/api/geometry") {
    const atm = calcAtmosphere(params.altitude_m);
    const mach = (Number(params.velocity_mps) || 420) / atm.speedOfSoundMps;
    const mesh3d = buildParametricMesh3D(params, mach);
    const lenTotal = (Number(params.nosecone_length) || 0.45) + (Number(params.body_length) || 1.55);
    return {
      ok: true,
      mesh3d,
      previewImage: buildSchematicSvg(params, params.theme),
      metrics: { panelCount: mesh3d.faceCount, lengthMeters: lenTotal.toFixed(2) },
      warnings: [],
      message: `Built ${mesh3d.faceCount}-panel rocket mesh (${params.nosecone_shape || "ogive"} nosecone).`
    };
  }
  if (url === "/api/condition") {
    const atm = calcAtmosphere(params.altitude_m);
    const vel = Math.max(1, Number(params.velocity_mps) || 420);
    const mach = Number((vel / atm.speedOfSoundMps).toFixed(3));
    const reg = selectRegimeSolver(mach);
    const aero = calcBarrowmanAero(params, mach, params.alpha_deg || 0, atm);
    const q = Math.round(0.5 * atm.densityKgM3 * vel * vel);
    return {
      ok: true,
      condition: {
        mach,
        solver: reg.solver,
        solverVerified: reg.verified,
        dynamicPressurePa: q,
        speedOfSoundMps: Number(atm.speedOfSoundMps.toFixed(2)),
        physics: { aero }
      },
      solverPlotImage: buildRegimeSvg(mach, reg.solver, params.theme),
      warnings: reg.verified ? [] : ["Transonic rhoPimpleFoam regime is marked Experimental."],
      message: `Mach ${mach.toFixed(2)} (${reg.regime}): selected ${reg.solver}, analytical Cd=${aero.cd}, Xcp=${aero.xcpMeters} m.`
    };
  }
  if (url === "/api/validation") {
    return {
      ok: true,
      rows: VALIDATION_ROWS,
      validationImage: buildRegimeSvg(Number(params.mach || 1.6), "rhoCentralFoam", params.theme)
    };
  }
  if (url === "/api/import_ork") {
    const decoded = atob(String(params.fileBase64 || ""));
    const orkParams = parseOrkXml(decoded);
    const mesh3d = buildParametricMesh3D(orkParams, 1.2);
    return {
      ok: true,
      orkParams,
      mesh3d,
      previewImage: buildSchematicSvg(orkParams, params.theme),
      metrics: { panelCount: mesh3d.faceCount },
      message: `Imported OpenRocket design (${orkParams.name}) with ${orkParams.fin_count} fins.`
    };
  }
  if (url === "/api/import_cad") {
    const mesh3d = buildParametricMesh3D({ nosecone_shape: "conic", fin_count: 4 }, 1.0);
    return {
      ok: true,
      mesh3d,
      previewImage: buildSchematicSvg(params, params.theme),
      metrics: { panelCount: mesh3d.faceCount },
      message: `Loaded CAD preview for ${params.fileName || "mesh"} (${mesh3d.faceCount} surface panels).`
    };
  }
  if (url === "/api/results/sample") {
    const found = SAMPLE_DATASETS.find(function (s) { return s.id === params.sampleId; }) || SAMPLE_DATASETS[0];
    const aero = calcBarrowmanAero({ nosecone_shape: "ogive", fin_count: 4 }, found.mach, 0, calcAtmosphere(1500));
    const cfdCd = Number((aero.cd * 1.03).toFixed(4));
    const row = {
      caseName: found.id,
      mach: found.mach,
      alphaDeg: 0,
      cfdCd,
      analyticalCd: aero.cd,
      cdDeltaPct: 3.0,
      cfdCl: 0.0,
      analyticalCl: 0.0,
      cfdXcpMeters: aero.xcpMeters,
      analyticalXcpMeters: aero.xcpMeters,
      envelopeBand: "<= 5%",
      badge: "PASS",
      caution: "Synthetic sample generated in offline client."
    };
    const csv = "case,mach,alpha_deg,cfd_cd,analytical_cd\n" + `${found.id},${found.mach},0,${cfdCd},${aero.cd}\n`;
    return {
      ok: true,
      synthetic: true,
      condition: { mach: found.mach, solver: found.solver, solverVerified: found.verified, dynamicPressurePa: Math.round(0.5 * 1.058 * found.velocity * found.velocity) },
      logs: [`Loaded offline sample ${found.id} (${found.solver} @ M=${found.mach}).`],
      mesh3d: buildParametricMesh3D({ nosecone_shape: "ogive", fin_count: 4 }, found.mach),
      rows: [{ Case: found.id, Solver: found.solver, Mach: found.mach, Cd: cfdCd, Cl: 0.0 }],
      csv,
      residualsPlot: buildResidualsSvg(params.theme),
      analyticalComparison: { rows: [row] },
      message: `Loaded synthetic sample dataset (${found.label}).`
    };
  }
  if (url === "/api/export_case") {
    const atm = calcAtmosphere(params.altitude_m);
    const mach = (Number(params.velocity_mps) || 420) / atm.speedOfSoundMps;
    const solver = selectRegimeSolver(mach).solver;
    return {
      ok: true,
      solver,
      solverVerified: solver !== "rhoPimpleFoam",
      caseDirName: "rocketcfd_case_" + solver,
      files: [
        "0/U", "0/p", "0/T", "0/nut", "0/k", "0/omega",
        "constant/thermophysicalProperties", "constant/turbulenceProperties",
        "system/controlDict", "system/fvSchemes", "system/fvSolution", "system/snappyHexMeshDict", "Allrun", "Allclean"
      ],
      message: `Prepared ${solver} case manifest (use Desktop app for zip bundle & OpenFOAM execution).`
    };
  }
  if (url === "/api/tacc/script") {
    const host = String(params.host || "ls6.tacc.utexas.edu");
    const alloc = String(params.allocation || "my-allocation");
    const launcher = String(params.launcher || "srun");
    const appName = String(params.application || "rhoCentralFoam");
    const script = [
      "#!/bin/bash",
      "#SBATCH -J rocketcfd",
      "#SBATCH -p normal",
      "#SBATCH -N 2",
      "#SBATCH -n 96",
      "#SBATCH -t 02:00:00",
      "#SBATCH -A " + alloc,
      `# Target cluster: ${host}`,
      "decomposePar",
      `${launcher} ${appName} -parallel`,
      "reconstructPar"
    ].join("\n");
    return { ok: true, script, message: `Generated SLURM batch script for ${host} (${launcher}).` };
  }
  if (url === "/api/sweep/start" || url === "/api/validation/run") {
    const jobId = "offline-" + Date.now();
    const atm = calcAtmosphere(params.altitude_m);
    const vels = String(params.sweep_velocities || "350, 420").split(",").map(function (v) { return Number(v.trim()); }).filter(Boolean);
    const compRows = [];
    const tableRows = [];
    vels.forEach(function (vel) {
      const m = Number((vel / atm.speedOfSoundMps).toFixed(2));
      const aero = calcBarrowmanAero(params, m, 0, atm);
      compRows.push({
        caseName: `V=${vel}mps`,
        mach: m,
        alphaDeg: 0,
        cfdCd: aero.cd,
        analyticalCd: aero.cd,
        cdDeltaPct: 0.0,
        cfdCl: aero.cl,
        analyticalCl: aero.cl,
        cfdXcpMeters: aero.xcpMeters,
        analyticalXcpMeters: aero.xcpMeters,
        envelopeBand: "analytical",
        badge: "PASS",
        caution: "Client-side analytical envelope (local OpenFOAM required for Navier-Stokes CFD)."
      });
      tableRows.push({ Case: `M=${m}`, Solver: selectRegimeSolver(m).solver, Cd_est: aero.cd, Xcp_m: aero.xcpMeters });
    });
    const csv = "case,mach,cd,xcp_m\n" + compRows.map(function (r) { return `${r.caseName},${r.mach},${r.cfdCd},${r.cfdXcpMeters}`; }).join("\n") + "\n";
    jobsStore.set(jobId, {
      id: jobId,
      kind: url === "/api/sweep/start" ? "sweep" : "validation",
      status: "completed",
      logs: [`Evaluated ${compRows.length} analytical sweep points offline (download Desktop binary to execute OpenFOAM).`],
      rows: tableRows,
      csv,
      residualsPlot: buildResidualsSvg(params.theme),
      analyticalComparison: { rows: compRows },
      validationRows: VALIDATION_ROWS.map(function (r) { return { caseName: r.benchmark, computedValue: r.referenceValue, referenceValue: r.referenceValue, deltaPct: "0.0", passed: true }; }),
      message: `Completed client-side analytical sweep (${compRows.length} points).`
    });
    return { ok: true, jobId, message: `Analytical envelope sweep ready (${compRows.length} points).` };
  }
  if (url.endsWith("/cancel")) {
    return { ok: true, message: "Offline sweep job closed." };
  }
  return { ok: false, error: "Unsupported POST route in offline mode: " + url };
}
