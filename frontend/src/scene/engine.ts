import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { Level } from "@/lib/types";
import { type Counts, MAX_COINS } from "./counts";

export const LEVELS: Level[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

/** Riskier events orbit closer to the shield, on larger coins. `flat` is how closely a group keeps to the ring plane. */
const ORBIT: Record<Level, { near: number; far: number; size: number; speed: number; flat: number }> = {
  LOW: { near: 3.3, far: 4.9, size: 0.1, speed: 0.07, flat: 0.16 },
  MEDIUM: { near: 2.75, far: 3.2, size: 0.17, speed: 0.13, flat: 0.3 },
  HIGH: { near: 2.35, far: 2.6, size: 0.2, speed: 0.18, flat: 0.4 },
  CRITICAL: { near: 1.95, far: 2.2, size: 0.24, speed: 0.24, flat: 0.45 },
};
const COLOR: Record<Level, string> = { LOW: "--scene-low", MEDIUM: "--warning", HIGH: "--high", CRITICAL: "--critical" };
const TETHERS = 12;

interface Coin { angle: number; radius: number; lift: number; speed: number; spin: number; born: number }
interface Group { mesh: THREE.InstancedMesh; coins: Coin[]; material: THREE.MeshStandardMaterial }

/** Small seeded generator, so the same data always draws the same arrangement. */
function random(seed: number) {
  return () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const easeOut = (t: number) => 1 - (1 - t) ** 4;

function shieldShape(scale: number) {
  const s = new THREE.Shape();
  const p = (x: number, y: number): [number, number] => [x * scale, y * scale];
  s.moveTo(...p(0, 1.3));
  s.lineTo(...p(1.1, 0.85));
  s.lineTo(...p(1.1, 0.03));
  s.bezierCurveTo(...p(1.1, -0.62), ...p(0.65, -1.07), ...p(0, -1.27));
  s.bezierCurveTo(...p(-0.65, -1.07), ...p(-1.1, -0.62), ...p(-1.1, 0.03));
  s.lineTo(...p(-1.1, 0.85));
  s.closePath();
  return s;
}

function glowTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d")!;
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, "rgba(255,255,255,0.9)"); r.addColorStop(0.35, "rgba(255,255,255,0.28)"); r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}

/** The shield with one coin per event in orbit. Plain three.js; React only passes in counts, focus and theme changes. */
export class ShieldScene {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(32, 1, 0.1, 60);
  private world = new THREE.Group();
  private ring = new THREE.Group();
  private shield = new THREE.Group();
  private groups = {} as Record<Level, Group>;
  private tethers: THREE.LineSegments;
  private plate: THREE.MeshPhysicalMaterial;
  private rim: THREE.MeshStandardMaterial;
  private bars: THREE.MeshStandardMaterial;
  private glow: THREE.Sprite;
  private cyan = new THREE.PointLight(0xffffff, 60);
  private indigo = new THREE.PointLight(0xffffff, 70);
  private observers: { disconnect(): void }[] = [];
  private abort = new AbortController();
  private frame = 0;
  private last = 0;
  private time = 0;
  private visible = true;
  private frozen: boolean;
  private slow = { frames: 0, total: 0, stage: 0 };
  private pointer = { x: 0, y: 0 };
  private look = { x: 0, y: 0 };
  private yaw = 0;
  private drag: number | null = null;
  private focus: Level | null = null;
  private rand = random(7);
  private first = true;
  private coinScale = 1;
  private dummy = new THREE.Object3D();

  constructor(private host: HTMLElement, reducedMotion: boolean) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    this.frozen = reducedMotion;
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    host.appendChild(this.renderer.domElement);
    this.renderer.domElement.style.display = "block";

    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const room = new RoomEnvironment();
    this.scene.environment = pmrem.fromScene(room, 0.04).texture;
    room.dispose();
    pmrem.dispose();

