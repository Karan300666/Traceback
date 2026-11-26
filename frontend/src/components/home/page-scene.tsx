/* eslint-disable react-hooks/immutability */
"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type ReactNode, type RefObject } from "react";
import * as THREE from "three";

import type { SceneState } from "@/components/home/scene-state";
import { mulberry32 } from "@/lib/random";

type Kind = "email" | "page" | "ticket";

interface CardData {
  kind: Kind;
  title: string;
  start: THREE.Vector3;
  rotation: THREE.Euler;
  orbitAngle: number;
  seed: number;
}

interface Colors {
  card: string;
  border: string;
  text: string;
  muted: string;
  accent: string;
  core: string;
  wire: string;
}

const COLORS: Record<"light" | "dark", Colors> = {
  dark: { card: "#18181b", border: "#3f3f46", text: "#f4f4f5", muted: "#a1a1aa", accent: "#a78bfa", core: "#a78bfa", wire: "#71717a" },
  light: { card: "#fbfaf7", border: "#d9d5cc", text: "#18181b", muted: "#6b6a70", accent: "#8b6cf6", core: "#a78bfa", wire: "#a8a29e" },
};

const KINDS: Kind[] = ["email", "page", "ticket"];
const KIND_LABEL: Record<Kind, string> = { email: "Email", page: "Page", ticket: "Ticket" };
const TITLES: Record<Kind, string[]> = {
  email: ["Deadline moved", "Kickoff notes", "Re: launch plan", "Vendor update"],
  page: ["Project X goals", "Q3 roadmap", "Meeting notes", "Launch checklist"],
  ticket: ["PX-142 Blocked", "PX-118 In review", "PX-131 Done", "PX-150 To do"],
};

const CARD_W = 1.6;
const CARD_H = 1;
const TEX_W = 640;
const TEX_H = 400;
const ORB_RADIUS = 2.1;
const ORB_ANGLES = [0, (Math.PI * 2) / 3, (Math.PI * 4) / 3];

const clamp01 = (value: number) => Math.min(1, Math.max(0, value));
const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
const easeInCubic = (t: number) => t * t * t;

function setOpacity(object: THREE.Mesh | THREE.LineSegments, value: number) {
  (object.material as THREE.Material).opacity = value;
}

function buildCards(count: number): CardData[] {
  const random = mulberry32(42);
  return Array.from({ length: count }, (_, index) => {
    const kind = KINDS[index % KINDS.length];
    let x = (random() * 2 - 1) * 7;
    const y = (random() * 2 - 1) * 3.6;
    if (Math.abs(x) < 2.6 && Math.abs(y) < 1.6) x += Math.sign(x || 1) * 3;
    return {
      kind,
      title: TITLES[kind][Math.floor(index / KINDS.length) % TITLES[kind].length],
      start: new THREE.Vector3(x, y, -1 - random() * 5),
      rotation: new THREE.Euler((random() - 0.5) * 1.2, (random() - 0.5) * 1.6, (random() - 0.5) * 0.8),
      orbitAngle: (index / count) * Math.PI * 2,
      seed: random() * 10,
    };
  });
}

function drawIcon(ctx: CanvasRenderingContext2D, kind: Kind, x: number, y: number, s: number, color: string) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 5;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.beginPath();
  if (kind === "email") {
    ctx.roundRect(x, y + s * 0.18, s, s * 0.64, 8);
    ctx.moveTo(x + 4, y + s * 0.22);
    ctx.lineTo(x + s / 2, y + s * 0.55);
    ctx.lineTo(x + s - 4, y + s * 0.22);
  } else if (kind === "page") {
    ctx.roundRect(x + s * 0.15, y, s * 0.7, s, 8);
    for (const row of [0.3, 0.5, 0.7]) {
      ctx.moveTo(x + s * 0.3, y + s * row);
      ctx.lineTo(x + s * 0.7, y + s * row);
    }
  } else {
    ctx.arc(x + s / 2, y + s / 2, s * 0.42, 0, Math.PI * 2);
    ctx.moveTo(x + s * 0.32, y + s * 0.52);
    ctx.lineTo(x + s * 0.45, y + s * 0.64);
    ctx.lineTo(x + s * 0.68, y + s * 0.38);
  }
  ctx.stroke();
  ctx.restore();
}

function drawCard(ctx: CanvasRenderingContext2D, card: CardData, c: Colors, family: string) {
  ctx.clearRect(0, 0, TEX_W, TEX_H);
  ctx.beginPath();
  ctx.roundRect(4, 4, TEX_W - 8, TEX_H - 8, 40);
  ctx.fillStyle = c.card;
  ctx.fill();
  ctx.lineWidth = 4;
  ctx.strokeStyle = c.border;
  ctx.stroke();

  drawIcon(ctx, card.kind, 52, 48, 64, c.accent);
  ctx.textBaseline = "middle";
  ctx.fillStyle = c.muted;
  ctx.font = `500 30px ${family}`;
  ctx.fillText(KIND_LABEL[card.kind], 140, 80);
  ctx.fillStyle = c.text;
  ctx.font = `600 46px ${family}`;
  ctx.fillText(card.title, 52, 196, TEX_W - 104);

  ctx.fillStyle = c.border;
  for (const [width, top] of [[0.64, 262], [0.46, 304]] as const) {
    ctx.beginPath();
    ctx.roundRect(52, top, (TEX_W - 104) * width, 18, 9);
    ctx.fill();
  }
}

