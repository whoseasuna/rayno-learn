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
    <div className="flex min-h-screen items-center justify-center bg-slate-100 p-5">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl bg-white p-6 shadow-lg">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-600">Rayno Learn</p>
          <h1 className="text-xl font-bold">Admin portal</h1>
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
    <div className="min-h-screen bg-slate-100">
      <div className="flex">
        <aside className="hidden w-60 shrink-0 border-r border-slate-200 bg-white md:block">
          <div className="flex items-center gap-2 px-4 py-4">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-slate-900 text-sm font-bold text-white">
              R
            </span>
            <div>
              <p className="text-sm font-semibold">Rayno Learn</p>
              <p className="text-[10px] uppercase tracking-wide text-slate-400">Admin portal</p>
            </div>
          </div>
          <nav className="space-y-0.5 px-2 pb-6">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `block rounded-lg px-3 py-2 text-sm font-medium ${
                    isActive ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </aside>

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-20 flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3">
            <div className="flex items-center gap-2 md:hidden">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-900 text-xs font-bold text-white">
                R
              </span>
              <span className="text-sm font-semibold">Admin</span>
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

          <div className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-2 py-1.5 md:hidden">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                    isActive ? "bg-brand-50 text-brand-700" : "text-slate-500"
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
