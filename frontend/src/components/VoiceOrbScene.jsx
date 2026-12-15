import React, { Component, useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import * as THREE from "three";
import { getAudioMetrics } from "../services/speechService";

const CHEST_ORB_VERTEX = /* glsl */ `
  uniform float uTime;
  uniform float uAmp;
  uniform float uFreq;
  uniform float uBass;
  uniform float uTreble;
  uniform float uThinkMix;

  varying vec3 vNormalDir;
  varying vec3 vViewDir;
  varying float vDisplacement;

  float organicWave(vec3 p) {
    float n1 = sin(p.x * 2.4 + uTime * 1.3) * cos(p.y * 2.2 - uTime * 1.0) * sin(p.z * 2.1 + uTime * 0.85);
    float n2 = sin((p.x + p.y) * 3.6 - uTime * 1.8) * 0.45;
    float spin = sin(atan(p.y, p.x) * 3.0 + p.z * 4.5 - uTime * 2.8) * 0.4 * uThinkMix;
    return n1 + n2 + spin;
  }

  void main() {
    vec3 dir = normalize(position);
    float disp = organicWave(dir * uFreq) * uAmp + sin(dir.y * 7.0 + uTime * 4.0) * uTreble * 0.08 + uBass * 0.1;
    vDisplacement = disp;
    vec3 displaced = position + dir * disp;
    vec4 mvPos = modelViewMatrix * vec4(displaced, 1.0);
    vViewDir = normalize(-mvPos.xyz);
    vNormalDir = normalize(normalMatrix * normalize(dir + dir * disp * 0.3));
    gl_Position = projectionMatrix * mvPos;
  }
`;

const CHEST_ORB_FRAGMENT = /* glsl */ `
  uniform vec3 uColorCore;
  uniform vec3 uColorMid;
  uniform vec3 uColorRim;
  uniform float uAudio;

  varying vec3 vNormalDir;
  varying vec3 vViewDir;
  varying float vDisplacement;

  void main() {
    float ndotv = clamp(dot(normalize(vNormalDir), normalize(vViewDir)), 0.0, 1.0);
    float fresnel = pow(1.0 - ndotv, 2.1);
    float blend = smoothstep(-0.14, 0.2, vDisplacement);
    vec3 base = mix(uColorCore, uColorMid, blend * 0.85);
    vec3 col = mix(base, uColorRim, clamp(fresnel * (0.85 + uAudio * 0.5), 0.0, 1.0));
    col += uColorRim * fresnel * (0.2 + uAudio * 0.35);
    gl_FragColor = vec4(col, 0.96);
  }
`;

const STATE_PALETTES = {
  idle: {
    core: new THREE.Color("#1f4d36"),
    mid: new THREE.Color("#5c8767"),
    rim: new THREE.Color("#a8ccb0"),
    amp: 0.045,
    freq: 1.5,
    thinkMix: 0.0,
    haloOpacity: 0.22,
  },
  listening: {
    core: new THREE.Color("#14532d"),
    mid: new THREE.Color("#0d9488"),
    rim: new THREE.Color("#7dd3fc"),
    amp: 0.095,
    freq: 2.1,
    thinkMix: 0.15,
    haloOpacity: 0.45,
  },
  thinking: {
    core: new THREE.Color("#365314"),
    mid: new THREE.Color("#6366f1"),
    rim: new THREE.Color("#a5b4fc"),
    amp: 0.085,
    freq: 2.5,
    thinkMix: 1.0,
    haloOpacity: 0.42,
  },
  speaking: {
    core: new THREE.Color("#065f46"),
    mid: new THREE.Color("#10b981"),
    rim: new THREE.Color("#bbf7d0"),
    amp: 0.115,
    freq: 2.3,
    thinkMix: 0.2,
    haloOpacity: 0.52,
  },
  muted: {
    core: new THREE.Color("#475569"),
    mid: new THREE.Color("#64748b"),
    rim: new THREE.Color("#cbd5e1"),
    amp: 0.015,
    freq: 1.0,
    thinkMix: 0.0,
    haloOpacity: 0.12,
  },
  escalation: {
    core: new THREE.Color("#9f1239"),
    mid: new THREE.Color("#e11d48"),
    rim: new THREE.Color("#fde68a"),
    amp: 0.085,
    freq: 1.8,
    thinkMix: 0.0,
    haloOpacity: 0.45,
  },
  planning: {
    core: new THREE.Color("#1f4d36"),
    mid: new THREE.Color("#2a6f4e"),
    rim: new THREE.Color("#bbf7d0"),
    amp: 0.08,
    freq: 2.2,
    thinkMix: 0.75,
    haloOpacity: 0.4,
  },
  awaiting_approval: {
    core: new THREE.Color("#92400e"),
    mid: new THREE.Color("#d97706"),
    rim: new THREE.Color("#fef3c7"),
    amp: 0.06,
    freq: 1.7,
    thinkMix: 0.2,
    haloOpacity: 0.36,
  },
  executing: {
    core: new THREE.Color("#065f46"),
    mid: new THREE.Color("#059669"),
    rim: new THREE.Color("#a7f3d0"),
    amp: 0.11,
    freq: 2.6,
    thinkMix: 0.35,
    haloOpacity: 0.5,
  },
  completed: {
    core: new THREE.Color("#166534"),
    mid: new THREE.Color("#22c55e"),
    rim: new THREE.Color("#dcfce7"),
    amp: 0.05,
    freq: 1.4,
    thinkMix: 0.0,
    haloOpacity: 0.3,
  },
  failed: {
    core: new THREE.Color("#881337"),
    mid: new THREE.Color("#be123c"),
    rim: new THREE.Color("#fecdd3"),
    amp: 0.06,
    freq: 1.6,
    thinkMix: 0.0,
    haloOpacity: 0.32,
  },
  paused: {
    core: new THREE.Color("#475569"),
    mid: new THREE.Color("#64748b"),
    rim: new THREE.Color("#cbd5e1"),
    amp: 0.025,
    freq: 1.1,
    thinkMix: 0.0,
    haloOpacity: 0.18,
  },
  waiting_for_user: {
    core: new THREE.Color("#9f1239"),
    mid: new THREE.Color("#e11d48"),
    rim: new THREE.Color("#fde68a"),
    amp: 0.075,
    freq: 1.7,
    thinkMix: 0.0,
    haloOpacity: 0.42,
  },
};

function CompanionRobot({ stateKey }) {
  const rootGroupRef = useRef(null);
  const headGroupRef = useRef(null);
  const leftEyeRef = useRef(null);
  const rightEyeRef = useRef(null);
  const leftArmRef = useRef(null);
  const rightArmRef = useRef(null);
  const chestOrbMatRef = useRef(null);
  const haloRingRef = useRef(null);

  const smoothedAudioRef = useRef({ level: 0, bass: 0, treble: 0 });
  const blinkTimerRef = useRef(2.4);

  const orbUniforms = useMemo(
    () => ({
      uTime: { value: 0 },
      uAmp: { value: 0.045 },
      uFreq: { value: 1.5 },
      uBass: { value: 0 },
      uTreble: { value: 0 },
      uAudio: { value: 0 },
      uThinkMix: { value: 0 },
      uColorCore: { value: STATE_PALETTES.idle.core.clone() },
      uColorMid: { value: STATE_PALETTES.idle.mid.clone() },
      uColorRim: { value: STATE_PALETTES.idle.rim.clone() },
    }),
    []
  );

  // Warm ceramic + sage healthcare robot materials (pre-allocated once).
  const materials = useMemo(
    () => ({
      shell: new THREE.MeshStandardMaterial({ color: "#faf7ec", roughness: 0.34, metalness: 0.08 }),
      sageAccent: new THREE.MeshStandardMaterial({ color: "#73957a", roughness: 0.38, metalness: 0.12 }),
      visor: new THREE.MeshStandardMaterial({ color: "#1e2923", roughness: 0.2, metalness: 0.25 }),
      eyeGlow: new THREE.MeshBasicMaterial({ color: "#d1fae5" }),
      bezel: new THREE.MeshStandardMaterial({ color: "#1f4d36", roughness: 0.3, metalness: 0.35 }),
    }),
    []
  );

  useFrame((rootState, delta) => {
    const dt = Math.min(delta, 0.05);
    const t = rootState.clock.elapsedTime;
    const target = STATE_PALETTES[stateKey] || STATE_PALETTES.idle;
    const raw = getAudioMetrics();

    const lerpRate = 1.0 - Math.exp(-dt * 5.0);
    const audioLerp = 1.0 - Math.exp(-dt * 12.0);
    smoothedAudioRef.current.level = THREE.MathUtils.lerp(smoothedAudioRef.current.level, raw.active ? raw.level : 0, audioLerp);
    smoothedAudioRef.current.bass = THREE.MathUtils.lerp(smoothedAudioRef.current.bass, raw.active ? raw.bass : 0, audioLerp);
    smoothedAudioRef.current.treble = THREE.MathUtils.lerp(smoothedAudioRef.current.treble, raw.active ? raw.treble : 0, audioLerp);

    const aLevel = smoothedAudioRef.current.level;
    const aBass = smoothedAudioRef.current.bass;
    const aTreble = smoothedAudioRef.current.treble;

    // 1. Subtle natural breathing & calm gentle float
    if (rootGroupRef.current) {
      rootGroupRef.current.position.y = Math.sin(t * 1.7) * 0.045 - 0.06;
      const targetRotY =
        stateKey === "thinking"
          ? Math.sin(t * 1.1) * 0.22
          : stateKey === "listening"
            ? Math.sin(t * 0.9) * 0.08
            : Math.sin(t * 0.5) * 0.06;
      rootGroupRef.current.rotation.y = THREE.MathUtils.lerp(rootGroupRef.current.rotation.y, targetRotY, lerpRate);
    }

    // 2. Friendly head articulation (listening tilt, thinking glance, speaking nod)
    if (headGroupRef.current) {
      const targetTiltZ = stateKey === "thinking" ? 0.14 : stateKey === "listening" ? -0.09 : 0.0;
      const targetNodX = stateKey === "speaking" ? Math.sin(t * 6.0) * (0.04 + aLevel * 0.08) : stateKey === "listening" ? -0.05 : 0.0;
      headGroupRef.current.rotation.z = THREE.MathUtils.lerp(headGroupRef.current.rotation.z, targetTiltZ, lerpRate);
      headGroupRef.current.rotation.x = THREE.MathUtils.lerp(headGroupRef.current.rotation.x, targetNodX, lerpRate);
    }

    // 3. Natural blinking rhythm + expressive eyes
    blinkTimerRef.current -= dt;
    if (blinkTimerRef.current <= -0.15) {
      blinkTimerRef.current = 3.2 + (Math.sin(t * 7.3) + 1.0) * 0.8;
    }
    const isBlinking = blinkTimerRef.current < 0;
    const targetEyeScaleY = isBlinking ? 0.12 : stateKey === "speaking" ? 1.15 : stateKey === "muted" ? 0.45 : 1.0;
    if (leftEyeRef.current && rightEyeRef.current) {
      leftEyeRef.current.scale.y = THREE.MathUtils.lerp(leftEyeRef.current.scale.y, targetEyeScaleY, 0.35);
      rightEyeRef.current.scale.y = THREE.MathUtils.lerp(rightEyeRef.current.scale.y, targetEyeScaleY, 0.35);
    }

    // 4. Expressive welcoming hand / arm motion cradling the chest orb
    if (leftArmRef.current && rightArmRef.current) {
      const wave =
        stateKey === "speaking"
          ? 0.25 + aLevel * 0.35
          : stateKey === "listening"
            ? 0.16
            : stateKey === "thinking"
              ? 0.32
              : 0.04;
      leftArmRef.current.rotation.z = THREE.MathUtils.lerp(leftArmRef.current.rotation.z, 0.22 + wave + Math.sin(t * 2.1) * 0.05, lerpRate);
      rightArmRef.current.rotation.z = THREE.MathUtils.lerp(rightArmRef.current.rotation.z, -(0.22 + wave + Math.cos(t * 2.1) * 0.05), lerpRate);
    }

    // 5. Integrated audio-reactive chest 3D orb shader uniforms
    if (chestOrbMatRef.current) {
      const u = chestOrbMatRef.current.uniforms;
      u.uTime.value = t;
      u.uAudio.value = aLevel;
      u.uBass.value = aBass;
      u.uTreble.value = aTreble;
      u.uAmp.value = THREE.MathUtils.lerp(u.uAmp.value, target.amp + aLevel * 0.12, lerpRate);
      u.uFreq.value = THREE.MathUtils.lerp(u.uFreq.value, target.freq + aTreble * 0.7, lerpRate);
      u.uThinkMix.value = THREE.MathUtils.lerp(u.uThinkMix.value, target.thinkMix, lerpRate);
      u.uColorCore.value.lerp(target.core, lerpRate);
      u.uColorMid.value.lerp(target.mid, lerpRate);
      u.uColorRim.value.lerp(target.rim, lerpRate);
    }

    if (haloRingRef.current) {
      haloRingRef.current.rotation.z = t * (stateKey === "thinking" ? 1.15 : 0.35);
      haloRingRef.current.scale.setScalar(1.0 + aBass * 0.18);
      haloRingRef.current.material.opacity = THREE.MathUtils.lerp(
        haloRingRef.current.material.opacity,
        Math.min(0.85, target.haloOpacity + aLevel * 0.35),
        lerpRate
      );
      haloRingRef.current.material.color.lerp(target.rim, lerpRate);
    }
  });

  return (
    <group ref={rootGroupRef}>
      {/* Friendly Rounded Head */}
      <group ref={headGroupRef} position={[0, 0.72, 0]}>
        <mesh material={materials.shell} scale={[1.15, 0.92, 0.96]}>
          <sphereGeometry args={[0.56, 32, 24]} />
        </mesh>
        {/* Sage Ear Cushions */}
        <mesh position={[-0.63, 0, 0]} rotation={[0, 0, Math.PI / 2]} material={materials.sageAccent}>
          <cylinderGeometry args={[0.14, 0.14, 0.12, 20]} />
        </mesh>
        <mesh position={[0.63, 0, 0]} rotation={[0, 0, Math.PI / 2]} material={materials.sageAccent}>
          <cylinderGeometry args={[0.14, 0.14, 0.12, 20]} />
        </mesh>
        {/* Calm Leaf / Antenna Accent */}
        <mesh position={[0, 0.57, 0]} material={materials.sageAccent}>
          <cylinderGeometry args={[0.025, 0.025, 0.16, 12]} />
        </mesh>
        <mesh position={[0, 0.67, 0]} material={materials.bezel}>
          <sphereGeometry args={[0.065, 16, 16]} />
        </mesh>
        {/* Dark Rounded Visor Faceplate */}
        <mesh position={[0, 0.01, 0.34]} scale={[1.12, 0.72, 0.56]} material={materials.visor}>
          <sphereGeometry args={[0.42, 28, 20]} />
        </mesh>
        {/* Expressive Blinking Eyes */}
        <mesh ref={leftEyeRef} position={[-0.16, 0.03, 0.57]} material={materials.eyeGlow}>
          <capsuleGeometry args={[0.045, 0.045, 8, 12]} />
        </mesh>
        <mesh ref={rightEyeRef} position={[0.16, 0.03, 0.57]} material={materials.eyeGlow}>
          <capsuleGeometry args={[0.045, 0.045, 8, 12]} />
        </mesh>
      </group>

      {/* Neck / Collar */}
      <mesh position={[0, 0.17, 0]} material={materials.sageAccent}>
        <cylinderGeometry args={[0.18, 0.22, 0.16, 20]} />
      </mesh>

      {/* Rounded Torso with Integrated Chest Audio-Reactive 3D Orb */}
      <group position={[0, -0.36, 0]}>
        <mesh material={materials.shell} scale={[1.05, 1.05, 0.88]}>
          <sphereGeometry args={[0.62, 32, 24]} />
        </mesh>
        {/* Recessed Sage Bezel Frame */}
        <mesh position={[0, 0.04, 0.48]} material={materials.bezel}>
          <torusGeometry args={[0.31, 0.032, 16, 48]} />
        </mesh>
        {/* Audio-Reactive 3D Fluid Orb Cradled in Chest */}
        <mesh position={[0, 0.04, 0.45]}>
          <icosahedronGeometry args={[0.27, 28]} />
          <shaderMaterial
            ref={chestOrbMatRef}
            uniforms={orbUniforms}
            vertexShader={CHEST_ORB_VERTEX}
            fragmentShader={CHEST_ORB_FRAGMENT}
            transparent
          />
        </mesh>
        {/* Subtle Pulse Halo Around Chest Orb */}
        <mesh ref={haloRingRef} position={[0, 0.04, 0.47]}>
          <torusGeometry args={[0.37, 0.012, 12, 64]} />
          <meshBasicMaterial transparent opacity={0.22} color="#5c8767" depthWrite={false} />
        </mesh>
      </group>

      {/* Friendly Articulated Arms */}
      <group ref={leftArmRef} position={[-0.7, -0.25, 0.05]}>
        <mesh position={[0, -0.22, 0]} material={materials.shell}>
          <capsuleGeometry args={[0.11, 0.28, 10, 16]} />
        </mesh>
        <mesh position={[0, -0.43, 0.05]} material={materials.sageAccent}>
          <sphereGeometry args={[0.12, 16, 16]} />
        </mesh>
      </group>
      <group ref={rightArmRef} position={[0.7, -0.25, 0.05]}>
        <mesh position={[0, -0.22, 0]} material={materials.shell}>
          <capsuleGeometry args={[0.11, 0.28, 10, 16]} />
        </mesh>
        <mesh position={[0, -0.43, 0.05]} material={materials.sageAccent}>
          <sphereGeometry args={[0.12, 16, 16]} />
        </mesh>
      </group>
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
    // Fallback rendered cleanly when WebGL context cannot be created.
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
      <div className="h-full w-full" data-testid="three-voice-avatar-canvas">
        <Canvas
          dpr={[1, 1.75]}
          camera={{ position: [0, 0.05, 3.8], fov: 36 }}
          gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
          fallback={fallback}
        >
          <ambientLight intensity={1.1} color="#fffef7" />
          <directionalLight position={[2.5, 4, 3.5]} intensity={1.35} color="#ffffff" />
          <directionalLight position={[-3, -1, 2]} intensity={0.45} color="#a8ccb0" />
          <CompanionRobot stateKey={stateKey} />
        </Canvas>
      </div>
    </WebGLErrorBoundary>
  );
}
