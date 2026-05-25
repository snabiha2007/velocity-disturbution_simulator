import * as THREE from "https://unpkg.com/three@0.164.1/build/three.module.js";

const viewport = document.querySelector("#viewport");
const graphCanvas = document.querySelector("#distribution-graph");
const graphCtx = graphCanvas.getContext("2d");
const closeupCanvas = document.querySelector("#collision-view");

const ui = {
  fps: document.querySelector("#fps"),
  count: document.querySelector("#body-count"),
  temperatureMetric: document.querySelector("#temperature-metric"),
  pause: document.querySelector("#pause"),
  temperature: document.querySelector("#temperature"),
  temperatureOut: document.querySelector("#temperature-out"),
  moleculeCount: document.querySelector("#molecule-count"),
  moleculeCountOut: document.querySelector("#molecule-count-out"),
  timeScale: document.querySelector("#time-scale"),
  timeOut: document.querySelector("#time-out"),
  viewMode: document.querySelector("#view-mode"),
  compare: document.querySelector("#compare"),
  cool: document.querySelector("#cool"),
  heat: document.querySelector("#heat"),
  reset: document.querySelector("#reset"),
  resample: document.querySelector("#resample"),
  graphRange: document.querySelector("#graph-range"),
  collisionLabel: document.querySelector("#collision-label"),
  mostProbable: document.querySelector("#most-probable"),
  meanSpeed: document.querySelector("#mean-speed"),
  rmsSpeed: document.querySelector("#rms-speed"),
  interaction: document.querySelector("#interaction"),
  explainStep: document.querySelector("#explain-step"),
  explainTitle: document.querySelector("#explain-title"),
  explainText: document.querySelector("#explain-text"),
  explainNext: document.querySelector("#explain-next"),
  explainClose: document.querySelector("#explain-close"),
};

const K_B = 1.380649e-23;
const ATOMIC_MASS_UNIT = 1.6605390666e-27;
const N2_MOLECULE_MASS = 28.0134 * ATOMIC_MASS_UNIT;
const SIM_SPEED_SCALE = 0.00064;
const MAX_MOLECULES = 430;
const MOLECULE_RADIUS = 0.024;
const RENDER_RADIUS = 0.032;
const CHAMBER = { width: 2.05, height: 1.28, depth: 1.12, floorY: 0.34 };
const HISTOGRAM_BINS = 34;

const state = {
  paused: false,
  temperatureK: 300,
  targetCount: 260,
  timeScale: 1,
  compareCurves: true,
  particles: [],
  collisionEvents: [],
  lastCollision: null,
  lastTime: performance.now(),
  frameTimes: [],
  graphFrame: 0,
  graphDisplayTemperatureK: 300,
  graphDisplayBins: Array.from({ length: HISTOGRAM_BINS }, () => 0),
  explanationIndex: 0,
};

const explanationSteps = [
  {
    title: "Gas molecules have different speeds",
    text: "Some are slow, many are medium speed, and a few are very fast.",
  },
  {
    title: "The tallest part is the common speed",
    text: "The peak shows the speed range with the most molecules.",
  },
  {
    title: "The long tail means rare fast molecules",
    text: "Only a few molecules get enough energy to move extremely fast.",
  },
  {
    title: "Heating spreads the curve out",
    text: "Higher temperature moves the peak right and makes the fast tail larger.",
  },
  {
    title: "The markers summarize the graph",
    text: "Most probable is the peak, mean is the average, and RMS is pulled higher by fast molecules.",
  },
];

const scene = new THREE.Scene();
scene.fog = new THREE.FogExp2(0x091117, 0.018);

const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 150);
camera.position.set(0.001, 1.85, 4.6);

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.shadowMap.enabled = true;
viewport.appendChild(renderer.domElement);

const controls = createOrbitController(camera, renderer.domElement);
controls.target.set(0, 1, 0);
controls.minPolarAngle = 0.4;
controls.maxPolarAngle = 1.46;
controls.minDistance = 3.7;
controls.maxDistance = 13;

scene.add(new THREE.AmbientLight(0xd7e8ee, 0.82));

const hemi = new THREE.HemisphereLight(0xb7ecff, 0x0e1519, 1.14);
scene.add(hemi);

const key = new THREE.DirectionalLight(0xffffff, 2.05);
key.position.set(4, 6.5, 5.2);
key.castShadow = true;
scene.add(key);

const rim = new THREE.PointLight(0x5fd8c5, 9, 16, 2);
rim.position.set(-2.6, 2.2, -2.2);
scene.add(rim);

const environment = new THREE.Group();
scene.add(environment);

const stage = new THREE.Mesh(
  new THREE.BoxGeometry(5.5, 0.22, 3.7),
  new THREE.MeshStandardMaterial({ color: 0x1a2228, roughness: 0.88, metalness: 0.12 })
);
stage.position.set(0, 0.2, 0);
stage.receiveShadow = true;
environment.add(stage);

const chamberGroup = new THREE.Group();
scene.add(chamberGroup);

