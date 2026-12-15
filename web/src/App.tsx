import React, { useEffect, useState } from "react";
import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { ApiError, api, tokens } from "./api";
import { Button, ErrorBox, Input, PageLoader, Spinner } from "./ui";
import Dashboard from "./student/Dashboard";
import PracticeSetup from "./student/PracticeSetup";
import SessionScreen from "./student/Session";
import ResultScreen from "./student/Result";
import TestsPage from "./student/Tests";
import AnalyticsPage from "./student/Analytics";
import LeaderboardPage from "./student/Leaderboard";
import ProfilePage from "./student/Profile";
import BookmarksPage from "./student/Bookmarks";
import AdminApp from "./admin/AdminApp";

/* ------------------------------------------------------------------ */
/* Student authentication gate                                         */
/* ------------------------------------------------------------------ */
type GateState = "loading" | "ready" | "no-telegram" | "error";

function StudentGate({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<GateState>("loading");
  const [error, setError] = useState<string>("");
  const [devId, setDevId] = useState("900000001");
  const [devName, setDevName] = useState("Demo Student");
  const [busy, setBusy] = useState(false);
  const [showDev, setShowDev] = useState(false);

  const bootstrap = async () => {
    setState("loading");
    const existing = tokens.student();
    if (existing) {
      try {
        await api.get("/auth/me");
        setState("ready");
        return;
      } catch {
        tokens.clearStudent();
      }
    }
    const telegram = (window as any).Telegram?.WebApp;
    const initData: string | undefined = telegram?.initData;
    if (initData) {
      try {
        const response = await api.post<{ token: string }>("/auth/telegram", { init_data: initData });
        tokens.setStudent(response.token);
        telegram?.ready?.();
        telegram?.expand?.();
        setState("ready");
        return;
      } catch (err) {
        setError((err as Error).message);
        setState("error");
        return;
      }
    }
    setState("no-telegram");
  };

  useEffect(() => {
    bootstrap();
  }, []);

  const devLogin = async () => {
    setBusy(true);
    setError("");
    try {
      const response = await api.post<{ token: string }>("/auth/dev-login", {
        telegram_id: Number(devId),
        first_name: devName || "Student",
      });
      tokens.setStudent(response.token);
      setState("ready");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (state === "loading") return <PageLoader label="Signing you in" />;
  if (state === "error") {
    return (
      <div className="mx-auto max-w-md p-6">
        <ErrorBox message={error || "Could not sign you in"} onRetry={bootstrap} />
      </div>
    );
  }
  if (state === "no-telegram") {
    return (
      <div className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-5 p-6">
        <div className="flex flex-col items-center text-center">
          <img
            src="/logo.jpg"
            alt="Rayno Learn"
            className="h-28 w-28 rounded-full border border-[#d8c8aa] shadow-raise"
          />
          <h1 className="font-display mt-4 text-2xl font-bold text-slate-900">Rayno Learn</h1>
          <p className="mt-1 text-sm text-slate-500">
            NEET practice, test series and analytics. Open this app from the Rayno Learn Telegram bot to sign in
            securely.
          </p>
        </div>
        <div className="card p-4 text-sm text-slate-600">
          <p className="font-display font-semibold text-slate-800">How to sign in</p>
          <ol className="mt-2 list-decimal space-y-1 pl-5">
            <li>Open Telegram and start the Rayno Learn bot.</li>
            <li>Tap “Open Rayno Learn”.</li>
            <li>Your Telegram identity signs you in automatically.</li>
          </ol>
        </div>
        {showDev ? (
          <div className="card space-y-3 p-4">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Local developer sign-in</p>
            <Input label="Telegram id" value={devId} onChange={(event) => setDevId(event.target.value)} />
            <Input label="Display name" value={devName} onChange={(event) => setDevName(event.target.value)} />
            {error ? <p className="text-xs text-rose-600">{error}</p> : null}
            <Button onClick={devLogin} loading={busy}>
              Sign in
            </Button>
            <p className="text-[11px] text-slate-400">
              Only works when ALLOW_DEV_LOGIN=true on the server.
            </p>
          </div>
        ) : (
          <button onClick={() => setShowDev(true)} className="text-xs text-slate-400 underline">
            Developer options
          </button>
        )}
      </div>
    );
  }
  return <>{children}</>;
}

/* ------------------------------------------------------------------ */
/* Student shell                                                       */
/* ------------------------------------------------------------------ */
const NAV = [
  { to: "/app", label: "Home", icon: "◉", end: true },
  { to: "/app/practice", label: "Practice", icon: "✎" },
  { to: "/app/tests", label: "Tests", icon: "⏱" },
  { to: "/app/analytics", label: "Analytics", icon: "▤" },
  { to: "/app/profile", label: "Profile", icon: "☺" },
];

function StudentLayout({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [savingCount, setSavingCount] = useState(0);

  useEffect(() => {
    (window as any).Telegram?.WebApp?.ready?.();
  }, []);

  // The session screen has its own full-height layout.
  if (location.pathname.includes("/session/") || location.pathname.includes("/result/")) {
    return <div className="min-h-screen bg-slate-50">{children}</div>;
  }

  return (
    <div className="min-h-screen bg-slate-50 pb-24 md:pb-0">
      <header className="leather sticky top-0 z-30 border-b border-[#0a1730]">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <button onClick={() => navigate("/app")} className="flex items-center gap-2.5">
            <img
              src="/logo.jpg"
              alt=""
              className="h-9 w-9 rounded-full border border-brass-300/70 shadow-[inset_0_1px_0_rgba(255,255,255,.6),0_2px_6px_rgba(0,0,0,.45)]"
            />
            <span className="font-display text-[15px] font-semibold text-white drop-shadow-[0_1px_1px_rgba(0,0,0,.5)]">
              Rayno Learn
            </span>
          </button>
          <nav className="hidden items-center gap-1 md:flex">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? "bg-white/90 text-brand-800 shadow-[inset_0_1px_0_#fff,0_2px_6px_rgba(0,0,0,.35)]"
                      : "text-brand-100/85 hover:bg-white/10 hover:text-white"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <button
            onClick={() => {
              localStorage.removeItem("rayno_token");
              window.location.reload();
            }}
            className="rounded-lg px-2 py-1 text-xs font-medium text-brand-100/70 transition hover:text-white"
          >
            Sign out
          </button>
        </div>
        <div className="h-px bg-gradient-to-r from-transparent via-brass-400/60 to-transparent" />
      </header>
      <main className="mx-auto max-w-5xl px-4 py-5">{children}</main>

      <nav className="tab-rail fixed inset-x-0 bottom-0 z-30 md:hidden">
        <div className="mx-auto flex max-w-md items-center justify-around px-2 py-1.5">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex flex-1 flex-col items-center gap-0.5 rounded-xl py-2 text-[11px] font-semibold transition ${
                  isActive ? "tab-pill-active text-brand-700" : "text-slate-500"
                }`
              }
            >
              <span className="text-base leading-none">{item.icon}</span>
              {item.label}
            </NavLink>
          ))}
        </div>
      </nav>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/admin/*" element={<AdminApp />} />
        <Route
          path="/app/*"
          element={
            <StudentGate>
              <StudentLayout>
                <Routes>
                  <Route index element={<Dashboard />} />
                  <Route path="practice" element={<PracticeSetup />} />
                  <Route path="session/:attemptId" element={<SessionScreen />} />
                  <Route path="result/:attemptId" element={<ResultScreen />} />
                  <Route path="tests" element={<TestsPage />} />
                  <Route path="analytics" element={<AnalyticsPage />} />
                  <Route path="leaderboard" element={<LeaderboardPage />} />
                  <Route path="bookmarks" element={<BookmarksPage />} />
                  <Route path="profile" element={<ProfilePage />} />
                  <Route path="*" element={<Navigate to="/app" replace />} />
                </Routes>
              </StudentLayout>
            </StudentGate>
          }
        />
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