function useCardTextures(cards: CardData[], colors: Colors): THREE.CanvasTexture[] {
  const items = useMemo(
    () =>
      cards.map(() => {
        const canvas = document.createElement("canvas");
        canvas.width = TEX_W;
        canvas.height = TEX_H;
        const texture = new THREE.CanvasTexture(canvas);
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.anisotropy = 4;
        return { canvas, texture };
      }),
    [cards],
  );

  useEffect(() => {
    let cancelled = false;
    const draw = () => {
      const family = getComputedStyle(document.body).getPropertyValue("--font-space-grotesk").trim() || "sans-serif";
      items.forEach(({ canvas, texture }, index) => {
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        drawCard(ctx, cards[index], colors, family);
        texture.needsUpdate = true;
      });
    };
    draw();
    void document.fonts.ready.then(() => {
      if (!cancelled) draw();
    });
    return () => {
      cancelled = true;
    };
  }, [items, cards, colors]);

  useEffect(() => () => items.forEach(({ texture }) => texture.dispose()), [items]);

  return useMemo(() => items.map(({ texture }) => texture), [items]);
}

function Rig({ state }: { state: RefObject<SceneState> }) {
  useFrame(({ camera }, delta) => {
    const s = state.current;
    s.heroSmooth = THREE.MathUtils.damp(s.heroSmooth, s.hero, 4, delta);
    camera.position.x = THREE.MathUtils.damp(camera.position.x, s.px * 0.7, 2.5, delta);
    camera.position.y = THREE.MathUtils.damp(camera.position.y, -s.py * 0.45, 2.5, delta);
    camera.position.z = 9.5 - s.heroSmooth * 1.6;
    camera.lookAt(0, 0, 0);
  }, -1);
  return null;
}

interface CoreProps {
  state: RefObject<SceneState>;
  colors: Colors;
  children?: ReactNode;
}

function Core({ state, colors, children }: CoreProps) {
  const anchor = useRef<THREE.Group>(null);
  const spin = useRef<THREE.Group>(null);
  const crystal = useRef<THREE.Mesh>(null);
  const knot = useRef<THREE.Mesh>(null);
  const shell = useRef<THREE.Mesh>(null);
  const ring = useRef<THREE.Mesh>(null);
  const orbit = useRef<THREE.Group>(null);

  const orbLines = useMemo(
    () =>
      new Float32Array(
        ORB_ANGLES.flatMap((angle) => [0, 0, 0, Math.cos(angle) * ORB_RADIUS, Math.sin(angle) * ORB_RADIUS, 0]),
      ),
    [],
  );

  useFrame(({ clock, viewport }, delta) => {
    if (!anchor.current || !spin.current || !crystal.current || !knot.current) return;
    if (!shell.current || !ring.current || !orbit.current) return;

    const { pose, heroSmooth } = state.current;
    const t = clock.elapsedTime;
    const xFactor = Math.min(1, viewport.aspect / 1.8);
    const heroCharge = clamp01((heroSmooth - 0.62) / 0.34) * pose.glow;
    const charge = Math.max(heroCharge, pose.ring);
    const o = pose.opacity;

    anchor.current.position.set(pose.x * xFactor, pose.y, 0);
    anchor.current.scale.setScalar(pose.scale);

    spin.current.rotation.y += delta * (0.15 + charge * 0.5);
    spin.current.rotation.x = Math.sin(t * 0.3) * 0.15;

    crystal.current.rotation.x += delta * 0.25;
    crystal.current.scale.setScalar((0.9 + charge * 0.3 + Math.sin(t * 2) * 0.02) * (1 - pose.knot * 0.4));
    crystal.current.visible = pose.knot < 0.99;
    setOpacity(crystal.current, (1 - pose.knot) * o);
    (crystal.current.material as THREE.MeshStandardMaterial).emissiveIntensity = 0.12 + charge * 0.5;

    knot.current.rotation.x += delta * 0.4;
    knot.current.rotation.y += delta * 0.2;
    knot.current.scale.setScalar(0.6 + pose.knot * 0.5);
    knot.current.visible = pose.knot > 0.01;
    setOpacity(knot.current, pose.knot * o);

    shell.current.scale.setScalar(1.65 + charge * 0.3);
    shell.current.rotation.z -= delta * 0.1;
    setOpacity(shell.current, (0.16 + charge * 0.2) * o);

    const wave = (t * 0.5) % 1;
    ring.current.scale.setScalar(1 + wave * 1.4);
    setOpacity(ring.current, charge * (1 - wave) * 0.7 * o);

    orbit.current.rotation.z += delta * 0.5;
    orbit.current.scale.setScalar(Math.max(pose.orbit, 0.0001));
    orbit.current.visible = pose.orbit > 0.01;
  });

  return (
    <group ref={anchor}>
      <group ref={spin}>
        <mesh ref={crystal}>
          <icosahedronGeometry args={[1, 0]} />
          <meshStandardMaterial
            color={colors.core}
            emissive={colors.core}
            emissiveIntensity={0.12}
            flatShading
            roughness={0.35}
            metalness={0.2}
            transparent
          />
        </mesh>
        <mesh ref={knot}>
          <torusKnotGeometry args={[0.75, 0.22, 160, 18]} />
          <meshStandardMaterial color={colors.core} emissive={colors.core} emissiveIntensity={0.25} roughness={0.3} metalness={0.25} transparent opacity={0} />
        </mesh>
        <mesh ref={shell}>
          <icosahedronGeometry args={[1, 1]} />
          <meshBasicMaterial color={colors.wire} wireframe transparent opacity={0.16} />
        </mesh>
        <mesh ref={ring} rotation={[Math.PI / 2.4, 0, 0]}>
          <torusGeometry args={[2.2, 0.012, 8, 128]} />
          <meshBasicMaterial color={colors.accent} transparent opacity={0} />
        </mesh>
      </group>

      <group ref={orbit}>
        <lineSegments>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[orbLines, 3]} />
          </bufferGeometry>
          <lineBasicMaterial color={colors.wire} transparent opacity={0.5} />
        </lineSegments>
        {ORB_ANGLES.map((angle) => (
          <mesh key={angle} position={[Math.cos(angle) * ORB_RADIUS, Math.sin(angle) * ORB_RADIUS, 0]}>
            <sphereGeometry args={[0.18, 32, 32]} />
            <meshStandardMaterial color={colors.accent} emissive={colors.accent} emissiveIntensity={0.6} />
          </mesh>
        ))}
      </group>

      {children}
    </group>
  );
}