const frameMaterial = new THREE.MeshStandardMaterial({
  color: 0xb8cbd4,
  roughness: 0.34,
  metalness: 0.45,
});

const glassMaterial = new THREE.MeshPhysicalMaterial({
  color: 0x9ed8ec,
  transparent: true,
  opacity: 0.055,
  roughness: 0.04,
  metalness: 0,
  transmission: 0.82,
  thickness: 0.65,
  side: THREE.DoubleSide,
  depthWrite: false,
});

const moleculeGeometry = new THREE.IcosahedronGeometry(1, 2);
const moleculeMaterial = new THREE.MeshStandardMaterial({
  color: 0x7fd6ff,
  roughness: 0.18,
  metalness: 0,
  vertexColors: true,
  emissive: 0x071017,
  emissiveIntensity: 0.025,
});
const moleculeMesh = new THREE.InstancedMesh(moleculeGeometry, moleculeMaterial, MAX_MOLECULES);
moleculeMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
moleculeMesh.castShadow = true;
moleculeMesh.frustumCulled = false;
moleculeMesh.renderOrder = 3;
scene.add(moleculeMesh);

const collisionGeometry = new THREE.SphereGeometry(1, 12, 8);
const collisionMaterial = new THREE.MeshBasicMaterial({
  color: 0xffcc66,
  transparent: true,
  opacity: 0.42,
  depthWrite: false,
});
const collisionMesh = new THREE.InstancedMesh(collisionGeometry, collisionMaterial, 36);
collisionMesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
collisionMesh.frustumCulled = false;
collisionMesh.renderOrder = 5;
scene.add(collisionMesh);

const dummy = new THREE.Object3D();
const tempColor = new THREE.Color();
const tempVec = new THREE.Vector3();
const tempVec2 = new THREE.Vector3();

buildChamber();

const closeup = createCloseupScene();

function createOrbitController(activeCamera, domElement) {
  const target = new THREE.Vector3(0, 1, 0);
  const spherical = new THREE.Spherical();
  const offset = new THREE.Vector3();
  const pointer = { active: false, x: 0, y: 0 };

  const controller = {
    target,
    minDistance: 2.8,
    maxDistance: 18,
    minPolarAngle: 0.1,
    maxPolarAngle: Math.PI - 0.1,
    syncFromCamera,
    update,
  };

  function syncFromCamera() {
    offset.copy(activeCamera.position).sub(target);
    spherical.setFromVector3(offset);
    spherical.radius = THREE.MathUtils.clamp(spherical.radius, controller.minDistance, controller.maxDistance);
    spherical.phi = THREE.MathUtils.clamp(spherical.phi, controller.minPolarAngle, controller.maxPolarAngle);
  }

  function update() {
    spherical.radius = THREE.MathUtils.clamp(spherical.radius, controller.minDistance, controller.maxDistance);
    spherical.phi = THREE.MathUtils.clamp(spherical.phi, controller.minPolarAngle, controller.maxPolarAngle);
    activeCamera.position.setFromSpherical(spherical).add(target);
    activeCamera.lookAt(target);
  }

  domElement.addEventListener("pointerdown", (event) => {
    pointer.active = true;
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    domElement.setPointerCapture(event.pointerId);
  });

  domElement.addEventListener("pointermove", (event) => {
    if (!pointer.active) return;
    const dx = event.clientX - pointer.x;
    const dy = event.clientY - pointer.y;
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    spherical.theta -= dx * 0.006;
    spherical.phi = THREE.MathUtils.clamp(
      spherical.phi - dy * 0.006,
      controller.minPolarAngle,
      controller.maxPolarAngle
    );
  });

  domElement.addEventListener("pointerup", (event) => {
    pointer.active = false;
    domElement.releasePointerCapture(event.pointerId);
  });

  domElement.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      const zoom = event.deltaY > 0 ? 1.08 : 0.92;
      spherical.radius = THREE.MathUtils.clamp(
        spherical.radius * zoom,
        controller.minDistance,
        controller.maxDistance
      );
    },
    { passive: false }
  );

  syncFromCamera();
  return controller;
}

