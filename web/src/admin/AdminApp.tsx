import React, { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { adminApi, tokens } from "../api";
import { Button, Input, Spinner } from "../ui";
import {
  ImportsPage,
  InsightsPage,
  OverviewPage,
  PlansPage,
  QuestionsPage,
  ReviewPage,
  SourcesPage,
  SystemPage,
  TestsPage,
  UsersPage,
} from "./pages";

const NAV = [
  { to: "/admin", label: "Overview", end: true },
  { to: "/admin/questions", label: "Question bank" },
  { to: "/admin/review", label: "Review queue" },
  { to: "/admin/sources", label: "Sources" },
  { to: "/admin/imports", label: "Imports" },
  { to: "/admin/tests", label: "Test series" },
  { to: "/admin/plans", label: "Plans & subs" },
  { to: "/admin/users", label: "Users" },
  { to: "/admin/insights", label: "Difficulty insights" },
  { to: "/admin/system", label: "System & audit" },
];

function AdminLogin({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const response = await adminApi.post<{ token: string }>("/admin/auth/login", {
        email,
        password,
      });
      tokens.setAdmin(response.token);
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center p-5">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-6">
        <div className="flex flex-col items-center text-center">
          <img
            src="/logo.jpg"
            alt="Rayno Learn"
            className="h-20 w-20 rounded-full border border-[#d8c8aa] shadow-raise"
          />
          <p className="mt-3 text-[10px] font-semibold uppercase tracking-[0.22em] text-brass-700">Rayno Learn</p>
          <h1 className="font-display text-xl font-bold">Admin portal</h1>
          <p className="mt-1 text-xs text-slate-500">Separate, role-protected access.</p>
        </div>
        <Input label="Email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" />
        <Input
          label="Password"
          type="password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete="current-password"
        />
        {error ? <p className="text-xs text-rose-600">{error}</p> : null}
        <Button type="submit" loading={busy} className="w-full">
          Sign in
        </Button>
        <p className="text-center text-[11px] text-slate-400">
          Student accounts cannot access this area. All actions are audited.
        </p>
      </form>
    </div>
  );
}

export default function AdminApp() {
  const [state, setState] = useState<"checking" | "in" | "out">("checking");
  const [admin, setAdmin] = useState<any>(null);
  const navigate = useNavigate();

  const check = async () => {
    if (!tokens.admin()) {
      setState("out");
      return;
    }
    try {
      const me = await adminApi.get("/admin/auth/me");
      setAdmin(me);
      setState("in");
    } catch {
      tokens.clearAdmin();
      setState("out");
    }
  };

  useEffect(() => {
    check();
  }, []);

  if (state === "checking") {
    return (
      <div className="flex min-h-screen items-center justify-center gap-2 text-slate-500">
        <Spinner /> Checking session…
      </div>
    );
  }

  if (state === "out") {
    return (
      <AdminLogin
        onDone={() => {
          check();
          navigate("/admin");
        }}
      />
    );
  }

  return (
    <div className="min-h-screen">
      <div className="flex">
        <aside className="leather hidden w-60 shrink-0 border-r border-[#0a1730] md:block">
          <div className="flex items-center gap-2.5 px-4 py-4">
            <img
              src="/logo.jpg"
              alt=""
              className="h-9 w-9 rounded-full border border-brass-300/70 shadow-[0_2px_6px_rgba(0,0,0,.45)]"
            />
            <div>
              <p className="font-display text-sm font-semibold text-white">Rayno Learn</p>
              <p className="text-[10px] uppercase tracking-[0.16em] text-brand-100/70">Admin portal</p>
            </div>
          </div>
          <div className="brass-rule mx-3" />
          <nav className="space-y-0.5 px-2 py-3 pb-6">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `block rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? "bg-white/90 text-brand-800 shadow-[inset_0_1px_0_#fff,0_2px_6px_rgba(0,0,0,.35)]"
                      : "text-brand-100/80 hover:bg-white/10 hover:text-white"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </aside>

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-20 flex items-center justify-between border-b border-[#d8c8aa] bg-[linear-gradient(180deg,#fffdf7_0%,#f5edda_100%)] px-4 py-3 shadow-[0_6px_16px_-14px_rgba(72,52,22,.8)]">
            <div className="flex items-center gap-2 md:hidden">
              <img src="/logo.jpg" alt="" className="h-8 w-8 rounded-full border border-[#d8c8aa]" />
              <span className="font-display text-sm font-semibold">Admin</span>
            </div>
            <div className="hidden md:block" />
            <div className="flex items-center gap-3 text-xs text-slate-500">
              <span>
                {admin?.name} · <span className="uppercase">{admin?.role?.replace("_", " ")}</span>
              </span>
              <button
                onClick={() => {
                  tokens.clearAdmin();
                  setState("out");
                }}
                className="font-semibold text-slate-600 hover:text-slate-900"
              >
                Sign out
              </button>
            </div>
          </header>

          <div className="tab-rail flex gap-1 overflow-x-auto px-2 py-1.5 md:hidden">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-semibold ${
                    isActive ? "tab-pill-active text-brand-700" : "text-slate-500"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </div>

          <main className="p-4 md:p-6">
            <Routes>
              <Route index element={<OverviewPage />} />
              <Route path="questions" element={<QuestionsPage />} />
              <Route path="review" element={<ReviewPage />} />
              <Route path="sources" element={<SourcesPage />} />
              <Route path="imports" element={<ImportsPage />} />
              <Route path="tests" element={<TestsPage />} />
              <Route path="plans" element={<PlansPage />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="insights" element={<InsightsPage />} />
              <Route path="system" element={<SystemPage />} />
              <Route path="*" element={<Navigate to="/admin" replace />} />
            </Routes>
          </main>
        </div>
      </div>
    </div>
  );
}
