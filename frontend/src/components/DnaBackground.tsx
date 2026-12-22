import React, { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, StyleSheet, View } from "react-native";
import { GLView, type ExpoWebGLRenderingContext } from "expo-gl";
import * as THREE from "three";
import { colors } from "@/src/theme/tokens";

// A real 3D particle scene behind a screen, drawn on the GPU with three.js
// through expo-gl (the same engine as the website's background).
//
// DNA double helices, RNA single strands and microscopes are clouds of soft
// round particles. Each turns in true 3D under a perspective camera, floats
// slowly, and sits at its own depth, so near ones are larger and sharper and far
// ones smaller and fainter. A light haze of particles fills the space between.

const NAVY = new THREE.Color("#14263b");
const TEAL = new THREE.Color("#0f8b8d");
const AMBER = new THREE.Color("#b9741a");

type Cloud = { pos: number[]; col: number[]; size: number[] };

function seeded(seed: number) {
  let s = seed;
  return () => { s = (s * 16807) % 2147483647; return (s - 1) / 2147483646; };
}

function cloud(): Cloud { return { pos: [], col: [], size: [] }; }
function put(c: Cloud, x: number, y: number, z: number, color: THREE.Color, size: number) {
  c.pos.push(x, y, z); c.col.push(color.r, color.g, color.b); c.size.push(size);
}

/** A DNA double helix (or an RNA single strand) along Y, about `length` long. */
function helix(seed: number, length: number, double: boolean): Cloud {
  const rnd = seeded(seed);
  const c = cloud();
  const R = 0.9, pitch = 2.4, tube = 0.13, groove = Math.PI * 0.78;
  const strands = double ? [0, groove] : [0];
  for (let y = -length / 2; y <= length / 2; y += 0.018) {
    const a = (2 * Math.PI * y) / pitch;
    for (const off of strands) {
      for (let k = 0; k < 3; k++) {
        const ring = rnd() * Math.PI * 2, rr = tube * Math.sqrt(rnd());
        const ang = a + off;
        const x = R * Math.cos(ang) + rr * Math.cos(ring);
        const z = R * Math.sin(ang) + rr * Math.sin(ring);
        put(c, x, y + (rnd() - 0.5) * 0.02, z, rnd() < 0.1 ? TEAL : NAVY, 0.07 + rnd() * 0.03);
      }
    }
  }
  for (let y = -length / 2 + 0.05; y <= length / 2; y += pitch / 10.5) {        // base pairs (10.5 per turn)
    const a = (2 * Math.PI * y) / pitch;
    const ax = R * Math.cos(a), az = R * Math.sin(a);
    const bx = double ? R * Math.cos(a + groove) : R * 0.12 * Math.cos(a);
    const bz = double ? R * Math.sin(a + groove) : R * 0.12 * Math.sin(a);
    const end = double ? 0.94 : 0.75;
    for (let s = 0.06; s <= end; s += 0.035) {
      put(c, ax + (bx - ax) * s, y + (rnd() - 0.5) * 0.03, az + (bz - az) * s,
        double ? (s < 0.5 ? TEAL : AMBER) : (rnd() < 0.5 ? TEAL : AMBER), 0.06 + rnd() * 0.02);
    }
  }
  return c;
}