function buildChamber() {
  const b = bounds();
  const bar = 0.055;

  const plate = new THREE.Mesh(
    new THREE.BoxGeometry(CHAMBER.width + 0.22, 0.08, CHAMBER.depth + 0.22),
    new THREE.MeshStandardMaterial({ color: 0x141b20, roughness: 0.86, metalness: 0.14 })
  );
  plate.position.set(0, CHAMBER.floorY - 0.05, 0);
  plate.receiveShadow = true;
  chamberGroup.add(plate);

  const verticalGeo = new THREE.BoxGeometry(bar, CHAMBER.height + bar, bar);
  const xGeo = new THREE.BoxGeometry(CHAMBER.width + bar, bar, bar);
  const zGeo = new THREE.BoxGeometry(bar, bar, CHAMBER.depth + bar);

  for (const x of [b.minX, b.maxX]) {
    for (const z of [b.minZ, b.maxZ]) {
      const mesh = new THREE.Mesh(verticalGeo.clone(), frameMaterial.clone());
      mesh.position.set(x, b.minY + CHAMBER.height / 2, z);
      mesh.castShadow = true;
      chamberGroup.add(mesh);
    }
  }

  for (const y of [b.minY, b.maxY]) {
    for (const z of [b.minZ, b.maxZ]) {
      const mesh = new THREE.Mesh(xGeo.clone(), frameMaterial.clone());
      mesh.position.set(0, y, z);
      chamberGroup.add(mesh);
    }
    for (const x of [b.minX, b.maxX]) {
      const mesh = new THREE.Mesh(zGeo.clone(), frameMaterial.clone());
      mesh.position.set(x, y, 0);
      chamberGroup.add(mesh);
    }
  }

  const glassBox = new THREE.Mesh(new THREE.BoxGeometry(CHAMBER.width, CHAMBER.height, CHAMBER.depth), glassMaterial);
  glassBox.position.set(0, b.minY + CHAMBER.height / 2, 0);
  glassBox.renderOrder = 0;
  chamberGroup.add(glassBox);
}

function bounds() {
  return {
    minX: -CHAMBER.width / 2,
    maxX: CHAMBER.width / 2,
    minY: CHAMBER.floorY + 0.08,
    maxY: CHAMBER.floorY + CHAMBER.height,
    minZ: -CHAMBER.depth / 2,
    maxZ: CHAMBER.depth / 2,
  };
}

function thermalSigma(temperatureK) {
  return Math.sqrt((K_B * temperatureK) / N2_MOLECULE_MASS);
}

function speedStats(temperatureK) {
  return {
    mostProbable: Math.sqrt((2 * K_B * temperatureK) / N2_MOLECULE_MASS),
    mean: Math.sqrt((8 * K_B * temperatureK) / (Math.PI * N2_MOLECULE_MASS)),
    rms: Math.sqrt((3 * K_B * temperatureK) / N2_MOLECULE_MASS),
  };
}

function maxwellPDF(speed, temperatureK) {
  const m = N2_MOLECULE_MASS;
  const factor = 4 * Math.PI * Math.pow(m / (2 * Math.PI * K_B * temperatureK), 1.5);
  return factor * speed * speed * Math.exp((-m * speed * speed) / (2 * K_B * temperatureK));
}

