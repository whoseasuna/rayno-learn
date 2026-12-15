import React, { createContext, useContext, useEffect, useState } from "react";

/* ------------------------------------------------------------------ */
/* Small reusable UI primitives shared by the student app and admin    */
/* ------------------------------------------------------------------ */

export function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`card p-4 ${className}`}>{children}</div>;
}

export function SectionTitle({ title, action }: { title: string; action?: React.ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-2 border-b border-[#e2d6c0] pb-2">
      <h2 className="font-display text-[13px] font-semibold uppercase tracking-[0.16em] text-slate-600">
        {title}
      </h2>
      {action}
    </div>
  );
}

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  loading?: boolean;
};

export function Button({ variant = "primary", loading, children, className = "", ...rest }: ButtonProps) {
  const cls =
    variant === "primary"
      ? "btn-primary"
      : variant === "secondary"
        ? "btn-secondary"
        : variant === "danger"
          ? "btn-danger"
          : "btn-ghost";
  return (
    <button className={`${cls} ${className}`} {...rest} disabled={rest.disabled || loading}>
      {loading ? <Spinner size={16} /> : null}
      {children}
    </button>
  );
}

export function Spinner({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className="animate-spin" aria-label="Loading">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" fill="none" opacity="0.2" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" fill="none" strokeLinecap="round" />
    </svg>
  );
}

export function PageLoader({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex min-h-[40vh] flex-col items-center justify-center gap-3 text-slate-500">
      <Spinner size={26} />
      <p className="text-sm">{label}…</p>
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
      <p>{message}</p>
      {onRetry ? (
        <button onClick={onRetry} className="mt-2 font-semibold underline">
          Try again
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-300 bg-white/60 p-6 text-center">
      <p className="text-sm font-semibold text-slate-700">{title}</p>
      {body ? <p className="mt-1 text-xs text-slate-500">{body}</p> : null}
      {action ? <div className="mt-3">{action}</div> : null}
    </div>
  );
}

export function Badge({
  children,
  tone = "slate",
}: {
  children: React.ReactNode;
  tone?: "slate" | "green" | "amber" | "red" | "brand";
}) {
  const tones: Record<string, string> = {
    slate: "bg-slate-100 text-slate-600",
    green: "bg-emerald-100 text-emerald-700",
    amber: "bg-amber-100 text-amber-700",
    red: "bg-rose-100 text-rose-700",
    brand: "bg-brand-100 text-brand-700",
  };
  return <span className={`badge ${tones[tone]}`}>{children}</span>;
}

export function ProgressBar({ value, tone = "brand" }: { value: number; tone?: "brand" | "green" | "amber" }) {
  const fills: Record<string, string> = {
    brand: "bg-gradient-to-b from-brand-400 to-brand-700",
    green: "bg-gradient-to-b from-emerald-400 to-emerald-700",
    amber: "bg-gradient-to-b from-brass-300 to-brass-700",
  };
  return (
    <div className="progress-track">
      <div
        className={`progress-fill ${fills[tone]}`}
        style={{ width: `${Math.min(100, Math.max(0, value))}%` }}
      />
    </div>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "slate",
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: "slate" | "brand" | "green" | "amber";
}) {
  const colors = {
    slate: "text-slate-900",
    brand: "text-brand-600",
    green: "text-emerald-600",
    amber: "text-amber-600",
  };
  return (
    <div className="card relative overflow-hidden p-4">
      <span className="absolute inset-x-0 top-0 h-[3px] bg-gradient-to-r from-transparent via-brass-400/70 to-transparent" />
      <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">{label}</p>
      <p className={`display-numeral mt-1 text-2xl font-bold ${colors[tone]}`}>{value}</p>
      {hint ? <p className="mt-0.5 text-[11px] text-slate-400">{hint}</p> : null}
    </div>
  );
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement> & { label?: string }) {
  const { label, className = "", ...rest } = props;
  return (
    <label className="block">
      {label ? <span className="label">{label}</span> : null}
      <input className={`input ${className}`} {...rest} />
    </label>
  );
}

export function Textarea(props: React.TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: string }) {
  const { label, className = "", ...rest } = props;
  return (
    <label className="block">
      {label ? <span className="label">{label}</span> : null}
      <textarea className={`input min-h-[90px] ${className}`} {...rest} />
    </label>
  );
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement> & { label?: string }) {
  const { label, className = "", children, ...rest } = props;
  return (
    <label className="block">
      {label ? <span className="label">{label}</span> : null}
      <select className={`input ${className}`} {...rest}>
        {children}
      </select>
    </label>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#1b1409]/50 p-0 backdrop-blur-[2px] sm:items-center sm:p-6">
      <div
        className={`modal-sheet max-h-[92vh] w-full overflow-y-auto rounded-t-3xl p-5 sm:rounded-2xl ${
          wide ? "sm:max-w-3xl" : "sm:max-w-lg"
        }`}
      >
        <div className="mb-4 flex items-start justify-between gap-3">
          <h3 className="font-display text-lg font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100" aria-label="Close">
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Toast({ message, tone = "green" }: { message: string; tone?: "green" | "red" }) {
  return (
    <div
      className={`fixed bottom-24 left-1/2 z-[60] -translate-x-1/2 rounded-full border px-4 py-2 text-sm font-semibold text-white shadow-lg sm:bottom-8 ${
        tone === "green"
          ? "border-emerald-800 bg-gradient-to-b from-emerald-500 to-emerald-700"
          : "border-rose-900 bg-gradient-to-b from-rose-500 to-rose-700"
      }`}
    >
      {message}
    </div>
  );
}

export function useToast() {
  const [toast, setToast] = useState<{ message: string; tone: "green" | "red" } | null>(null);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 2800);
    return () => clearTimeout(timer);
  }, [toast]);
  return {
    toast,
    show: (message: string, tone: "green" | "red" = "green") => setToast({ message, tone }),
  };
}

