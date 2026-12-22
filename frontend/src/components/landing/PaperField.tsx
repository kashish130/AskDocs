"use client";

// The landing page's WebGL scene: a library of paper sheets floating in the dark.
// Scroll gathers the scattered pages into an orbit ("indexing"), then pulls the
// handful of *cited* pages forward with their highlighted lines glowing amber.
// One draw call: every sheet is an instance of the same quad, transformed in the shader.

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { sceneStore } from "@/lib/sceneStore";

const vertexShader = /* glsl */ `
  uniform float uTime;
  uniform float uProgress;
  uniform float uMotion;
  uniform vec2 uMouse;

  attribute vec3 aScatter;
  attribute vec3 aOrbit;
  attribute vec3 aFront;
  attribute vec3 aRot;
  attribute float aSeed;
  attribute float aCited;

  varying vec2 vUv;
  varying float vSeed;
  varying float vCite;
  varying float vNear;
  varying float vDepth;

  mat3 rotation(vec3 r) {
    float cx = cos(r.x), sx = sin(r.x);
    float cy = cos(r.y), sy = sin(r.y);
    float cz = cos(r.z), sz = sin(r.z);
    mat3 rx = mat3(1.0, 0.0, 0.0, 0.0, cx, sx, 0.0, -sx, cx);
    mat3 ry = mat3(cy, 0.0, -sy, 0.0, 1.0, 0.0, sy, 0.0, cy);
    mat3 rz = mat3(cz, sz, 0.0, -sz, cz, 0.0, 0.0, 0.0, 1.0);
    return rz * ry * rx;
  }

  void main() {
    vUv = uv;
    vSeed = aSeed;
    float t = uTime * uMotion;

    // 1. scattered -> orbit ("your documents are being indexed")
    float gather = smoothstep(0.0, 0.55, uProgress);
    vec3 base = mix(aScatter, aOrbit, gather);
    float swirl = t * 0.05 * (0.5 + aSeed) + gather * 0.6;
    base.xz = mat2(cos(swirl), -sin(swirl), sin(swirl), cos(swirl)) * base.xz;

    // 2. cited pages leave the orbit and come to the reader
    float cite = smoothstep(0.42, 0.95, uProgress) * aCited;
    base = mix(base, aFront, cite);
    base.y += sin(t * 0.6 + aSeed * 6.2831) * 0.07;

    vec3 rot = mix(aRot, vec3(0.0, (aSeed - 0.5) * 0.5, (aSeed - 0.5) * 0.18), cite);
    rot += vec3(sin(t * 0.3 + aSeed * 10.0) * 0.12, cos(t * 0.23 + aSeed * 4.0) * 0.16, 0.0);
    vec3 pos = rotation(rot) * position + base;

    vec4 world = modelMatrix * vec4(pos, 1.0);

    // 3. pages near the cursor part and warm up, as if your question brushes past them
    vec2 d = world.xy - uMouse;
    float near = exp(-dot(d, d) * 0.9) * (1.0 - cite);
    world.xy += normalize(d + 1e-4) * near * 0.45;
    world.z += near * 0.6;

    vCite = cite;
    vNear = near;
    vec4 mv = viewMatrix * world;
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }
`;

const fragmentShader = /* glsl */ `
  uniform vec3 uPaper;
  uniform vec3 uInk;
  uniform vec3 uAmber;

  varying vec2 vUv;
  varying float vSeed;
  varying float vCite;
  varying float vNear;
  varying float vDepth;

  float hash(float n) { return fract(sin(n) * 43758.5453123); }

  void main() {
    vec2 uv = vUv;
    float rows = 24.0;
    float row = floor(uv.y * rows);

    // text block margins, ragged line endings, a heading bar near the top
    float inside = step(0.12, uv.x) * step(uv.x, 0.88) * step(0.1, uv.y) * step(uv.y, 0.8);
    float lineLen = 0.35 + 0.53 * hash(row + vSeed * 91.0);
    float line = step(fract(uv.y * rows), 0.34) * step(uv.x, 0.12 + lineLen * 0.76) * inside;
    float heading = step(0.12, uv.x) * step(uv.x, 0.12 + 0.3 + 0.2 * hash(vSeed * 13.0))
                  * step(0.86, uv.y) * step(uv.y, 0.905);

    // far away, lines melt into grey instead of shimmering
    float detail = 1.0 - smoothstep(5.0, 11.0, vDepth);

    vec3 col = uPaper;
    col = mix(col, uInk, (line * 0.24 + heading * 0.62) * detail);

    // cited pages: some lines are highlighted, like marked evidence
    float marked = line * step(0.58, hash(row * 3.1 + vSeed * 17.0)) * vCite;
    col = mix(col, uAmber, marked * 0.9);
    col = mix(col, col * vec3(1.0, 0.9, 0.78) + uAmber * 0.1, vNear * 0.8);

    // deckled edge shading
    float e = min(min(uv.x, 1.0 - uv.x), min(uv.y, 1.0 - uv.y));
    col *= mix(0.72, 1.0, smoothstep(0.0, 0.035, e));

    // depth fog into the ink background; cited pages stay lit
    float fog = smoothstep(2.5, 15.0, vDepth);
    float light = max(mix(0.86, 0.05, fog), vCite * 0.97);
    light = max(light, vNear * 0.9);
    gl_FragColor = vec4(mix(uInk, col, light), 1.0);
  }
`;

const CITED = 7;