function gaussianRandom() {
  let u = 0;
  let v = 0;
  while (u === 0) u = Math.random();
  while (v === 0) v = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

function sampleVelocityMS(temperatureK) {
  const sigma = thermalSigma(temperatureK);
  return new THREE.Vector3(
    gaussianRandom() * sigma,
    gaussianRandom() * sigma,
    gaussianRandom() * sigma
  );
}

function speedToWorldVelocity(velocityMS) {
  return velocityMS.clone().multiplyScalar(SIM_SPEED_SCALE);
}

function speedColor(speedMS) {
  const stats = speedStats(state.temperatureK);
  const t = THREE.MathUtils.clamp(speedMS / (stats.rms * 1.8), 0, 1);
  const color = new THREE.Color();
  if (t < 0.42) color.setHSL(0.58, 0.76, 0.58 + t * 0.18);
  else if (t < 0.78) color.setHSL(0.48 - (t - 0.42) * 0.25, 0.78, 0.66);
  else color.setHSL(0.09 - (t - 0.78) * 0.12, 0.82, 0.64);
  return color;
}

function shuffledLatticePoints() {
  const b = bounds();
  const spacing = MOLECULE_RADIUS * 3.25;
  const points = [];

  for (let x = b.minX + spacing; x <= b.maxX - spacing + 1e-6; x += spacing) {
    for (let y = b.minY + spacing; y <= b.maxY - spacing + 1e-6; y += spacing) {
      for (let z = b.minZ + spacing; z <= b.maxZ - spacing + 1e-6; z += spacing) {
        points.push(new THREE.Vector3(x, y, z));
      }
    }
  }

  for (let i = points.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [points[i], points[j]] = [points[j], points[i]];
  }

  return points;
}

function makeParticle(position) {
  const velocityMS = sampleVelocityMS(state.temperatureK);
  return {
    position,
    velocityMS,
    velocityWorld: speedToWorldVelocity(velocityMS),
    radius: MOLECULE_RADIUS,
  };
}

function resetSimulation({ keepPositions = false } = {}) {
  state.temperatureK = Number(ui.temperature.value);
  state.targetCount = clampCount(ui.moleculeCount.value);
  state.timeScale = Number(ui.timeScale.value);
  state.compareCurves = ui.compare.checked;
  state.collisionEvents = [];
  state.lastCollision = null;

  if (keepPositions && state.particles.length === state.targetCount) {
    for (const particle of state.particles) {
      particle.velocityMS = sampleVelocityMS(state.temperatureK);
      particle.velocityWorld = speedToWorldVelocity(particle.velocityMS);
    }
  } else {
    state.particles = [];
    const points = shuffledLatticePoints();
    const count = Math.min(state.targetCount, points.length, MAX_MOLECULES);
    for (let i = 0; i < count; i++) state.particles.push(makeParticle(points[i].clone()));
    if (count !== state.targetCount) {
      state.targetCount = count;
      ui.moleculeCount.value = `${count}`;
    }
  }

  updateRenderBuffers();
  updateReadouts();
  drawDistributionGraph();
}

function clampCount(value) {
  return THREE.MathUtils.clamp(Math.round(Number(value) || 0), 0, MAX_MOLECULES);
}

function applyUi() {
  const previousTemperature = state.temperatureK;
  const previousCount = state.targetCount;
  state.temperatureK = Number(ui.temperature.value);
  state.targetCount = clampCount(ui.moleculeCount.value);
  state.timeScale = Number(ui.timeScale.value);
  state.compareCurves = ui.compare.checked;

  if (state.targetCount !== previousCount) {
    resetSimulation();
  } else if (Math.abs(previousTemperature - state.temperatureK) > 1e-6) {
    resetSimulation({ keepPositions: true });
    ui.interaction.textContent = `${state.temperatureK.toFixed(0)} K broadens the distribution`;
  } else {
    updateReadouts();
    drawDistributionGraph();
  }
}

function setTemperatureFromButton(deltaK, label) {
  const next = THREE.MathUtils.clamp(
    state.temperatureK + deltaK,
    Number(ui.temperature.min),
    Number(ui.temperature.max)
  );
  ui.temperature.value = `${next}`;
  resetSimulation({ keepPositions: true });
  ui.interaction.textContent = `${label}: ${next.toFixed(0)} K`;
}

function updateParticles(dt) {
  const b = bounds();

  for (const particle of state.particles) {
    particle.position.addScaledVector(particle.velocityWorld, dt);

    if (particle.position.x - particle.radius < b.minX) {
      particle.position.x = b.minX + particle.radius;
      particle.velocityMS.x *= -1;
      particle.velocityWorld.x *= -1;
    } else if (particle.position.x + particle.radius > b.maxX) {
      particle.position.x = b.maxX - particle.radius;
      particle.velocityMS.x *= -1;
      particle.velocityWorld.x *= -1;
    }

    if (particle.position.y - particle.radius < b.minY) {
      particle.position.y = b.minY + particle.radius;
      particle.velocityMS.y *= -1;
      particle.velocityWorld.y *= -1;
    } else if (particle.position.y + particle.radius > b.maxY) {
      particle.position.y = b.maxY - particle.radius;
      particle.velocityMS.y *= -1;
      particle.velocityWorld.y *= -1;
    }

    if (particle.position.z - particle.radius < b.minZ) {
      particle.position.z = b.minZ + particle.radius;
      particle.velocityMS.z *= -1;
      particle.velocityWorld.z *= -1;
    } else if (particle.position.z + particle.radius > b.maxZ) {
      particle.position.z = b.maxZ - particle.radius;
      particle.velocityMS.z *= -1;
      particle.velocityWorld.z *= -1;
    }
  }
}

function solveParticleCollisions() {
  const cellSize = MOLECULE_RADIUS * 3.3;
  const grid = new Map();

  for (let i = 0; i < state.particles.length; i++) {
    const p = state.particles[i].position;
    const key = `${Math.floor(p.x / cellSize)}|${Math.floor(p.y / cellSize)}|${Math.floor(p.z / cellSize)}`;
    if (!grid.has(key)) grid.set(key, []);
    grid.get(key).push(i);
  }

  const offsets = [];
  for (let x = -1; x <= 1; x++) {
    for (let y = -1; y <= 1; y++) {
      for (let z = -1; z <= 1; z++) offsets.push([x, y, z]);
    }
  }

  const checked = new Set();
  for (const [key, indices] of grid) {
    const [cx, cy, cz] = key.split("|").map(Number);
    const candidates = [];
    for (const [dx, dy, dz] of offsets) {
      const arr = grid.get(`${cx + dx}|${cy + dy}|${cz + dz}`);
      if (arr) candidates.push(...arr);
    }

    for (const i of indices) {
      const a = state.particles[i];
      for (const j of candidates) {
        if (i >= j) continue;
        const pairKey = i * MAX_MOLECULES + j;
        if (checked.has(pairKey)) continue;
        checked.add(pairKey);

        const b = state.particles[j];
        tempVec.subVectors(b.position, a.position);
        const distSq = tempVec.lengthSq();
        const minDist = a.radius + b.radius;
        if (distSq <= 1e-8 || distSq > minDist * minDist) continue;

        const dist = Math.sqrt(distSq);
        const normal = tempVec.clone().multiplyScalar(1 / dist);
        const overlap = minDist - dist;
        a.position.addScaledVector(normal, -overlap * 0.5);
        b.position.addScaledVector(normal, overlap * 0.5);

        tempVec2.subVectors(b.velocityMS, a.velocityMS);
        const along = tempVec2.dot(normal);
        if (along > 0) continue;

        const impulse = -along;
        a.velocityMS.addScaledVector(normal, -impulse);
        b.velocityMS.addScaledVector(normal, impulse);
        a.velocityWorld.copy(speedToWorldVelocity(a.velocityMS));
        b.velocityWorld.copy(speedToWorldVelocity(b.velocityMS));
        recordCollision(a, b, normal, impulse);
      }
    }
  }
}

function recordCollision(a, b, normal, impulse) {
  const midpoint = a.position.clone().add(b.position).multiplyScalar(0.5);
  const event = {
    position: midpoint,
    normal: normal.clone(),
    impulse,
    age: 0,
    life: 0.38,
    speedA: a.velocityMS.length(),
    speedB: b.velocityMS.length(),
  };
  state.collisionEvents.push(event);
  if (state.collisionEvents.length > 36) state.collisionEvents.shift();
  state.lastCollision = event;
}

function updateCollisionEvents(dt) {
  for (const event of state.collisionEvents) event.age += dt;
  state.collisionEvents = state.collisionEvents.filter((event) => event.age < event.life);
}

function updateRenderBuffers() {
  for (let i = 0; i < MAX_MOLECULES; i++) {
    if (i < state.particles.length) {
      const particle = state.particles[i];
      const speedMS = particle.velocityMS.length();
      dummy.position.copy(particle.position);
      dummy.scale.setScalar(RENDER_RADIUS);
      dummy.rotation.set(0, 0, 0);
      dummy.updateMatrix();
      moleculeMesh.setMatrixAt(i, dummy.matrix);
      tempColor.copy(speedColor(speedMS));
      moleculeMesh.setColorAt(i, tempColor);
    } else {
      dummy.position.set(999, 999, 999);
      dummy.scale.setScalar(0);
      dummy.updateMatrix();
      moleculeMesh.setMatrixAt(i, dummy.matrix);
      moleculeMesh.setColorAt(i, new THREE.Color(0x000000));
    }
  }

  moleculeMesh.instanceMatrix.needsUpdate = true;
  if (moleculeMesh.instanceColor) moleculeMesh.instanceColor.needsUpdate = true;

  for (let i = 0; i < 36; i++) {
    if (i < state.collisionEvents.length) {
      const event = state.collisionEvents[i];
      const fade = THREE.MathUtils.clamp(1 - event.age / event.life, 0, 1);
      dummy.position.copy(event.position);
      dummy.scale.setScalar((0.018 + Math.min(0.05, event.impulse * 0.00008)) * fade);
      dummy.rotation.set(0, 0, 0);
      dummy.updateMatrix();
      collisionMesh.setMatrixAt(i, dummy.matrix);
    } else {
      dummy.position.set(999, 999, 999);
      dummy.scale.setScalar(0);
      dummy.updateMatrix();
      collisionMesh.setMatrixAt(i, dummy.matrix);
    }
  }
  collisionMesh.instanceMatrix.needsUpdate = true;
}

function drawDistributionGraph() {
  const w = graphCanvas.width;
  const h = graphCanvas.height;
  const padL = 46;
  const padR = 22;
  const padT = 24;
  const padB = 38;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  state.graphDisplayTemperatureK = THREE.MathUtils.lerp(
    state.graphDisplayTemperatureK,
    state.temperatureK,
    0.16
  );
  const stats = speedStats(state.graphDisplayTemperatureK);
  const compareMax = state.compareCurves ? speedStats(1600).rms * 2.2 : 0;
  const currentMax = Math.max(speedStats(state.temperatureK).rms, stats.rms) * 2.25;
  const maxSpeed = Math.ceil(Math.max(900, currentMax, compareMax) / 100) * 100;
  const binWidth = maxSpeed / HISTOGRAM_BINS;
  const bins = Array.from({ length: HISTOGRAM_BINS }, () => 0);

  for (const particle of state.particles) {
    const speed = particle.velocityMS.length();
    const index = Math.min(HISTOGRAM_BINS - 1, Math.floor(speed / binWidth));
    bins[index] += 1;
  }

  const targetDensity = bins.map((count) => count / Math.max(1, state.particles.length * binWidth));
  for (let i = 0; i < HISTOGRAM_BINS; i++) {
    state.graphDisplayBins[i] = THREE.MathUtils.lerp(state.graphDisplayBins[i] || 0, targetDensity[i], 0.2);
  }
  const samples = [];
  for (let i = 0; i <= 160; i++) {
    const v = (i / 160) * maxSpeed;
    samples.push({
      v,
      current: maxwellPDF(v, state.graphDisplayTemperatureK),
      cold: maxwellPDF(v, 180),
      hot: maxwellPDF(v, 1600),
    });
  }
  const maxY = Math.max(
    0.0001,
    ...state.graphDisplayBins,
    ...samples.map((s) => s.current),
    ...(state.compareCurves ? samples.flatMap((s) => [s.cold, s.hot]) : [])
  );

  graphCtx.clearRect(0, 0, w, h);
  const bg = graphCtx.createLinearGradient(0, 0, 0, h);
  bg.addColorStop(0, "#101a20");
  bg.addColorStop(1, "#0b1116");
  graphCtx.fillStyle = bg;
  graphCtx.fillRect(0, 0, w, h);

  const floor = [
    [padL, padT + plotH],
    [padL + 14, padT + plotH - 12],
    [padL + plotW + 14, padT + plotH - 12],
    [padL + plotW, padT + plotH],
  ];
  graphCtx.fillStyle = "rgba(255,255,255,0.035)";
  graphCtx.beginPath();
  graphCtx.moveTo(floor[0][0], floor[0][1]);
  for (let i = 1; i < floor.length; i++) graphCtx.lineTo(floor[i][0], floor[i][1]);
  graphCtx.closePath();
  graphCtx.fill();

  graphCtx.strokeStyle = "rgba(255,255,255,0.09)";
  graphCtx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const y = padT + (plotH / 4) * i;
    graphCtx.beginPath();
    graphCtx.moveTo(padL, y);
    graphCtx.lineTo(padL + plotW + 12, y - 10);
    graphCtx.stroke();
  }

  const barW = plotW / HISTOGRAM_BINS - 3;
  for (let i = 0; i < HISTOGRAM_BINS; i++) {
    const x = padL + (i / HISTOGRAM_BINS) * plotW;
    const barH = (state.graphDisplayBins[i] / maxY) * plotH;
    draw3DBar(x + 1, padT + plotH - barH, barW, barH, i / HISTOGRAM_BINS);
  }

  if (state.compareCurves) {
    drawCurve(samples, "cold", "#72c3ff", maxSpeed, maxY, padL, padT, plotW, plotH);
    drawCurve(samples, "hot", "#f0a35e", maxSpeed, maxY, padL, padT, plotW, plotH);
  }
  drawCurve(samples, "current", "#f3f7f8", maxSpeed, maxY, padL, padT, plotW, plotH);

  drawSpeedMarker(stats.mostProbable, "vp", "#ffcc66", maxSpeed, padL, padT, plotW, plotH);
  drawSpeedMarker(stats.mean, "mean", "#2fd4b7", maxSpeed, padL, padT, plotW, plotH);
  drawSpeedMarker(stats.rms, "rms", "#ff7d66", maxSpeed, padL, padT, plotW, plotH);

  graphCtx.strokeStyle = "rgba(255,255,255,0.26)";
  graphCtx.beginPath();
  graphCtx.moveTo(padL, padT);
  graphCtx.lineTo(padL, padT + plotH);
  graphCtx.lineTo(w - padR, padT + plotH);
  graphCtx.stroke();

  graphCtx.fillStyle = "#a9b7bd";
  graphCtx.font = "11px Segoe UI, sans-serif";
  graphCtx.fillText("molecules", 7, padT + 12);
  graphCtx.fillText("speed (m/s)", w - 84, h - 9);
  graphCtx.fillText("0", padL - 4, h - 13);
  graphCtx.fillText(`${maxSpeed}`, w - padR - 38, h - 13);
  ui.graphRange.textContent = `0-${maxSpeed} m/s`;
}

