"use client";

import { Canvas, useFrame } from "@react-three/fiber";
import { useInView } from "motion/react";
import { useMemo, useRef } from "react";
import type { Group, Mesh } from "three";

import type { Source } from "@/lib/types";
import { cn } from "@/lib/utils";

type Vec3 = [number, number, number];

const SATELLITES: { source: Source; position: Vec3 }[] = [
  { source: "gmail", position: [0, 2.2, 0.4] },
  { source: "notion", position: [-2.1, -1.2, -0.3] },
  { source: "jira", position: [2.1, -1.2, 0.3] },
];

const PALETTE = {
  light: { accent: "#a78bfa", node: "#8a8a93", line: "#cfcbc0", dust: "#a9a59a" },
  dark: { accent: "#a78bfa", node: "#52525b", line: "#3f3f46", dust: "#52525b" },
};

function mulberry32(seed: number) {
  let state = seed;
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function buildDust(count: number): Vec3[] {
  const random = mulberry32(7);
  return Array.from({ length: count }, () => {
    const u = random() * 2 - 1;
    const theta = random() * Math.PI * 2;
    const radius = 2.6 + random() * 1.4;
    const ring = Math.sqrt(1 - u * u);
    return [radius * ring * Math.cos(theta), radius * u * 0.8, radius * ring * Math.sin(theta) * 0.6] as Vec3;
  });
}

function buildLinks(dust: Vec3[]): Float32Array {
  const segments: number[] = [];
  for (const satellite of SATELLITES) segments.push(0, 0, 0, ...satellite.position);
  for (const point of dust) {
    let nearest: Vec3 | null = null;
    let nearestDistance = Infinity;
    for (const { position } of SATELLITES) {
      const distance = Math.hypot(point[0] - position[0], point[1] - position[1], point[2] - position[2]);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearest = position;
      }
    }
    if (nearest && nearestDistance < 3) segments.push(...point, ...nearest);
  }
  return new Float32Array(segments);
}

interface NodeProps {
  position: Vec3;
  radius: number;
  color: string;
  glow: number;
  pulse: boolean;
}

function Node({ position, radius, color, glow, pulse }: NodeProps) {
  const mesh = useRef<Mesh>(null);
  useFrame(({ clock }) => {
    if (!mesh.current) return;
    mesh.current.scale.setScalar(pulse ? 1 + Math.sin(clock.elapsedTime * 5) * 0.09 : 1);
  });
  return (
    <mesh ref={mesh} position={position}>
      <sphereGeometry args={[radius, 40, 40]} />
      <meshStandardMaterial color={color} emissive={color} emissiveIntensity={glow} roughness={0.4} metalness={0.15} />
    </mesh>
  );
}

function PulseOrb({ from, color, offset }: { from: Vec3; color: string; offset: number }) {
  const mesh = useRef<Mesh>(null);
  useFrame(({ clock }) => {
    if (!mesh.current) return;
    const t = (clock.elapsedTime * 0.9 + offset) % 1;
    const eased = t * t * (3 - 2 * t);
    mesh.current.position.set(from[0] * (1 - eased), from[1] * (1 - eased), from[2] * (1 - eased));
  });
  return (
    <mesh ref={mesh}>
      <sphereGeometry args={[0.09, 16, 16]} />
      <meshBasicMaterial color={color} />
    </mesh>
  );
}

interface NetworkProps {
  active: Source[];
  working: boolean;
  dark: boolean;
}

function Network({ active, working, dark }: NetworkProps) {
  const spinner = useRef<Group>(null);
  const palette = dark ? PALETTE.dark : PALETTE.light;
  const dust = useMemo(() => buildDust(22), []);
  const links = useMemo(() => buildLinks(dust), [dust]);
  const dustPositions = useMemo(() => Float32Array.from(dust.flat()), [dust]);

  useFrame((_, delta) => {
    if (spinner.current) spinner.current.rotation.y += delta * (working ? 0.5 : 0.14);
  });

  return (
    <group rotation={[0.18, 0, 0]}>
      <group ref={spinner}>
        <lineSegments>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[links, 3]} />
          </bufferGeometry>
          <lineBasicMaterial color={palette.line} transparent opacity={0.7} />
        </lineSegments>
        <points>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[dustPositions, 3]} />
          </bufferGeometry>
          <pointsMaterial color={palette.dust} size={0.07} sizeAttenuation transparent opacity={0.9} />
        </points>

        <Node position={[0, 0, 0]} radius={0.5} color={palette.accent} glow={working ? 1 : 0.55} pulse={working} />
        {SATELLITES.map(({ source, position }) => {
          const on = active.includes(source);
          return (
            <Node
              key={source}
              position={position}
              radius={0.3}
              color={on ? palette.accent : palette.node}
              glow={on ? 1 : 0.15}
              pulse={on && working}
            />
          );
        })}
        {working &&
          SATELLITES.filter((s) => active.includes(s.source)).map((s, index) => (
            <PulseOrb key={s.source} from={s.position} color={palette.accent} offset={index * 0.33} />
          ))}
      </group>
    </group>
  );
}

export interface NetworkSceneProps {
  active?: Source[];
  working?: boolean;
  dark?: boolean;
  className?: string;
}

export function NetworkScene({ active = [], working = false, dark = false, className }: NetworkSceneProps) {
  const container = useRef<HTMLDivElement>(null);
  const inView = useInView(container);

  return (
    <div ref={container} className={cn("size-full", className)} aria-hidden="true">
      <Canvas
        dpr={[1, 1.75]}
        camera={{ position: [0, 0, 7.5], fov: 40 }}
        gl={{ antialias: true, alpha: true, powerPreference: "low-power" }}
        frameloop={inView ? "always" : "never"}
      >
        <ambientLight intensity={0.9} />
        <directionalLight position={[3, 4, 5]} intensity={1.8} />
        <Network active={active} working={working} dark={dark} />
      </Canvas>
    </div>
  );
}