interface CardProps {
  card: CardData;
  texture: THREE.CanvasTexture;
  index: number;
  total: number;
  state: RefObject<SceneState>;
}

function Card({ card, texture, index, total, state }: CardProps) {
  const mesh = useRef<THREE.Mesh>(null);
  const position = useMemo(() => new THREE.Vector3(), []);
  const orbit = useMemo(() => new THREE.Vector3(), []);

  useFrame(({ clock }) => {
    const m = mesh.current;
    if (!m) return;
    const p = state.current.heroSmooth;
    const t = clock.elapsedTime;
    const lag = index / total;

    const gather = easeInOutCubic(clamp01((p - lag * 0.2) / 0.45));
    const absorb = easeInCubic(clamp01((p - 0.62 - lag * 0.18) / 0.16));
    m.visible = absorb < 1;
    if (!m.visible) return;

    const angle = card.orbitAngle + t * 0.12;
    orbit.set(Math.cos(angle) * 2.9, Math.sin(angle) * 1.75, Math.sin(angle * 2) * 0.4);
    position.copy(card.start);
    position.y += Math.sin(t * 0.6 + card.seed) * 0.15 * (1 - gather);
    position.lerp(orbit, gather).multiplyScalar(1 - absorb);
    m.position.copy(position);

    const unsettled = 1 - gather;
    m.rotation.set(
      card.rotation.x * unsettled,
      card.rotation.y * unsettled + Math.sin(t * 0.5 + card.seed) * 0.12 * gather,
      card.rotation.z * unsettled,
    );
    m.scale.setScalar(Math.max((0.7 + 0.3 * gather) * (1 - absorb), 0.0001));
    setOpacity(m, Math.min(1, 0.45 + gather * 0.8));
  });

  return (
    <mesh ref={mesh}>
      <planeGeometry args={[CARD_W, CARD_H]} />
      <meshBasicMaterial map={texture} transparent depthWrite={false} toneMapped={false} side={THREE.DoubleSide} />
    </mesh>
  );
}

function Scene({ state, colors, cardCount }: { state: RefObject<SceneState>; colors: Colors; cardCount: number }) {
  const cards = useMemo(() => buildCards(cardCount), [cardCount]);
  const textures = useCardTextures(cards, colors);

  return (
    <>
      <Rig state={state} />
      <ambientLight intensity={0.7} />
      <directionalLight position={[4, 5, 6]} intensity={1.6} />
      <Core state={state} colors={colors}>
        {cards.map((card, index) => (
          <Card
            key={`${card.kind}-${index}`}
            card={card}
            texture={textures[index]}
            index={index}
            total={cards.length}
            state={state}
          />
        ))}
      </Core>
    </>
  );
}

export function PageScene({ state, dark }: { state: RefObject<SceneState>; dark: boolean }) {
  const cardCount = useMemo(() => ((navigator.hardwareConcurrency ?? 8) <= 4 ? 6 : 12), []);

  return (
    <Canvas
      dpr={[1, 1.5]}
      camera={{ position: [0, 0, 9.5], fov: 40 }}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
    >
      <Scene state={state} colors={dark ? COLORS.dark : COLORS.light} cardCount={cardCount} />
    </Canvas>
  );
}