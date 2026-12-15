import React, { Component, useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { getAudioMetrics } from "../services/speechService";

const VERTEX_SHADER = /* glsl */ `
  uniform float uTime;
  uniform float uAmp;
  uniform float uFreq;
  uniform float uBass;
  uniform float uTreble;
  uniform float uThinkMix;

  varying vec3 vNormalDir;
  varying vec3 vViewDir;
  varying float vDisplacement;

  // Compact 3D harmonic simplex-like flow wave function optimized for 60 FPS GPU execution.
  float fluidNoise(vec3 p) {
    float n1 = sin(p.x * 2.1 + uTime * 1.15) * cos(p.y * 2.3 - uTime * 0.9) * sin(p.z * 2.0 + uTime * 0.75);
    float n2 = sin((p.x + p.y) * 3.4 - uTime * 1.65) * cos((p.y - p.z) * 3.2 + uTime * 1.35) * 0.5;
    float spiral = sin(atan(p.y, p.x) * 4.0 + p.z * 5.0 - uTime * 3.2) * 0.45 * uThinkMix;
    return n1 + n2 + spiral;
  }

  void main() {
    vec3 dir = normalize(position);
    float baseWave = fluidNoise(dir * uFreq);
    float microRipple = sin(dir.y * 9.0 + uTime * 4.8) * cos(dir.x * 8.0 - uTime * 3.9) * uTreble * 0.14;
    float radialBreath = sin(uTime * 1.4) * 0.025 + uBass * 0.16;

    float disp = baseWave * uAmp + microRipple + radialBreath;
    vDisplacement = disp;

    vec3 displaced = position + dir * disp;
    vec4 mvPos = modelViewMatrix * vec4(displaced, 1.0);
    vViewDir = normalize(-mvPos.xyz);
    vNormalDir = normalize(normalMatrix * normalize(dir + dir * disp * 0.35));
    gl_Position = projectionMatrix * mvPos;
  }
`;

const FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uColorCore;
  uniform vec3 uColorMid;
  uniform vec3 uColorRim;
  uniform float uAudio;
  uniform float uAlpha;

  varying vec3 vNormalDir;
  varying vec3 vViewDir;
  varying float vDisplacement;

  void main() {
    float ndotv = clamp(dot(normalize(vNormalDir), normalize(vViewDir)), 0.0, 1.0);
    float fresnel = pow(1.0 - ndotv, 2.35);
    float ridge = smoothstep(-0.18, 0.26, vDisplacement);

    vec3 bodyColor = mix(uColorCore, uColorMid, ridge * 0.85);
    vec3 finalColor = mix(bodyColor, uColorRim, clamp(fresnel * (0.95 + uAudio * 0.45), 0.0, 1.0));
    finalColor += uColorRim * fresnel * (0.28 + uAudio * 0.45);

    float alpha = clamp(uAlpha * (0.76 + fresnel * 0.24), 0.0, 1.0);
    gl_FragColor = vec4(finalColor, alpha);
  }
`;

const PARTICLE_VERTEX = /* glsl */ `
  attribute float aPhase;
  attribute float aRadius;
  uniform float uTime;
  uniform float uSpeed;
  uniform float uAudio;
  uniform float uConverge;
  uniform float uPointScale;

  varying float vAlpha;

  void main() {
    float angle = aPhase + uTime * uSpeed * (1.25 / max(0.8, aRadius));
    vec3 pos = position;
    float s = sin(angle);
    float c = cos(angle);
    vec3 orbited = vec3(
      pos.x * c - pos.z * s,
      pos.y + sin(uTime * 1.3 + aPhase * 3.0) * (0.08 + uAudio * 0.14),
      pos.x * s + pos.z * c
    );
    float radialFactor = mix(1.0 + uAudio * 0.28, 0.78 - uAudio * 0.12, uConverge);
    vec4 mvPos = modelViewMatrix * vec4(orbited * radialFactor, 1.0);
    gl_PointSize = clamp((uPointScale + uAudio * 7.0) / max(1.0, -mvPos.z), 1.5, 11.0);
    vAlpha = 0.32 + 0.48 * sin(uTime * 1.8 + aPhase * 4.0) * 0.5 + uAudio * 0.35;
    gl_Position = projectionMatrix * mvPos;
  }
`;

const PARTICLE_FRAGMENT = /* glsl */ `
  uniform vec3 uParticleColor;
  varying float vAlpha;

  void main() {
    float dist = length(gl_PointCoord - vec2(0.5));
    float mask = smoothstep(0.5, 0.04, dist);
    if (mask <= 0.01) discard;
    gl_FragColor = vec4(uParticleColor, mask * clamp(vAlpha, 0.0, 0.95));
  }
`;

const STATE_PALETTES = {
  idle: {
    core: new THREE.Color("#082f49"),
    mid: new THREE.Color("#0d9488"),
    rim: new THREE.Color("#5eead4"),
    particle: new THREE.Color("#2dd4bf"),
    amp: 0.065,
    freq: 1.45,
    speed: 0.22,
    converge: 0.0,
    thinkMix: 0.0,
    ringOpacity: 0.24,
  },
  listening: {
    core: new THREE.Color("#0c4a6e"),
    mid: new THREE.Color("#0284c7"),
    rim: new THREE.Color("#7dd3fc"),
    particle: new THREE.Color("#38bdf8"),
    amp: 0.13,
    freq: 2.15,
    speed: 0.55,
    converge: 0.75,
    thinkMix: 0.15,
    ringOpacity: 0.55,
  },
  thinking: {
    core: new THREE.Color("#1e1b4b"),
    mid: new THREE.Color("#6366f1"),
    rim: new THREE.Color("#2dd4bf"),
    particle: new THREE.Color("#a5b4fc"),
    amp: 0.11,
    freq: 2.6,
    speed: 0.92,
    converge: 0.45,
    thinkMix: 1.0,
    ringOpacity: 0.65,
  },
  speaking: {
    core: new THREE.Color("#064e3b"),
    mid: new THREE.Color("#10b981"),
    rim: new THREE.Color("#99f6e4"),
    particle: new THREE.Color("#34d399"),
    amp: 0.16,
    freq: 2.35,
    speed: 0.48,
    converge: -0.25,
    thinkMix: 0.2,
    ringOpacity: 0.62,
  },
  muted: {
    core: new THREE.Color("#0f172a"),
    mid: new THREE.Color("#334155"),
    rim: new THREE.Color("#64748b"),
    particle: new THREE.Color("#475569"),
    amp: 0.025,
    freq: 1.0,
    speed: 0.08,
    converge: 0.0,
    thinkMix: 0.0,
    ringOpacity: 0.12,
  },
  escalation: {
    core: new THREE.Color("#4c0519"),
    mid: new THREE.Color("#e11d48"),
    rim: new THREE.Color("#fbbf24"),
    particle: new THREE.Color("#fda4af"),
    amp: 0.11,
    freq: 1.85,
    speed: 0.35,
    converge: 0.2,
    thinkMix: 0.0,
    ringOpacity: 0.52,
  },
};

function OrbWorld({ stateKey }) {
  const orbShaderRef = useRef(null);
  const particleShaderRef = useRef(null);
  const innerRingRef = useRef(null);
  const outerRingRef = useRef(null);
  const smoothedAudioRef = useRef({ level: 0, bass: 0, treble: 0 });

  const orbUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uAmp: { value: 0.065 },
      uFreq: { value: 1.45 },
      uBass: { value: 0 },
      uTreble: { value: 0 },
      uAudio: { value: 0 },
      uThinkMix: { value: 0 },
      uAlpha: { value: 0.96 },
      uColorCore: { value: STATE_PALETTES.idle.core.clone() },
      uColorMid: { value: STATE_PALETTES.idle.mid.clone() },
      uColorRim: { value: STATE_PALETTES.idle.rim.clone() },
    }),
    []
  );

  const particleUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uSpeed: { value: 0.22 },
      uAudio: { value: 0 },
      uConverge: { value: 0 },
      uPointScale: { value: 26.0 },
      uParticleColor: { value: STATE_PALETTES.idle.particle.clone() },
    }),
    []
  );

  const { particlePositions, particlePhases, particleRadii } = useMemo(() => {
    const count = 680;
    const positions = new Float32Array(count * 3);
    const phases = new Float32Array(count);
    const radii = new Float32Array(count);
    const goldenAngle = Math.PI * (3 - Math.sqrt(5));

    for (let i = 0; i < count; i += 1) {
      const yNorm = 1 - (i / (count - 1)) * 2;
      const rSlice = Math.sqrt(Math.max(0, 1 - yNorm * yNorm));
      const theta = goldenAngle * i;
      const shell = 1.68 + ((i * 37) % 100) / 72.0;

      positions[i * 3] = Math.cos(theta) * rSlice * shell;
      positions[i * 3 + 1] = yNorm * shell * 0.92;
      positions[i * 3 + 2] = Math.sin(theta) * rSlice * shell;
      phases[i] = (i * 0.6180339887) % (Math.PI * 2);
      radii[i] = shell;
    }
    return { particlePositions: positions, particlePhases: phases, particleRadii: radii };
  }, []);

  useFrame((rootState, delta) => {
    const target = STATE_PALETTES[stateKey] || STATE_PALETTES.idle;
    const rawMetrics = getAudioMetrics();
    const dt = Math.min(delta, 0.05);
    const lerpRate = 1.0 - Math.exp(-dt * 4.5);
    const audioLerp = 1.0 - Math.exp(-dt * 12.0);

    // Decay ambient baseline smoothly or boost from live Web Audio metrics.
    const desiredLevel = rawMetrics.active ? rawMetrics.level : 0;
    const desiredBass = rawMetrics.active ? rawMetrics.bass : 0;
    const desiredTreble = rawMetrics.active ? rawMetrics.treble : 0;

    smoothedAudioRef.current.level = THREE.MathUtils.lerp(smoothedAudioRef.current.level, desiredLevel, audioLerp);
    smoothedAudioRef.current.bass = THREE.MathUtils.lerp(smoothedAudioRef.current.bass, desiredBass, audioLerp);
    smoothedAudioRef.current.treble = THREE.MathUtils.lerp(smoothedAudioRef.current.treble, desiredTreble, audioLerp);

    const aLevel = smoothedAudioRef.current.level;
    const aBass = smoothedAudioRef.current.bass;
    const aTreble = smoothedAudioRef.current.treble;
    const t = rootState.clock.elapsedTime;

    if (orbShaderRef.current) {
      const u = orbShaderRef.current.uniforms;
      u.uTime.value = t;
      u.uBass.value = aBass;
      u.uTreble.value = aTreble;
      u.uAudio.value = aLevel;
      u.uAmp.value = THREE.MathUtils.lerp(u.uAmp.value, target.amp + aLevel * 0.17, lerpRate);
      u.uFreq.value = THREE.MathUtils.lerp(u.uFreq.value, target.freq + aTreble * 0.85, lerpRate);
      u.uThinkMix.value = THREE.MathUtils.lerp(u.uThinkMix.value, target.thinkMix, lerpRate);
      u.uColorCore.value.lerp(target.core, lerpRate);
      u.uColorMid.value.lerp(target.mid, lerpRate);
      u.uColorRim.value.lerp(target.rim, lerpRate);
    }

    if (particleShaderRef.current) {
      const pu = particleShaderRef.current.uniforms;
      pu.uTime.value = t;
      pu.uAudio.value = aLevel;
      pu.uSpeed.value = THREE.MathUtils.lerp(pu.uSpeed.value, target.speed + aLevel * 0.55, lerpRate);
      pu.uConverge.value = THREE.MathUtils.lerp(pu.uConverge.value, target.converge, lerpRate);
      pu.uParticleColor.value.lerp(target.particle, lerpRate);
    }

    if (innerRingRef.current) {
      innerRingRef.current.rotation.z = t * (stateKey === "thinking" ? 0.95 : 0.25);
      innerRingRef.current.rotation.x = Math.PI * 0.36 + Math.sin(t * 0.6) * 0.14;
      const ringScale = 1.0 + aBass * 0.22 + (stateKey === "speaking" ? Math.sin(t * 5.0) * 0.04 : 0);
      innerRingRef.current.scale.setScalar(ringScale);
      innerRingRef.current.material.opacity = THREE.MathUtils.lerp(
        innerRingRef.current.material.opacity,
        Math.min(0.9, target.ringOpacity + aLevel * 0.45),
        lerpRate
      );
      innerRingRef.current.material.color.lerp(target.rim, lerpRate);
    }

    if (outerRingRef.current) {
      outerRingRef.current.rotation.y = -t * (stateKey === "thinking" ? 0.72 : 0.18);
      outerRingRef.current.rotation.x = -Math.PI * 0.28 + Math.cos(t * 0.45) * 0.12;
      const outerScale = 1.0 + aTreble * 0.26;
      outerRingRef.current.scale.setScalar(outerScale);
      outerRingRef.current.material.opacity = THREE.MathUtils.lerp(
        outerRingRef.current.material.opacity,
        Math.min(0.75, target.ringOpacity * 0.65 + aTreble * 0.4),
        lerpRate
      );
      outerRingRef.current.material.color.lerp(target.particle, lerpRate);
    }
  });

  return (
    <group>
      {/* Fluid Plasma Sphere */}
      <mesh>
        <icosahedronGeometry args={[1.16, 40]} />
        <shaderMaterial
          ref={orbShaderRef}
          uniforms={orbUniforms}
          vertexShader={VERTEX_SHADER}
          fragmentShader={FRAGMENT_SHADER}
          transparent
        />
      </mesh>

      {/* Tilted Fluid Wave Ring 1 */}
      <mesh ref={innerRingRef}>
        <torusGeometry args={[1.64, 0.012, 16, 96]} />
        <meshBasicMaterial transparent opacity={0.25} color="#5eead4" depthWrite={false} />
      </mesh>

      {/* Tilted Fluid Wave Ring 2 */}
      <mesh ref={outerRingRef}>
        <torusGeometry args={[1.92, 0.008, 12, 96]} />
        <meshBasicMaterial transparent opacity={0.18} color="#38bdf8" depthWrite={false} />
      </mesh>

      {/* Dynamic Glowing Ambient Particle Field */}
      <points>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            count={particlePositions.length / 3}
            array={particlePositions}
            itemSize={3}
          />
          <bufferAttribute
            attach="attributes-aPhase"
            count={particlePhases.length}
            array={particlePhases}
            itemSize={1}
          />
          <bufferAttribute
            attach="attributes-aRadius"
            count={particleRadii.length}
            array={particleRadii}
            itemSize={1}
          />
        </bufferGeometry>
        <shaderMaterial
          ref={particleShaderRef}
          uniforms={particleUniforms}
          vertexShader={PARTICLE_VERTEX}
          fragmentShader={PARTICLE_FRAGMENT}
          transparent
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </points>
    </group>
  );
}

class WebGLErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch() {
    // Graceful visual fallback handled below when WebGL context is unavailable.
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback;
    }
    return this.props.children;
  }
}

function canUseWebGL() {
  if (typeof window === "undefined" || typeof document === "undefined") return false;
  if (typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent || "")) {
    return false;
  }
  try {
    const canvas = document.createElement("canvas");
    return Boolean(canvas.getContext("webgl2") || canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

export default function VoiceOrbScene({ stateKey = "idle", fallback = null }) {
  const webglReady = useMemo(() => canUseWebGL(), []);
  if (!webglReady) {
    return fallback;
  }

  return (
    <WebGLErrorBoundary fallback={fallback}>
      <div className="h-full w-full" data-testid="three-voice-orb-canvas">
        <Canvas
          dpr={[1, 1.75]}
          camera={{ position: [0, 0, 4.7], fov: 42 }}
          gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
          fallback={fallback}
        >
          <OrbWorld stateKey={stateKey} />
        </Canvas>
      </div>
    </WebGLErrorBoundary>
  );
}
