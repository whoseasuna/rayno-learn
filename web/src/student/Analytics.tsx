import React from "react";
import { Link } from "react-router-dom";
import { api, formatDuration } from "../api";
import { Badge, BarChart, Card, EmptyState, ProgressBar, SectionTitle, Stat, useFetch } from "../ui";

export default function AnalyticsPage() {
  const { data, error, loading } = useFetch<any>(() => api.get("/analytics/overview"));

  if (loading) return <div className="h-40 animate-pulse rounded-2xl bg-slate-200" />;
  if (error) return <div className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</div>;

  const totals = data.totals;
  const attempted = totals.questions_attempted;

  return (
    <div className="space-y-5">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-bold">Analytics</h1>
          <p className="text-sm text-slate-500">Built from your verified attempts only.</p>
        </div>
        <Badge tone={data.analytics_level === "full" ? "green" : "slate"}>{data.analytics_level} analytics</Badge>
      </div>

      {data.insufficient_data ? (
        <EmptyState
          title="Not enough data yet"
          body="Answer at least a few questions so trends and weak chapters become meaningful."
          action={<Link to="/app/practice" className="btn-primary">Start practice</Link>}
        />
      ) : null}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Attempted" value={attempted} />
        <Stat label="Accuracy" value={`${totals.accuracy}%`} tone="green" />
        <Stat label="Correct" value={totals.correct} hint={`${totals.incorrect} wrong`} />
        <Stat label="Time" value={formatDuration(totals.time_spent_seconds)} />
      </div>

      <Card>
        <SectionTitle title="Activity trend" />
        <BarChart data={data.trend} valueKey="questions" labelKey="date" height={140} />
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <SectionTitle title="Subject accuracy" />
          <div className="space-y-3">
            {data.subjects.map((subject: any) => (
              <div key={subject.subject_id}>
                <div className="mb-1 flex justify-between text-xs">
                  <span className="font-medium text-slate-700">{subject.name}</span>
                  <span className="text-slate-400">
                    {subject.attempted ? `${subject.accuracy}% · ${subject.attempted}` : "No data"}
                  </span>
                </div>
                <ProgressBar value={subject.accuracy} tone={subject.accuracy >= 60 ? "green" : "amber"} />
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <SectionTitle title="Weakest chapters" />
          {data.weak_chapters.length ? (
            <div className="space-y-2">
              {data.weak_chapters.map((chapter: any) => (
                <div key={chapter.chapter_id} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2 text-sm">
                  <span className="text-slate-700">{chapter.name}</span>
                  <span className="tabular text-xs text-slate-500">
                    {chapter.accuracy}% of {chapter.attempted}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-400">Answer at least 3 questions in a chapter to see this.</p>
          )}
        </Card>
      </div>

      <Card>
        <SectionTitle title="Strongest chapters" />
        {data.strong_chapters.length ? (
          <div className="grid gap-2 sm:grid-cols-3">
            {data.strong_chapters.map((chapter: any) => (
              <div key={chapter.chapter_id} className="rounded-xl bg-emerald-50 p-3">
                <p className="text-xs font-semibold text-emerald-800">{chapter.name}</p>
                <p className="text-[11px] text-emerald-700">
                  {chapter.accuracy}% · {chapter.attempted} attempted
                </p>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400">Keep practising to build strengths.</p>
        )}
      </Card>

      <Card>
        <SectionTitle title="Recent attempts" />
        {data.recent_attempts.length ? (
          <div className="divide-y divide-slate-100">
            {data.recent_attempts.map((attempt: any) => (
              <Link key={attempt.attempt_id} to={`/app/result/${attempt.attempt_id}`} className="flex items-center justify-between py-2 text-sm">
                <div>
                  <p className="font-medium text-slate-700">{attempt.title}</p>
                  <p className="text-[11px] text-slate-400">
                    {attempt.correct_count}✔ {attempt.incorrect_count}✘ {attempt.submitted_at?.slice(0, 10)}
                  </p>
                </div>
                <span className="tabular text-slate-500">
                  {attempt.score}/{attempt.max_score}
                </span>
              </Link>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400">No submitted attempts yet.</p>
        )}
      </Card>
    </div>
  );
}
