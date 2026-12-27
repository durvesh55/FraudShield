import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { Level } from "@/lib/types";
import { LEVELS, type Skyline, type Tower } from "./towers";

const COLOR: Record<Level, string> = { LOW: "--scene-low", MEDIUM: "--warning", HIGH: "--high", CRITICAL: "--critical" };
const TALLEST = 7;
const SHORTEST = 0.45; // so a single event is still visible in a busy period
const DEPTH = 2; // rows are further apart than columns, so front rows do not hide the ones behind
const SWEEP = 9; // seconds for the scan line to cross
const MAX_BEAMS = 24;

export interface Hover { x: number; y: number; title: string; detail: string }
interface Block { tower: Tower; key: string; level: Level; x: number; z: number; from: number; height: number; tint: number }

const easeOut = (t: number) => 1 - (1 - t) ** 4;
const clamp = (t: number) => Math.min(1, Math.max(0, t));

/** A box standing on the ground, darker towards its foot so towers read as solid. */
function towerGeometry() {
  const g = new THREE.BoxGeometry(0.76, 1, 1.1);
  g.translate(0, 0.5, 0);
  const y = g.getAttribute("position");
  const shade = new Float32Array(y.count * 3);
  for (let i = 0; i < y.count; i++) shade.fill(y.getY(i) > 0.5 ? 1 : 0.62, i * 3, i * 3 + 3);
  g.setAttribute("color", new THREE.BufferAttribute(shade, 3));
  return g;
}

/** White that fades out upwards, or to both sides. */
function fade(sideways: boolean) {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d")!;
  const r = sideways ? g.createLinearGradient(0, 0, 64, 0) : g.createLinearGradient(0, 64, 0, 0);
  r.addColorStop(0, sideways ? "rgba(255,255,255,0)" : "rgba(255,255,255,0.9)");
  if (sideways) r.addColorStop(0.85, "rgba(255,255,255,0.6)");
  r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r;
  g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

function textSprite(text: string) {
  const c = document.createElement("canvas");
  c.width = 192; c.height = 64;
  const g = c.getContext("2d")!;
  g.font = `600 38px ${getComputedStyle(document.body).fontFamily}`;
  g.fillStyle = "#fff"; g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(text, 96, 34);
  const map = new THREE.CanvasTexture(c);
  map.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map, transparent: true, opacity: 0.85, depthWrite: false, toneMapped: false }));
  s.scale.set(3.3, 1.1, 1);
  return s;
}