function draw3DBar(x, y, width, height, t) {
  if (height < 0.4) return;
  const depthX = 6;
  const depthY = -5;
  const cold = new THREE.Color(0x2fd4b7);
  const warm = new THREE.Color(0xffcc66);
  const hot = new THREE.Color(0xff7d66);
  const color = t < 0.62 ? cold.lerp(warm, t / 0.62) : warm.lerp(hot, (t - 0.62) / 0.38);
  const front = `rgba(${Math.round(color.r * 255)}, ${Math.round(color.g * 255)}, ${Math.round(color.b * 255)}, 0.56)`;
  const side = `rgba(${Math.round(color.r * 190)}, ${Math.round(color.g * 190)}, ${Math.round(color.b * 190)}, 0.42)`;
  const top = `rgba(${Math.round(Math.min(255, color.r * 255 + 42))}, ${Math.round(Math.min(255, color.g * 255 + 42))}, ${Math.round(Math.min(255, color.b * 255 + 42))}, 0.7)`;

  graphCtx.fillStyle = front;
  graphCtx.fillRect(x, y, width, height);
  graphCtx.fillStyle = side;
  graphCtx.beginPath();
  graphCtx.moveTo(x + width, y);
  graphCtx.lineTo(x + width + depthX, y + depthY);
  graphCtx.lineTo(x + width + depthX, y + height + depthY);
  graphCtx.lineTo(x + width, y + height);
  graphCtx.closePath();
  graphCtx.fill();
  graphCtx.fillStyle = top;
  graphCtx.beginPath();
  graphCtx.moveTo(x, y);
  graphCtx.lineTo(x + depthX, y + depthY);
  graphCtx.lineTo(x + width + depthX, y + depthY);
  graphCtx.lineTo(x + width, y);
  graphCtx.closePath();
  graphCtx.fill();
}