/* ------------------------------------------------------------------ */
/* Minimal charts (no external chart dependency)                       */
/* ------------------------------------------------------------------ */
export function BarChart({
  data,
  height = 120,
  valueKey = "questions",
  labelKey = "date",
}: {
  data: Record<string, any>[];
  height?: number;
  valueKey?: string;
  labelKey?: string;
}) {
  if (!data.length) {
    return <p className="py-6 text-center text-xs text-slate-400">No activity yet</p>;
  }
  const max = Math.max(1, ...data.map((row) => Number(row[valueKey] || 0)));
  return (
    <div className="flex items-end gap-1 overflow-x-auto thin-scroll" style={{ height }}>
      {data.map((row, index) => {
        const value = Number(row[valueKey] || 0);
        const pct = (value / max) * 100;
        return (
          <div key={index} className="group flex min-w-[10px] flex-1 flex-col items-center justify-end gap-1">
            <div
              className="w-full rounded-t bg-brand-400 transition group-hover:bg-brand-500"
              style={{ height: `${Math.max(3, pct)}%` }}
              title={`${row[labelKey]}: ${value}`}
            />
          </div>
        );
      })}
    </div>
  );
}

export function Ring({ value, size = 76, label }: { value: number; size?: number; label?: string }) {
  const radius = (size - 8) / 2;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (Math.min(100, Math.max(0, value)) / 100) * circumference;
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90 drop-shadow-[0_1px_1px_rgba(255,255,255,0.7)]">
        <circle cx={size / 2} cy={size / 2} r={radius} stroke="#e3d7bf" strokeWidth="7" fill="none" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          stroke="#2453c7"
          strokeWidth="7"
          fill="none"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="display-numeral text-lg font-bold">{Math.round(value)}%</span>
        {label ? <span className="text-[10px] uppercase text-slate-400">{label}</span> : null}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Fetch hook                                                          */
/* ------------------------------------------------------------------ */
export function useFetch<T>(loader: () => Promise<T>, deps: React.DependencyList = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    loader()
      .then((result) => {
        if (active) {
          setData(result);
          setError(null);
        }
      })
      .catch((err: Error) => active && setError(err.message))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);

  return { data, error, loading, reload: () => setNonce((value) => value + 1) };
}

export const AuthContext = createContext<{ refresh: () => void }>({ refresh: () => {} });
export const useAuth = () => useContext(AuthContext);