/** Activity as a city: one tower per place on the grid. Plain three.js; React only passes in data, focus and theme changes. */
export class SkylineScene {
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(26, 1, 0.1, 200);
  private world = new THREE.Group();
  private labels = new THREE.Group();
  private towers: THREE.InstancedMesh | null = null;
  private tiles: THREE.InstancedMesh | null = null;
  private box = towerGeometry();
  private paint = new THREE.MeshStandardMaterial({ metalness: 0.15, roughness: 0.32, vertexColors: true });
  private ground = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.13, depthWrite: false });
  private tile = new THREE.PlaneGeometry(0.84, 1.5).rotateX(-Math.PI / 2);
  private scan: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  private beams: THREE.InstancedMesh<THREE.CylinderGeometry, THREE.MeshBasicMaterial>;
  private sun = new THREE.DirectionalLight(0xffffff, 2.4);
  private colors = {} as Record<Level | "tall" | "dim", THREE.Color>;
  private data: Skyline = { towers: [], cols: 0, rows: 0, full: 1, colLabels: [], rowLabels: [] };
  private blocks: Block[] = [];
  private born = new Map<string, number>();
  private observers: { disconnect(): void }[] = [];
  private abort = new AbortController();
  private frame = 0;
  private last = 0;
  private time = 0;
  private visible = true;
  private frozen: boolean;
  private slow = { frames: 0, total: 0, stage: 0 };
  private yaw = 0;
  private drag: number | null = null;
  private focus: Level | null = null;
  private dimming = 0;
  private hovered: string | null = null;
  private ray = new THREE.Raycaster();
  private dummy = new THREE.Object3D();
  private shade = new THREE.Color();

  constructor(private host: HTMLElement, reducedMotion: boolean, private onHover: (h: Hover | null) => void) {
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

    const clear = { transparent: true, depthWrite: false, side: THREE.DoubleSide, toneMapped: false } as const;
    this.scan = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ ...clear, map: fade(true), opacity: 0.4 }));
    this.scan.rotation.x = -Math.PI / 2;
    this.beams = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.2, 0.2, 1, 16, 1, true).translate(0, 0.5, 0), new THREE.MeshBasicMaterial({ ...clear, map: fade(false) }), MAX_BEAMS);
    this.beams.count = 0;
    this.beams.frustumCulled = false;
    this.sun.position.set(-6, 12, 9);
    this.world.add(this.scan, this.beams, this.labels);
    this.scene.add(this.world, this.sun);

    this.applyTheme();
    this.listen();
    this.resize();
    this.start();
  }

  private listen() {
    const { signal } = this.abort;
    const el = this.renderer.domElement;
    el.style.touchAction = "pan-y";
    el.style.cursor = "grab";
    addEventListener("pointermove", (e) => {
      if (this.drag === null) return;
      this.yaw = Math.min(0.7, Math.max(-0.7, this.yaw + (e.clientX - this.drag) * 0.005));
      this.drag = e.clientX;
      if (this.frozen) this.draw();
    }, { signal, passive: true });
    el.addEventListener("pointerdown", (e) => { this.drag = e.clientX; this.point(null); el.style.cursor = "grabbing"; }, { signal });
    el.addEventListener("pointermove", (e) => { if (this.drag === null) this.point(e); }, { signal, passive: true });
    el.addEventListener("pointerleave", () => this.point(null), { signal });
    for (const type of ["pointerup", "pointercancel"]) addEventListener(type, () => { this.drag = null; el.style.cursor = "grab"; }, { signal });
    el.addEventListener("webglcontextlost", (e) => { e.preventDefault(); this.stop(); }, { signal });
    el.addEventListener("webglcontextrestored", () => this.start(), { signal });
    document.addEventListener("visibilitychange", () => this.start(), { signal });
    const size = new ResizeObserver(() => this.resize());
    size.observe(this.host);
    const seen = new IntersectionObserver(([e]) => { this.visible = !!e?.isIntersecting; this.start(); });
    seen.observe(this.host);
    this.observers.push(size, seen);
  }

  /** Shows what the tower under the pointer stands for. */
  private point(e: PointerEvent | null) {
    let block: Block | undefined;
    if (e && this.towers) {
      const r = this.renderer.domElement.getBoundingClientRect();
      this.ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), this.camera);
      this.towers.computeBoundingSphere();
      const id = this.ray.intersectObject(this.towers)[0]?.instanceId;
      if (id !== undefined) block = this.blocks[id];
      if (block) {
        const x = e.clientX - r.left;
        this.onHover({ x: Math.min(r.width - 115, Math.max(115, x)), y: Math.max(72, e.clientY - r.top), title: block.tower.title, detail: block.tower.detail });
      }
    }
    if (!block && this.hovered) this.onHover(null);
    this.hovered = block?.key ?? null;
    if (this.frozen) this.draw();
  }

  private resize() {
    const { clientWidth: w, clientHeight: h } = this.host;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.frameCity();
    this.draw();
  }

  /** Moves the camera back until every corner of the city fits, whatever the panel's shape. */
  private frameCity() {
    const x = this.data.cols / 2 + (this.data.rowLabels.length ? 1.6 : 0.4);
    const z = (this.data.rows * DEPTH) / 2 + (this.data.colLabels.length ? 1.2 : 0.4);
    const tan = Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2));
    const target = new THREE.Vector3(0, TALLEST * (this.data.rows > 1 ? 0.22 : 0.42), 0);
    const back = new THREE.Vector3(0, 0.62, 1).normalize();
    this.camera.position.copy(target).add(back);
    this.camera.lookAt(target);
    const toCamera = this.camera.quaternion.clone().invert();
    const turn = new THREE.Euler(0, this.baseYaw(), 0);
    let distance = 1;
    for (const cx of [-x, x]) for (const cz of [-z, z]) for (const cy of [0, TALLEST]) {
      const p = new THREE.Vector3(cx, cy, cz).applyEuler(turn).sub(target).applyQuaternion(toCamera);
      distance = Math.max(distance, p.z + Math.abs(p.y) / tan, p.z + Math.abs(p.x) / (tan * this.camera.aspect));
    }
    this.camera.position.copy(target).addScaledVector(back, distance * 1.03);
    this.camera.updateProjectionMatrix();
  }
  private baseYaw() { return this.data.rows > 1 ? -0.5 : -0.2; }

  /** Colours come from the CSS tokens, so the scene follows the light and dark themes. */
  applyTheme() {
    const css = getComputedStyle(document.documentElement);
    const color = (name: string) => new THREE.Color(css.getPropertyValue(name).trim());
    for (const l of LEVELS) this.colors[l] = color(COLOR[l]).multiplyScalar(l === "LOW" ? 1 : 1.5);
    this.colors.tall = color("--scene-bars");
    this.colors.dim = color("--scene-dim");
    this.scan.material.color.copy(color("--scene-key"));
    this.beams.material.color.copy(color("--scene-beam"));
    this.draw();
  }

  setFocus(level: Level | null) {
    if (level) this.focus = level;
    this.dimming = level ? 1 : 0;
    if (this.frozen) this.draw();
  }

  /** Towers that are new rise from the ground; the ones already there stay put. */
  setSkyline(data: Skyline) {
    const reshaped = data.cols !== this.data.cols || data.rows !== this.data.rows;
    this.data = data;
    const at = (col: number, row: number): [number, number] => [col - (data.cols - 1) / 2, (row - (data.rows - 1) / 2) * DEPTH];
    this.blocks = [];
    const born = new Map<string, number>();
    for (const tower of data.towers) {
      const [x, z] = at(tower.col, tower.row);
      const key = `${tower.col}/${tower.row}`;
      const total = tower.parts.reduce((n, p) => n + p.size, 0);
      born.set(key, this.born.get(key) ?? this.time + (this.born.size ? 0 : tower.col * 0.045 + tower.row * 0.03));
      let from = 0;
      for (const { level, size } of tower.parts) {
        const height = Math.max(SHORTEST, (size / data.full) * TALLEST);
        this.blocks.push({ tower, key, level, x, z, from, height, tint: clamp(total / data.full) });
        from += height;
      }
    }
    this.born = born;
    if (!this.towers || this.towers.instanceMatrix.count < this.blocks.length) {
      if (this.towers) { this.world.remove(this.towers); this.towers.dispose(); }
      this.towers = new THREE.InstancedMesh(this.box, this.paint, Math.max(64, this.blocks.length * 2));
      this.towers.frustumCulled = false;
      this.world.add(this.towers);
    }
    this.towers.count = this.blocks.length;
    if (reshaped) {
      if (this.tiles) { this.world.remove(this.tiles); this.tiles.dispose(); }
      this.tiles = new THREE.InstancedMesh(this.tile, this.ground, data.cols * data.rows);
      for (let i = 0; i < data.cols * data.rows; i++) {
        const [x, z] = at(i % data.cols, Math.floor(i / data.cols));
        this.tiles.setMatrixAt(i, new THREE.Matrix4().makeTranslation(x, 0, z));
      }
      this.world.add(this.tiles);
      this.clearLabels();
      data.rowLabels.forEach((text, row) => { const [x, z] = at(-1.9, row); const s = textSprite(text); s.position.set(x, 0.1, z); this.labels.add(s); });
      data.colLabels.forEach(({ at: col, text }) => { const [x, z] = at(col, data.rows); const s = textSprite(text); s.position.set(x, 0, z); this.labels.add(s); });
      this.scan.scale.set(3, data.rows * DEPTH, 1);
      this.frameCity();
    }
    this.draw();
  }

  private clearLabels() {
    for (const s of this.labels.children as THREE.Sprite[]) { s.material.map?.dispose(); s.material.dispose(); }
    this.labels.clear();
  }

  private place() {
    const { cols } = this.data;
    const sweep = this.frozen ? -99 : ((this.time / SWEEP) % 1) * (cols + 8) - cols / 2 - 4;
    this.scan.visible = !this.frozen && cols > 0;
    this.scan.position.set(sweep - 1.3, 0.02, 0);
    this.scan.material.opacity = 0.4 * clamp((cols / 2 + 1.5 - Math.abs(sweep - 1.3)) / 2);
    let beam = 0;
    this.blocks.forEach((b, i) => {
      const grow = this.frozen ? 1 : easeOut(clamp((this.time - (this.born.get(b.key) ?? 0)) / 1.1));
      this.dummy.position.set(b.x, b.from * grow, b.z);
      this.dummy.scale.set(1, Math.max(0.001, b.height * grow), 1);
      this.dummy.updateMatrix();
      this.towers!.setMatrixAt(i, this.dummy.matrix);
      this.shade.copy(this.colors[b.level]);
      if (b.level === "LOW") this.shade.lerp(this.colors.tall, b.tint);
      if (this.dimming && this.focus !== b.level) this.shade.lerp(this.colors.dim, 0.85);
      const lit = Math.max(0, 1 - Math.abs(b.x - sweep) / 1.4) * 0.7 + (this.hovered === b.key ? 0.5 : 0);
      this.towers!.setColorAt(i, this.shade.multiplyScalar(1 + lit));
      if (b.level === "CRITICAL" && beam < MAX_BEAMS && (!this.dimming || this.focus === "CRITICAL")) {
        const pulse = this.frozen ? 1 : 0.85 + Math.sin(this.time * 2.2 + b.x) * 0.15;
        this.dummy.position.y = (b.from + b.height) * grow;
        this.dummy.scale.set(pulse, Math.max(0.001, 2.4 * grow * pulse), pulse);
        this.dummy.updateMatrix();
        this.beams.setMatrixAt(beam++, this.dummy.matrix);
      }
    });
    this.beams.count = beam;
    this.beams.instanceMatrix.needsUpdate = true;
    if (this.towers) {
      this.towers.instanceMatrix.needsUpdate = true;
      if (this.towers.instanceColor) this.towers.instanceColor.needsUpdate = true;
    }
    this.world.rotation.y = this.baseYaw() + this.yaw + (this.frozen ? 0 : Math.sin(this.time * 0.25) * 0.05);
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
    this.clearLabels();
    this.towers?.dispose();
    this.tiles?.dispose();
    this.beams.dispose();
    for (const m of [this.scan, this.beams]) { m.geometry.dispose(); m.material.map?.dispose(); m.material.dispose(); }
    for (const x of [this.box, this.tile, this.paint, this.ground]) x.dispose();
    this.scene.environment?.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove();
  }
}