/** A microscope built from 3D parts, about 6 units tall, centred on 0. */
function microscope(seed: number): Cloud {
  const rnd = seeded(seed);
  const c = cloud();
  const S = 0.06;                                   // drawing units -> scene units
  const add = (x: number, y: number, z: number, color = NAVY) =>
    put(c, (x - 50) * S, -(y - 50) * S, z * S, color, 0.06 + rnd() * 0.03);

  const box = (x0: number, y0: number, w: number, h: number, d: number, n: number, accent?: THREE.Color) => {
    for (let i = 0; i < n; i++) {
      const face = Math.floor(rnd() * 3);
      let x = x0 + rnd() * w, y = y0 + rnd() * h, z = (rnd() - 0.5) * d;
      if (face === 0) z = (rnd() < 0.5 ? -0.5 : 0.5) * d;
      if (face === 1) y = y0 + (rnd() < 0.5 ? 0 : h);
      if (face === 2) x = x0 + (rnd() < 0.5 ? 0 : w);
      add(x, y, z, accent && rnd() < 0.35 ? accent : NAVY);
    }
  };
  const cylinder = (x0: number, y0: number, dx: number, dy: number, len: number, r: number, n: number, color = NAVY) => {
    const l = Math.hypot(dx, dy), ux = dx / l, uy = dy / l, px = -uy, py = ux;
    for (let i = 0; i < n; i++) {
      const t = rnd(), th = rnd() * Math.PI * 2;
      add(x0 + ux * len * t + px * r * Math.cos(th), y0 + uy * len * t + py * r * Math.cos(th), r * Math.sin(th), color);
    }
  };
  const disc = (cx: number, cy: number, zc: number, r: number, n: number, color = NAVY) => {
    for (let i = 0; i < n; i++) {
      const th = rnd() * Math.PI * 2, rr = r * Math.sqrt(rnd());
      add(cx + rr * Math.cos(th) * 0.35, cy + rr * Math.sin(th), zc + rr * Math.cos(th), color);
    }
  };

  box(16, 84, 62, 9, 34, 900);                                    // heavy base
  for (let i = 0; i < 900; i++) {                                 // curved arm, a thick tube
    const t = rnd(), ang = Math.PI * (0.05 + 0.85 * t), th = rnd() * Math.PI * 2;
    add(28 + 16 * Math.sin(ang) + 4 * Math.cos(th), 84 - 54 * t, 4 * Math.sin(th));
  }
  box(36, 60, 40, 3.5, 30, 650, TEAL);                            // stage
  disc(56, 60, 0, 3, 80, AMBER);                                  // slide
  cylinder(64, 50, -0.48, -1, 44, 5.2, 1100);                     // body tube
  cylinder(43.5, 6, -0.48, -1, 9, 4.2, 300, TEAL);                // eyepiece
  cylinder(64, 50, 0.18, 1, 7, 3.2, 200, AMBER);                  // objective lens
  cylinder(60, 50, -0.1, 1, 6, 2.4, 140);                         // second objective
  disc(64, 50, 0, 7, 260);                                        // turret
  disc(38, 44, 5, 5.5, 220, TEAL);                                // coarse focus knob
  disc(38, 44, 7, 3, 90, AMBER);                                  // fine focus knob
  return c;
}

const VERTEX = `
  attribute float size;
  attribute vec3 color;
  uniform float uScale;
  varying vec3 vColor;
  varying float vFade;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mv;
    gl_PointSize = max(1.0, size * uScale / -mv.z);
    vColor = color;
    vFade = clamp(1.25 - (-mv.z - 22.0) / 18.0, 0.25, 1.0);   // far particles fade
  }`;
const FRAGMENT = `
  uniform float uOpacity;
  varying vec3 vColor;
  varying float vFade;
  void main() {
    vec2 p = gl_PointCoord - 0.5;
    float d = length(p);
    if (d > 0.5) discard;
    float a = smoothstep(0.5, 0.15, d) * vFade * uOpacity;
    gl_FragColor = vec4(vColor, a);
  }`;

function toPoints(c: Cloud, material: THREE.ShaderMaterial) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(c.pos, 3));
  g.setAttribute("color", new THREE.Float32BufferAttribute(c.col, 3));
  g.setAttribute("size", new THREE.Float32BufferAttribute(c.size, 1));
  return new THREE.Points(g, material);
}

type Actor = { obj: THREE.Points; spin: number; base: THREE.Vector3; phase: number; wobble: number };