function drawCurve(samples, key, color, maxSpeed, maxY, padL, padT, plotW, plotH) {
  graphCtx.strokeStyle = color;
  graphCtx.lineWidth = key === "current" ? 2.4 : 1.5;
  graphCtx.globalAlpha = key === "current" ? 1 : 0.72;
  graphCtx.beginPath();
  samples.forEach((sample, index) => {
    const x = padL + (sample.v / maxSpeed) * plotW;
    const y = padT + plotH - (sample[key] / maxY) * plotH;
    if (index === 0) graphCtx.moveTo(x, y);
    else graphCtx.lineTo(x, y);
  });
  graphCtx.stroke();
  graphCtx.globalAlpha = 1;
}

function drawSpeedMarker(speed, label, color, maxSpeed, padL, padT, plotW, plotH) {
  const x = padL + THREE.MathUtils.clamp(speed / maxSpeed, 0, 1) * plotW;
  graphCtx.strokeStyle = color;
  graphCtx.lineWidth = 1;
  graphCtx.setLineDash([4, 4]);
  graphCtx.beginPath();
  graphCtx.moveTo(x, padT);
  graphCtx.lineTo(x, padT + plotH);
  graphCtx.stroke();
  graphCtx.setLineDash([]);
  graphCtx.fillStyle = color;
  graphCtx.font = "11px Segoe UI, sans-serif";
  graphCtx.fillText(label, x + 4, padT + 12);
}

