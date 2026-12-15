import React, { useState } from "react";
import { api } from "../api";
import { Badge, Card, ErrorBox, useFetch, EmptyState } from "../ui";

const PERIODS = [
  { value: "daily", label: "Daily" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
  { value: "alltime", label: "All time" },
];

export default function LeaderboardPage() {
  const [period, setPeriod] = useState("weekly");
  const [category, setCategory] = useState<"overall" | "tests">("overall");
  const { data, error, loading } = useFetch<any>(
    () => api.get(`/leaderboards?period=${period}&category=${category}`),
    [period, category]
  );

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold">Leaderboard</h1>
        <p className="text-sm text-slate-500">
          Points reward accuracy and consistency. Test scores are ranked separately from practice XP.
        </p>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {PERIODS.map((item) => (
          <button
            key={item.value}
            onClick={() => setPeriod(item.value)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              period === item.value ? "bg-brand-600 text-white" : "border border-slate-200 bg-white text-slate-600"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <div className="flex gap-1.5">
        {(["overall", "tests"] as const).map((value) => (
          <button
            key={value}
            onClick={() => setCategory(value)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              category === value ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600"
            }`}
          >
            {value === "overall" ? "Practice points" : "Verified test scores"}
          </button>
        ))}
      </div>

      {error ? <ErrorBox message={error} /> : null}

      {data ? (
        <>
          <Card className="flex items-center justify-between bg-brand-50">
            <div>
              <p className="text-xs uppercase text-brand-700">Your position</p>
              <p className="text-2xl font-bold text-brand-700 tabular">
                {data.me.rank ? `#${data.me.rank}` : "Unranked"}
              </p>
            </div>
            <div className="text-right text-xs text-brand-700">
              <p className="font-semibold tabular">{data.me.points} points</p>
              <p>{data.me.total_participants} participants</p>
            </div>
          </Card>

          {loading ? (
            <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />
          ) : data.entries.length === 0 ? (
            <EmptyState title="No entries yet" body="Be the first to earn points this period." />
          ) : (
            <Card className="p-0">
              <div className="divide-y divide-slate-100">
                {data.entries.map((entry: any) => (
                  <div
                    key={entry.rank}
                    className={`flex items-center gap-3 px-4 py-3 ${entry.is_me ? "bg-brand-50/60" : ""}`}
                  >
                    <span
                      className={`flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold ${
                        entry.rank === 1
                          ? "bg-amber-100 text-amber-700"
                          : entry.rank === 2
                            ? "bg-slate-200 text-slate-700"
                            : entry.rank === 3
                              ? "bg-orange-100 text-orange-700"
                              : "bg-slate-100 text-slate-500"
                      }`}
                    >
                      {entry.rank}
                    </span>
                    <div className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-100 text-xs font-bold text-brand-700">
                      {entry.avatar}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-800">
                        {entry.name}
                        {entry.is_me ? <span className="ml-1 text-[10px] text-brand-600">(you)</span> : null}
                      </p>
                      <p className="text-[11px] text-slate-400">
                        {category === "tests" ? `${entry.verified_score} test marks` : `${entry.points} points`}
                      </p>
                    </div>
                    {entry.points ? <Badge tone="brand">{entry.points} pts</Badge> : null}
                  </div>
                ))}
              </div>
            </Card>
          )}

          <p className="text-center text-[11px] text-slate-400">
            Leaderboards are motivation, not a measure of NEET readiness. Opt out any time in Profile.
          </p>
        </>
      ) : (
        <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />
      )}
    </div>
  );
}