export function DnaBackground({ opacity = 0.62 }: { opacity?: number }) {
  const frame = useRef<number | null>(null);
  const [still, setStill] = useState<boolean | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    AccessibilityInfo.isReduceMotionEnabled().then((r) => { if (alive) setStill(r); }).catch(() => alive && setStill(false));
    return () => { alive = false; if (frame.current != null) cancelAnimationFrame(frame.current); };
  }, []);

  if (failed || still === null) return null;

  const onContextCreate = (gl: ExpoWebGLRenderingContext) => {
    try {
      const W = gl.drawingBufferWidth, H = gl.drawingBufferHeight;
      const canvas = { width: W, height: H, clientWidth: W, clientHeight: H, style: {},
        addEventListener: () => {}, removeEventListener: () => {}, getContext: () => gl } as any;
      const renderer = new THREE.WebGLRenderer({ canvas, context: gl as any, antialias: true, alpha: false });
      renderer.setPixelRatio(1);
      renderer.setSize(W, H, false);
      renderer.setClearColor(new THREE.Color(colors.background), 1);

      const fov = 42;
      const camera = new THREE.PerspectiveCamera(fov, W / H, 0.1, 100);
      camera.position.set(0, 0, 30);
      const scene = new THREE.Scene();
      const material = new THREE.ShaderMaterial({
        vertexShader: VERTEX, fragmentShader: FRAGMENT, transparent: true, depthWrite: false,
        uniforms: { uScale: { value: H / (2 * Math.tan(((fov / 2) * Math.PI) / 180)) }, uOpacity: { value: opacity } },
      });

      // Spread the pictures over the whole visible area, each at its own depth.
      const halfH = Math.tan(((fov / 2) * Math.PI) / 180) * 30, halfW = halfH * (W / H);
      const rnd = seeded(97);
      const kinds = ["dna", "scope", "rna", "dna", "scope", "dna", "rna", "dna", "scope", "dna", "rna", "dna"];
      const cols = 3, rows = Math.ceil(kinds.length / cols);
      const actors: Actor[] = kinds.map((kind, i) => {
        const c = kind === "scope" ? microscope(11 + i) : helix(5 + i * 7, kind === "dna" ? 6 + rnd() * 2 : 5, kind === "dna");
        const obj = toPoints(c, material);
        const col = i % cols, row = Math.floor(i / cols);
        const z = -10 + rnd() * 14;
        const scaleAtZ = (30 - z) / 30;                // keep them on screen at their depth
        const x = (((col + 0.5) / cols) * 2 - 1) * halfW * scaleAtZ * 1.05 + (rnd() - 0.5) * halfW * 0.25;
        const y = -(((row + 0.5) / rows) * 2 - 1) * halfH * scaleAtZ * 0.98 + (rnd() - 0.5) * halfH * 0.12;
        obj.position.set(x, y, z);
        obj.rotation.z = (rnd() - 0.5) * 1.6;           // lean each one differently
        obj.rotation.x = (rnd() - 0.5) * 0.6;
        const s = kind === "scope" ? 0.9 + rnd() * 0.3 : 0.85 + rnd() * 0.35;
        obj.scale.setScalar(s);
        scene.add(obj);
        return { obj, spin: (kind === "scope" ? 0.25 : 0.45) * (rnd() < 0.5 ? -1 : 1) * (0.7 + rnd() * 0.6),
          base: new THREE.Vector3(x, y, z), phase: rnd() * Math.PI * 2, wobble: 0.15 + rnd() * 0.2 };
      });

      // a light haze of particles through the whole space
      const haze = cloud();
      for (let i = 0; i < 2200; i++) {
        put(haze, (rnd() - 0.5) * halfW * 2.6, (rnd() - 0.5) * halfH * 2.4, -14 + rnd() * 20,
          rnd() < 0.25 ? TEAL : NAVY, 0.04 + rnd() * 0.05);
      }
      const hazePoints = toPoints(haze, material);
      scene.add(hazePoints);

      const clock = new THREE.Clock();
      const draw = () => {
        const t = clock.getElapsedTime();
        if (!still) {
          for (const a of actors) {
            a.obj.rotation.y = t * a.spin;                                         // true 3D turn
            a.obj.position.y = a.base.y + Math.sin(t * 0.5 + a.phase) * a.wobble;  // slow float
            a.obj.position.x = a.base.x + Math.cos(t * 0.35 + a.phase) * a.wobble * 0.5;
          }
          hazePoints.rotation.y = t * 0.02;
        }
        renderer.render(scene, camera);
        gl.endFrameEXP();
        if (!still) frame.current = requestAnimationFrame(draw);
      };
      draw();
    } catch {
      setFailed(true);
    }
  };

  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      <GLView style={StyleSheet.absoluteFill} onContextCreate={onContextCreate} />
    </View>
  );
}