    this.plate = new THREE.MeshPhysicalMaterial({ metalness: 0.92, roughness: 0.3, clearcoat: 1, clearcoatRoughness: 0.18 });
    this.rim = new THREE.MeshStandardMaterial({ metalness: 1, roughness: 0.16 });
    this.bars = new THREE.MeshStandardMaterial({ metalness: 0.2, roughness: 0.35, emissiveIntensity: 1.1 });
    const extrude = (shape: THREE.Shape, depth: number, bevel: number) => {
      const g = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 5, curveSegments: 28 });
      g.translate(0, 0, -depth / 2);
      return g;
    };
    const frame = shieldShape(1.06);
    frame.holes.push(shieldShape(0.88));
    this.shield.add(new THREE.Mesh(extrude(shieldShape(0.95), 0.16, 0.05), this.plate), new THREE.Mesh(extrude(frame, 0.34, 0.045), this.rim));
    // The three bars of the logo, on both faces so the mark reads from behind too.
    for (const side of [1, -1]) {
      ([[-0.42, 0.36], [0, 0.86], [0.42, 0.58]] as const).forEach(([x, h]) => {
        const bar = new THREE.Mesh(new THREE.CapsuleGeometry(0.095, h, 6, 16), this.bars);
        bar.position.set(x * side, -0.42 + h / 2, 0.17 * side);
        this.shield.add(bar);
      });
    }

    this.glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), transparent: true, depthWrite: false }));
    this.glow.scale.setScalar(7.5);
    this.glow.position.z = -1.6;

    // A coin in profile: recessed face, raised rim, rounded edge.
    const profile = [[0, 0.09], [0.7, 0.09], [0.76, 0.15], [0.94, 0.15], [1, 0.09]].map(([x, y]) => new THREE.Vector2(x, y));
    const geometry = new THREE.LatheGeometry([...profile, ...profile.map((v) => new THREE.Vector2(v.x, -v.y)).reverse()].reverse(), 28);
    for (const level of LEVELS) {
      const material = new THREE.MeshStandardMaterial({ metalness: 0.65, roughness: 0.3, transparent: true });
      const mesh = new THREE.InstancedMesh(geometry, material, MAX_COINS);
      mesh.count = 0;
      mesh.frustumCulled = false;
      this.groups[level] = { mesh, material, coins: [] };
      this.ring.add(mesh);
    }
    const lines = new THREE.BufferGeometry();
    lines.setAttribute("position", new THREE.BufferAttribute(new Float32Array(TETHERS * 6), 3));
    lines.setDrawRange(0, 0);
    this.tethers = new THREE.LineSegments(lines, new THREE.LineBasicMaterial({ transparent: true, opacity: 0.55 }));
    this.tethers.frustumCulled = false;
    this.ring.add(this.tethers);

    this.cyan.position.set(-4, 3, 4);
    this.indigo.position.set(5, -2, 2.5);
    this.ring.rotation.set(0.32, 0, -0.2);
    this.world.add(this.shield, this.ring, this.glow);
    this.scene.add(this.world, this.cyan, this.indigo);
    this.camera.position.set(0, 0.5, 14);
    this.camera.lookAt(0, 0, 0);

    this.applyTheme();
    this.listen();
    this.resize();
    this.start();
  }

  private listen() {
    const { signal } = this.abort;
    const el = this.renderer.domElement;
    el.style.touchAction = "pan-y";
    addEventListener("pointermove", (e) => {
      this.pointer = { x: (e.clientX / innerWidth) * 2 - 1, y: (e.clientY / innerHeight) * 2 - 1 };
      if (this.drag !== null) {
        this.yaw += (e.clientX - this.drag) * 0.008;
        this.drag = e.clientX;
        if (this.frozen) this.draw();
      }
    }, { signal, passive: true });
    el.addEventListener("pointerdown", (e) => { this.drag = e.clientX; el.style.cursor = "grabbing"; }, { signal });
    for (const type of ["pointerup", "pointercancel"]) addEventListener(type, () => { this.drag = null; el.style.cursor = "grab"; }, { signal });
    el.style.cursor = "grab";
    el.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.stop(); }, { signal });
    el.addEventListener("webglcontextrestored", () => this.start(), { signal });
    document.addEventListener("visibilitychange", () => this.start(), { signal });
    const size = new ResizeObserver(() => this.resize());
    size.observe(this.host);
    const seen = new IntersectionObserver(([e]) => { this.visible = !!e?.isIntersecting; this.start(); });
    seen.observe(this.host);
    this.observers.push(size, seen);
  }

  private resize() {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    // Keep the whole ring in frame on narrow panels.
    this.camera.position.z = Math.max(10.6, 17.5 / Math.max(this.camera.aspect, 0.72));
    this.camera.updateProjectionMatrix();
    this.draw();
  }

  /** Colours come from the CSS tokens, so the scene follows the light and dark themes. */
  applyTheme() {
    const css = getComputedStyle(document.documentElement);
    const color = (name: string) => new THREE.Color(css.getPropertyValue(name).trim());
    const light = document.documentElement.dataset.theme === "light";
    for (const l of LEVELS) {
      const c = color(COLOR[l]);
      this.groups[l].material.color.copy(c);
      this.groups[l].material.emissive.copy(c);
      this.groups[l].material.emissiveIntensity = l === "LOW" ? 0.12 : 0.55;
    }
    this.plate.color.copy(color("--scene-plate"));
    this.rim.color.copy(color("--scene-rim"));
    this.bars.color.copy(color("--scene-bars"));
    this.bars.emissive.copy(color("--scene-bars"));
    this.cyan.color.copy(color("--scene-key"));
    this.indigo.color.copy(color("--indigo"));
    this.glow.material.color.copy(color("--scene-key"));
    this.glow.material.opacity = light ? 0.2 : 0.3;
    (this.tethers.material as THREE.LineBasicMaterial).color.copy(color("--critical"));
    this.renderer.toneMappingExposure = light ? 1.15 : 1;
    this.scene.environmentIntensity = light ? 1 : 0.7;
    this.draw();
  }

  setFocus(level: Level | null) {
    this.focus = level;
    if (this.frozen) this.draw();
  }

  /** Adds or removes coins to match the counts. New ones fly in from outside the ring. */
  setCounts(counts: Counts) {
    const total = LEVELS.reduce((n, l) => n + counts[l], 0);
    this.coinScale = total < 40 ? 1.6 : 1; // a short simulation has only a handful of events
    const scale = Math.min(1, MAX_COINS / Math.max(1, total));
    for (const level of LEVELS) {
      const { coins, mesh } = this.groups[level];
      const o = ORBIT[level];
      const want = Math.min(MAX_COINS, counts[level] ? Math.max(1, Math.round(counts[level] * scale)) : 0);
      coins.length = Math.min(coins.length, want);
      while (coins.length < want) {
        const i = coins.length;
        coins.push({
          angle: this.rand() * Math.PI * 2, radius: o.near + this.rand() * (o.far - o.near), lift: (this.rand() - 0.5) * 2 * o.flat,
          speed: o.speed * (0.8 + this.rand() * 0.4), spin: this.rand() * Math.PI, born: this.time + (this.first ? (i / want) * 0.9 : (i % 8) * 0.05),
        });
      }
      mesh.count = want;
    }
    if (total) this.first = false;
    this.draw();
  }

  private place() {
    const lines = this.tethers.geometry.getAttribute("position") as THREE.BufferAttribute;
    let tether = 0;
    for (const level of LEVELS) {
      const { coins, mesh, material } = this.groups[level];
      const size = ORBIT[level].size * this.coinScale;
      material.opacity += ((this.focus && this.focus !== level ? 0.12 : 1) - material.opacity) * (this.frozen ? 1 : 0.15);
      coins.forEach((c, i) => {
        const t = this.frozen ? 1 : Math.min(1, Math.max(0, (this.time - c.born) / 1.6));
        const arrive = easeOut(t);
        const r = c.radius + (1 - arrive) * 7;
        const a = c.angle + this.time * c.speed - (1 - arrive) * 1.4;
        this.dummy.position.set(Math.cos(a) * r, c.lift * r * 0.5, Math.sin(a) * r);
        this.dummy.rotation.set(this.time * 0.5 + c.spin, a, c.spin);
        this.dummy.scale.setScalar(Math.max(0.0001, size * Math.min(1, t * 4)));
        this.dummy.updateMatrix();
        mesh.setMatrixAt(i, this.dummy.matrix);
        if (level === "CRITICAL" && t === 1 && tether < TETHERS) {
          const { x, y, z } = this.dummy.position;
          lines.setXYZ(tether * 2, x, y, z);
          lines.setXYZ(tether * 2 + 1, x * 0.3, y * 0.3, z * 0.3);
          tether++;
        }
      });
      mesh.instanceMatrix.needsUpdate = true;
    }
    lines.needsUpdate = true;
    this.tethers.geometry.setDrawRange(0, tether * 2);
    this.look.x += (this.pointer.x - this.look.x) * 0.05;
    this.look.y += (this.pointer.y - this.look.y) * 0.05;
    const look = this.frozen ? { x: 0, y: 0 } : this.look;
    this.shield.rotation.y = this.yaw + (this.frozen ? -0.35 : Math.sin(this.time * 0.45) * 0.38 + look.x * 0.3);
    this.shield.rotation.x = look.y * 0.14;
    this.shield.position.y = this.frozen ? 0 : Math.sin(this.time * 0.8) * 0.06;
    this.ring.rotation.y = this.yaw * 0.6;
    this.world.rotation.x = 0.1 + look.y * 0.07;
  }

  private draw() {
    this.place();
    this.renderer.render(this.scene, this.camera);
  }

  private start() {
    cancelAnimationFrame(this.frame);
    this.last = 0;
    if (!this.visible || document.hidden || this.abort.signal.aborted) return;
    if (this.frozen) return this.draw();
    const loop = (now: number) => {
      const dt = this.last ? (now - this.last) / 1000 : 0;
      this.last = now;
      this.time += Math.min(dt, 0.1);
      this.draw();
      this.adapt(dt);
      if (!this.frozen) this.frame = requestAnimationFrame(loop);
    };
    this.frame = requestAnimationFrame(loop);
  }
  private stop() { cancelAnimationFrame(this.frame); }

  /** On machines without usable graphics hardware: first lower the resolution, then settle for a still picture. */
  private adapt(dt: number) {
    if (!dt || this.slow.stage > 1) return;
    this.slow.frames++;
    this.slow.total += dt;
    if (this.slow.frames < 12) return;
    if (this.slow.total / this.slow.frames > 0.055) {
      this.slow.stage++;
      this.renderer.setPixelRatio(1);
      if (this.slow.stage > 1) { this.frozen = true; this.draw(); }
    }
    this.slow.frames = this.slow.total = 0;
  }

  dispose() {
    this.abort.abort();
    this.stop();
    this.observers.forEach((o) => o.disconnect());
    this.scene.traverse((o) => {
      const m = o as THREE.Mesh;
      m.geometry?.dispose();
      const mat = m.material as THREE.Material & { map?: THREE.Texture } | undefined;
      mat?.map?.dispose();
      mat?.dispose();
    });
    this.scene.environment?.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }
}