function createCloseupScene() {
  const renderer2 = new THREE.WebGLRenderer({ canvas: closeupCanvas, antialias: true, alpha: true });
  renderer2.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer2.outputColorSpace = THREE.SRGBColorSpace;

  const scene2 = new THREE.Scene();
  const camera2 = new THREE.PerspectiveCamera(38, 1, 0.1, 20);
  camera2.position.set(0, 1.05, 4.0);
  camera2.lookAt(0, 0, 0);
  scene2.add(new THREE.AmbientLight(0xd8eef4, 0.88));
  const light = new THREE.DirectionalLight(0xffffff, 2.1);
  light.position.set(3, 4, 4);
  scene2.add(light);

  const floor = new THREE.Mesh(
    new THREE.BoxGeometry(3.2, 0.025, 1.18),
    new THREE.MeshStandardMaterial({ color: 0x141d23, roughness: 0.86 })
  );
  floor.position.y = -0.42;
  scene2.add(floor);

  const materialA = new THREE.MeshStandardMaterial({ color: 0x72c3ff, roughness: 0.2, metalness: 0 });
  const materialB = new THREE.MeshStandardMaterial({ color: 0xf0a35e, roughness: 0.2, metalness: 0 });
  const sphereA = new THREE.Mesh(new THREE.IcosahedronGeometry(0.25, 3), materialA);
  const sphereB = new THREE.Mesh(new THREE.IcosahedronGeometry(0.25, 3), materialB);
  scene2.add(sphereA, sphereB);

  const arrowA = new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 0.55, 0x72c3ff, 0.12, 0.06);
  const arrowB = new THREE.ArrowHelper(new THREE.Vector3(-1, 0, 0), new THREE.Vector3(), 0.55, 0xf0a35e, 0.12, 0.06);
  scene2.add(arrowA, arrowB);

  return { renderer: renderer2, scene: scene2, camera: camera2, sphereA, sphereB, arrowA, arrowB };
}

function updateCloseup(time) {
  const event = state.lastCollision;
  const phase = event ? ((time * 0.001) % 1.8) / 1.8 : ((time * 0.001) % 2.2) / 2.2;
  const approaching = phase < 0.5;
  const t = approaching ? phase / 0.5 : (phase - 0.5) / 0.5;
  const distance = approaching ? THREE.MathUtils.lerp(1.1, 0.52, t) : THREE.MathUtils.lerp(0.52, 1.08, t);
  const yBob = Math.sin(time * 0.003) * 0.025;

  closeup.sphereA.position.set(-distance / 2, yBob, 0);
  closeup.sphereB.position.set(distance / 2, -yBob, 0);
  closeup.sphereA.rotation.y += 0.018;
  closeup.sphereB.rotation.y -= 0.016;

  const dirA = approaching ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(-1, 0, 0);
  const dirB = approaching ? new THREE.Vector3(-1, 0, 0) : new THREE.Vector3(1, 0, 0);
  const arrowLength = event ? THREE.MathUtils.clamp(0.35 + event.impulse * 0.00055, 0.38, 0.82) : 0.45;
  closeup.arrowA.position.copy(closeup.sphereA.position);
  closeup.arrowB.position.copy(closeup.sphereB.position);
  closeup.arrowA.setDirection(dirA);
  closeup.arrowB.setDirection(dirB);
  closeup.arrowA.setLength(arrowLength, 0.12, 0.06);
  closeup.arrowB.setLength(arrowLength, 0.12, 0.06);

  if (event) {
    ui.collisionLabel.textContent = `${Math.round(event.speedA)} and ${Math.round(event.speedB)} m/s`;
  } else {
    ui.collisionLabel.textContent = "waiting";
  }

  closeup.renderer.render(closeup.scene, closeup.camera);
}

