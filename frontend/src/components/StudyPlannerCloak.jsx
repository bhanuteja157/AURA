import React, { useEffect, useState } from "react";
import { BookOpen, Calendar, Clock, Play, Pause, RotateCcw, Shield } from "lucide-react";
import { stopAllVoiceAudio } from "../services/speechService";

const SAMPLE_COURSES = [
  { code: "CS302", title: "Operating Systems & Concurrency", nextDue: "Lab 4: Thread Scheduling — Thu 5:00 PM", hoursLeft: "3.5 hrs" },
  { code: "CS315", title: "Database Management Systems", nextDue: "B+ Tree Indexing Notes — Sat", hoursLeft: "2.0 hrs" },
  { code: "MA204", title: "Probability & Statistics", nextDue: "Problem Set 6 — Mon", hoursLeft: "2.5 hrs" },
];

export default function StudyPlannerCloak({ onExitCloak }) {
  const [secondsLeft, setSecondsLeft] = useState(25 * 60);
  const [running, setRunning] = useState(false);
  const [notes, setNotes] = useState(
    "Focus sprint goals:\n- Review page replacement algorithms (LRU vs Clock)\n- Summarize SQL normalization (3NF / BCNF) examples\n- Draft 2-page lab methodology outline"
  );

  useEffect(() => {
    stopAllVoiceAudio();
    const prevTitle = document.title;
    document.title = "Semester Study Planner — Focus & Timetable";
    return () => {
      document.title = prevTitle;
    };
  }, []);

  useEffect(() => {
    if (!running) return undefined;
    const id = setInterval(() => {
      setSecondsLeft((s) => (s > 0 ? s - 1 : 0));
    }, 1000);
    return () => clearInterval(id);
  }, [running]);

  const mins = String(Math.floor(secondsLeft / 60)).padStart(2, "0");
  const secs = String(secondsLeft % 60).padStart(2, "0");

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white">
              <BookOpen className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold text-slate-900">Semester Study Planner</h1>
              <p className="text-xs text-slate-500">Academic Focus & Assignment Tracker</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onExitCloak}
            title="Return to AURA"
            aria-label="Exit study planner cloak"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            <Shield className="h-3.5 w-3.5 text-indigo-600" />
            Workspace
          </button>
        </div>
      </header>

      <main className="mx-auto grid max-w-6xl gap-6 px-4 py-6 md:grid-cols-3">
        <section className="space-y-4 md:col-span-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Calendar className="h-4 w-4 text-indigo-600" />
              Upcoming Coursework & Deadlines
            </div>
            <div className="mt-4 divide-y divide-slate-100">
              {SAMPLE_COURSES.map((course) => (
                <div key={course.code} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div>
                    <span className="rounded bg-indigo-50 px-2 py-0.5 text-xs font-semibold text-indigo-700">
                      {course.code}
                    </span>
                    <span className="ml-2 text-sm font-medium text-slate-800">{course.title}</span>
                    <p className="mt-1 text-xs text-slate-500">{course.nextDue}</p>
                  </div>
                  <span className="text-xs font-medium text-slate-600">Est. {course.hoursLeft}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-800">Lecture Scratchpad</h2>
            <textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={6}
              className="mt-3 w-full rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-800 focus:border-indigo-400 focus:outline-none"
            />
          </div>
        </section>

        <aside className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Clock className="h-4 w-4 text-indigo-600" />
              Pomodoro Study Timer
            </div>
            <div className="my-5 text-center font-mono text-4xl font-bold text-slate-900">
              {mins}:{secs}
            </div>
            <div className="flex justify-center gap-2">
              <button
                type="button"
                onClick={() => setRunning((r) => !r)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
              >
                {running ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                {running ? "Pause" : "Start"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setRunning(false);
                  setSecondsLeft(25 * 60);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset
              </button>
            </div>
          </div>
        </aside>
      </main>
    </div>
  );
}