function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function buildGeometry(count: number): THREE.InstancedBufferGeometry {
  const rand = mulberry32(1903);
  const plane = new THREE.PlaneGeometry(0.42, 0.594); // A-series paper proportions
  const geo = new THREE.InstancedBufferGeometry();
  geo.index = plane.index;
  geo.setAttribute("position", plane.getAttribute("position"));
  geo.setAttribute("uv", plane.getAttribute("uv"));
  geo.instanceCount = count;

  const scatter = new Float32Array(count * 3);
  const orbit = new Float32Array(count * 3);
  const front = new Float32Array(count * 3);
  const rot = new Float32Array(count * 3);
  const seed = new Float32Array(count);
  const cited = new Float32Array(count);

  for (let i = 0; i < count; i++) {
    const r = 2.5 + rand() * 7;
    const a = rand() * Math.PI * 2;
    scatter.set([Math.cos(a) * r * 1.4, (rand() - 0.5) * 7, -Math.abs(Math.sin(a) * r) - 0.5 + rand() * 3], i * 3);

    const ring = 3.1 + rand() * 2.6;
    const b = rand() * Math.PI * 2;
    orbit.set([Math.cos(b) * ring, (rand() - 0.5) * 2.2, Math.sin(b) * ring - 3], i * 3);

    rot.set([(rand() - 0.5) * 2.4, (rand() - 0.5) * 3.2, (rand() - 0.5) * 1.6], i * 3);
    seed[i] = rand();
  }

  // The cited pages: spaced across the reading plane, in front of everything.
  for (let c = 0; c < CITED; c++) {
    const i = Math.floor((c + 0.5) * (count / CITED));
    cited[i] = 1;
    const x = (c - (CITED - 1) / 2) * 0.95;
    front.set([x, Math.sin(c * 1.7) * 0.45 - 0.35, 2.2 + Math.cos(c * 2.3) * 0.35], i * 3);
  }

  geo.setAttribute("aScatter", new THREE.InstancedBufferAttribute(scatter, 3));
  geo.setAttribute("aOrbit", new THREE.InstancedBufferAttribute(orbit, 3));
  geo.setAttribute("aFront", new THREE.InstancedBufferAttribute(front, 3));
  geo.setAttribute("aRot", new THREE.InstancedBufferAttribute(rot, 3));
  geo.setAttribute("aSeed", new THREE.InstancedBufferAttribute(seed, 1));
  geo.setAttribute("aCited", new THREE.InstancedBufferAttribute(cited, 1));
  plane.dispose();
  return geo;
}

function Sheets({ count, still }: { count: number; still: boolean }) {
  const geometry = useMemo(() => buildGeometry(count), [count]);
  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader,
        fragmentShader,
        side: THREE.DoubleSide,
        uniforms: {
          uTime: { value: 0 },
          uProgress: { value: 0 },
          uMotion: { value: 1 },
          uMouse: { value: new THREE.Vector2(99, 99) },
          uPaper: { value: new THREE.Color("#ede8df") },
          uInk: { value: new THREE.Color("#0b0b0c") },
          uAmber: { value: new THREE.Color("#ff9f1c") },
        },
      }),
    [],
  );

  useEffect(
    () => () => {
      geometry.dispose();
      material.dispose();
    },
    [geometry, material],
  );

  const mesh = useRef<THREE.Mesh>(null);
  const mouse = useRef(new THREE.Vector2(99, 99));
  const invalidate = useThree((s) => s.invalidate);

  // Reduced motion: no continuous animation, just redraw when the page scrolls.
  useEffect(() => {
    if (!still) return;
    const redraw = () => invalidate();
    window.addEventListener("scroll", redraw, { passive: true });
    invalidate();
    return () => window.removeEventListener("scroll", redraw);
  }, [still, invalidate]);

  useFrame((state, delta) => {
    const sheets = mesh.current;
    if (!sheets) return;
    const { camera, viewport } = state;
    const u = (sheets.material as THREE.ShaderMaterial).uniforms;
    u.uMotion.value = still ? 0 : 1;
    u.uTime.value += delta;
    if (still) {
      u.uProgress.value = sceneStore.progress;
      camera.position.set(0, 0, 8 - sceneStore.progress * 1.4);
      camera.lookAt(0, 0, 0);
      return;
    }
    // damp toward the targets: smooth, never jumpy, whatever the scroll speed
    u.uProgress.value = THREE.MathUtils.damp(u.uProgress.value, sceneStore.progress, 3.2, delta);
    const tx = (sceneStore.pointer.x * viewport.width) / 2;
    const ty = (sceneStore.pointer.y * viewport.height) / 2;
    mouse.current.x = THREE.MathUtils.damp(mouse.current.x, tx, 6, delta);
    mouse.current.y = THREE.MathUtils.damp(mouse.current.y, ty, 6, delta);
    (u.uMouse.value as THREE.Vector2).copy(mouse.current);

    // a slow dolly in as you scroll, and a little parallax from the pointer
    const p = u.uProgress.value;
    camera.position.x = THREE.MathUtils.damp(camera.position.x, sceneStore.pointer.x * 0.35, 2, delta);
    camera.position.y = THREE.MathUtils.damp(camera.position.y, sceneStore.pointer.y * 0.2, 2, delta);
    camera.position.z = 8 - p * 1.4;
    camera.lookAt(0, 0, 0);
  });

  return <mesh ref={mesh} geometry={geometry} material={material} frustumCulled={false} />;
}

export default function PaperField({ count, still }: { count: number; still: boolean }) {
  return (
    <Canvas
      aria-hidden
      dpr={[1, 1.75]}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
      camera={{ position: [0, 0, 8], fov: 40, near: 0.1, far: 40 }}
      frameloop={still ? "demand" : "always"}
    >
      <Sheets count={count} still={still} />
    </Canvas>
  );
}