function resize() {
  const rect = viewport.getBoundingClientRect();
  camera.aspect = rect.width / Math.max(1, rect.height);
  camera.updateProjectionMatrix();
  renderer.setSize(rect.width, rect.height, false);

  const closeRect = closeupCanvas.getBoundingClientRect();
  closeup.camera.aspect = closeRect.width / Math.max(1, closeRect.height);
  closeup.camera.updateProjectionMatrix();
  closeup.renderer.setSize(closeRect.width, closeRect.height, false);
}

function setCameraMode(mode) {
  if (mode === "front") {
    camera.position.set(0.001, 1.85, 4.6);
    controls.target.set(0, 1, 0);
  } else if (mode === "top") {
    camera.position.set(0.001, 6.4, 0.001);
    controls.target.set(0, 1, 0);
  } else {
    camera.position.set(5.2, 3.8, 6.2);
    controls.target.set(0, 1.05, 0);
  }
  controls.syncFromCamera();
  controls.update();
}

function updateReadouts() {
  const stats = speedStats(state.temperatureK);
  ui.temperatureOut.textContent = `${state.temperatureK.toFixed(0)} K`;
  ui.temperatureMetric.textContent = `${state.temperatureK.toFixed(0)} K`;
  ui.moleculeCountOut.textContent = `${state.particles.length}`;
  ui.timeOut.textContent = `${state.timeScale.toFixed(2)}x`;
  ui.count.textContent = `${state.particles.length} molecules`;
  ui.mostProbable.textContent = `${Math.round(stats.mostProbable)} m/s`;
  ui.meanSpeed.textContent = `${Math.round(stats.mean)} m/s`;
  ui.rmsSpeed.textContent = `${Math.round(stats.rms)} m/s`;
}

function setExplanation(index) {
  state.explanationIndex = (index + explanationSteps.length) % explanationSteps.length;
  const step = explanationSteps[state.explanationIndex];
  ui.explainStep.textContent = `Step ${state.explanationIndex + 1} of ${explanationSteps.length}`;
  ui.explainTitle.textContent = step.title;
  ui.explainText.textContent = step.text;
}

function bindUi() {
  ui.pause.addEventListener("click", () => {
    state.paused = !state.paused;
    ui.pause.textContent = state.paused ? ">" : "||";
  });

  ui.temperature.addEventListener("input", applyUi);
  ui.moleculeCount.addEventListener("input", applyUi);
  ui.timeScale.addEventListener("input", applyUi);
  ui.compare.addEventListener("change", applyUi);
  ui.viewMode.addEventListener("change", (event) => setCameraMode(event.target.value));

  bindButtonAction(ui.heat, () => setTemperatureFromButton(260, "heated gas"));
  bindButtonAction(ui.cool, () => setTemperatureFromButton(-180, "cooled gas"));
  bindButtonAction(ui.reset, () => {
    resetSimulation();
    ui.interaction.textContent = "molecules reset";
  });
  bindButtonAction(ui.resample, () => {
    resetSimulation({ keepPositions: true });
    ui.interaction.textContent = "new Maxwell-Boltzmann sample";
  });
  bindButtonAction(ui.explainNext, () => setExplanation(state.explanationIndex + 1));
  bindButtonAction(ui.explainClose, () => {
    document.querySelector(".explain-bar")?.classList.add("is-hidden");
  });
}

function bindButtonAction(button, action) {
  let lastFire = 0;
  let suppressClickUntil = 0;
  const fire = (event) => {
    event.preventDefault();
    const now = performance.now();
    if (now - lastFire < 360) return;
    lastFire = now;
    button.classList.add("active");
    window.setTimeout(() => button.classList.remove("active"), 180);
    action();
  };
  button.addEventListener("pointerdown", (event) => {
    suppressClickUntil = performance.now() + 650;
    fire(event);
  });
  button.addEventListener("click", (event) => {
    if (performance.now() < suppressClickUntil) {
      event.preventDefault();
      return;
    }
    fire(event);
  });
}

function animate(time) {
  requestAnimationFrame(animate);
  const rawDt = Math.min(0.028, (time - state.lastTime) / 1000 || 0.016);
  state.lastTime = time;
  const dt = state.paused ? 0 : rawDt * state.timeScale;

  controls.update();

  if (dt > 0) {
    updateParticles(dt);
    solveParticleCollisions();
    updateCollisionEvents(dt);
    updateRenderBuffers();
    drawDistributionGraph();

    state.frameTimes.push(rawDt);
    if (state.frameTimes.length > 30) state.frameTimes.shift();
    const avg = state.frameTimes.reduce((a, b) => a + b, 0) / state.frameTimes.length;
    ui.fps.textContent = `${Math.round(1 / avg)} fps`;
  }

  updateCloseup(time);
  renderer.render(scene, camera);
}

window.addEventListener("resize", resize);
bindUi();
setExplanation(0);
resetSimulation();
ui.viewMode.value = "front";
setCameraMode("front");
resize();
drawDistributionGraph();
requestAnimationFrame(animate);
