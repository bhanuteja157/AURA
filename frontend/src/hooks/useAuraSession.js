import { useCallback, useEffect, useState } from "react";

const SESSIONS_KEY = "aura_sessions_v1";
const ACTIVE_ID_KEY = "aura_active_session_v1";

function createSessionId() {
  const rand = Math.random().toString(36).slice(2, 10);
  return `sess_${Date.now().toString(36)}_${rand}`;
}

function makeDefaultSession(label = "Anonymous Session") {
  const now = new Date().toISOString();
  return {
    sessionId: createSessionId(),
    label,
    patientAlias: "Anonymous Local Session",
    language: "en",
    createdAt: now,
    updatedAt: now,
    messages: [
      {
        id: `msg_${Date.now()}`,
        role: "assistant",
        text: "Welcome to AURA. You are in an anonymous, private local session — no account or registration needed. Share whatever is on your mind by voice or text.",
        language: "en",
        timestamp: now,
        source: "system_welcome",
      },
    ],
  };
}

function loadInitialSessions() {
  try {
    const raw = localStorage.getItem(SESSIONS_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    if (Array.isArray(parsed) && parsed.length > 0) {
      return parsed;
    }
  } catch {
    // ignore storage parse failure
  }
  return [makeDefaultSession("Current Sanctuary")];
}

export function useAuraSession() {
  const [sessions, setSessions] = useState(loadInitialSessions);
  const [activeSessionId, setActiveSessionId] = useState(() => {
    try {
      const saved = localStorage.getItem(ACTIVE_ID_KEY);
      if (saved) return saved;
    } catch {
      // ignore
    }
    return null;
  });

  const activeSession =
    sessions.find((s) => s.sessionId === activeSessionId) || sessions[0];

  useEffect(() => {
    if (!activeSessionId && activeSession) {
      setActiveSessionId(activeSession.sessionId);
    }
  }, [activeSession, activeSessionId]);

  useEffect(() => {
    try {
      localStorage.setItem(SESSIONS_KEY, JSON.stringify(sessions));
      if (activeSession?.sessionId) {
        localStorage.setItem(ACTIVE_ID_KEY, activeSession.sessionId);
      }
    } catch {
      // ignore storage errors
    }
  }, [sessions, activeSession]);

  const createNewSession = useCallback((customLabel = null) => {
    const num = sessions.length + 1;
    const next = makeDefaultSession(customLabel || `Session #${num}`);
    setSessions((prev) => [next, ...prev]);
    setActiveSessionId(next.sessionId);
    return next;
  }, [sessions.length]);

  const appendMessage = useCallback(
    (msg) => {
      const now = new Date().toISOString();
      const entry = {
        id: `msg_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        timestamp: now,
        ...msg,
      };
      setSessions((prev) =>
        prev.map((s) =>
          s.sessionId === activeSession.sessionId
            ? { ...s, updatedAt: now, messages: [...s.messages, entry] }
            : s
        )
      );
      return entry;
    },
    [activeSession?.sessionId]
  );

  const setLanguage = useCallback(
    (langCode) => {
      setSessions((prev) =>
        prev.map((s) =>
          s.sessionId === activeSession.sessionId
            ? { ...s, language: langCode, updatedAt: new Date().toISOString() }
            : s
        )
      );
    },
    [activeSession?.sessionId]
  );

  const updateSessionMeta = useCallback(
    (patch) => {
      setSessions((prev) =>
        prev.map((s) =>
          s.sessionId === activeSession.sessionId
            ? { ...s, ...patch, updatedAt: new Date().toISOString() }
            : s
        )
      );
    },
    [activeSession?.sessionId]
  );

  const deleteSession = useCallback(
    (targetSessionId) => {
      setSessions((prev) => {
        const remaining = prev.filter((s) => s.sessionId !== targetSessionId);
        if (remaining.length === 0) {
          const fresh = makeDefaultSession("Fresh Anonymous Session");
          setActiveSessionId(fresh.sessionId);
          return [fresh];
        }
        if (targetSessionId === activeSession?.sessionId) {
          setActiveSessionId(remaining[0].sessionId);
        }
        return remaining;
      });
    },
    [activeSession?.sessionId]
  );

  const wipeAllLocalData = useCallback(() => {
    const fresh = makeDefaultSession("Clean Anonymous Session");
    setSessions([fresh]);
    setActiveSessionId(fresh.sessionId);
    try {
      localStorage.removeItem(SESSIONS_KEY);
      localStorage.removeItem(ACTIVE_ID_KEY);
    } catch {
      // ignore
    }
    return fresh;
  }, []);

  return {
    sessions,
    activeSession,
    setActiveSessionId,
    createNewSession,
    appendMessage,
    setLanguage,
    updateSessionMeta,
    deleteSession,
    wipeAllLocalData,
  };
}
