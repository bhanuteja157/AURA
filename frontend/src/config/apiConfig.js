/**
 * Configurable service endpoint registry for AURA Frontend.
 * Supports:
 *   - Unified FastAPI server (127.0.0.1:8000 or same-origin when served at /)
 *   - Standalone module services (8001 Desktop, 8002 AI Engine, 8003 Healthcare)
 */

const CONFIG_STORAGE_KEY = "aura_api_config_v1";

export const DEFAULT_ENDPOINTS = {
  unifiedUrl: import.meta.env.VITE_UNIFIED_URL || "http://127.0.0.1:8000",
  desktopUrl: import.meta.env.VITE_DESKTOP_URL || "http://127.0.0.1:8001",
  aiUrl: import.meta.env.VITE_AI_URL || "http://127.0.0.1:8002",
  healthcareUrl: import.meta.env.VITE_HEALTHCARE_URL || "http://127.0.0.1:8003",
  routingMode: import.meta.env.VITE_API_MODE || "auto", // "auto" | "unified" | "standalone"
};

export function loadEndpointsConfig() {
  try {
    const raw = localStorage.getItem(CONFIG_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_ENDPOINTS };
    const parsed = JSON.parse(raw);
    return {
      ...DEFAULT_ENDPOINTS,
      ...parsed,
    };
  } catch {
    return { ...DEFAULT_ENDPOINTS };
  }
}

export function saveEndpointsConfig(nextConfig) {
  const clean = {
    unifiedUrl: (nextConfig.unifiedUrl || DEFAULT_ENDPOINTS.unifiedUrl).trim().replace(/\/+$/, ""),
    desktopUrl: (nextConfig.desktopUrl || DEFAULT_ENDPOINTS.desktopUrl).trim().replace(/\/+$/, ""),
    aiUrl: (nextConfig.aiUrl || DEFAULT_ENDPOINTS.aiUrl).trim().replace(/\/+$/, ""),
    healthcareUrl: (nextConfig.healthcareUrl || DEFAULT_ENDPOINTS.healthcareUrl).trim().replace(/\/+$/, ""),
    routingMode: nextConfig.routingMode || "auto",
  };
  try {
    localStorage.setItem(CONFIG_STORAGE_KEY, JSON.stringify(clean));
  } catch {
    // ignore storage quota errors
  }
  return clean;
}

export function isSameOriginUnified() {
  if (typeof window === "undefined") return false;
  return (
    window.location.port === "8000" &&
    (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost")
  );
}

export const SUPPORTED_LANGUAGES = [
  { code: "en", speechLocale: "en-IN", label: "English", nativeLabel: "English" },
  { code: "hi", speechLocale: "hi-IN", label: "Hindi", nativeLabel: "हिन्दी" },
  { code: "kn", speechLocale: "kn-IN", label: "Kannada", nativeLabel: "ಕನ್ನಡ" },
  { code: "te", speechLocale: "te-IN", label: "Telugu", nativeLabel: "తెలుగు" },
  { code: "ta", speechLocale: "ta-IN", label: "Tamil", nativeLabel: "தமிழ்" },
];
