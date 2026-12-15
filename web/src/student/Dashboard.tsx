import React from "react";
import { Link } from "react-router-dom";
import { api, formatDuration, formatSeconds } from "../api";
import { Badge, BarChart, Card, EmptyState, ProgressBar, Ring, SectionTitle, Stat, useFetch } from "../ui";

export default function Dashboard() {
  const { data, error, loading, reload } = useFetch<any>(() => api.get("/dashboard"));

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="h-28 animate-pulse rounded-2xl bg-slate-200" />
        <div className="grid grid-cols-2 gap-3">
          {[0, 1, 2, 3].map((index) => (
            <div key={index} className="h-24 animate-pulse rounded-2xl bg-slate-200" />
          ))}
        </div>
      </div>
    );
  }
  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
        {error}
        <button onClick={reload} className="ml-2 font-semibold underline">
          Retry
        </button>
      </div>
    );
  }

  const today = data.today;
  const totals = data.overview;
  const streak = data.streak;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";

  return (
    <div className="space-y-5">
      <section className="leather relative overflow-hidden rounded-3xl border border-[#0a1730] p-5 text-white">
        <img
          src="/logo.jpg"
          alt=""
          aria-hidden
          className="pointer-events-none absolute -right-10 -top-10 h-44 w-44 rounded-full opacity-[0.14] blur-[0.5px]"
        />
        <div className="relative flex items-start justify-between gap-4">
          <div>
            <p className="text-sm text-brand-100/90">{greeting},</p>
            <h1 className="font-display text-2xl font-semibold drop-shadow-[0_1px_1px_rgba(0,0,0,.45)]">
              {data.user.first_name}
            </h1>
            <p className="mt-1 text-xs text-brand-100/80">
              {data.entitlements.plan_name} plan · {data.entitlements.daily_questions_remaining ?? "∞"} questions left
              today
            </p>
          </div>
          <div className="rounded-2xl border border-white/15 bg-white/10 p-3 shadow-[inset_0_1px_0_rgba(255,255,255,.25)]">
            <Ring value={today.progress} size={68} label="goal" />
          </div>
        </div>
        <div className="brass-rule relative my-3" />
        <div className="relative grid grid-cols-3 gap-2 text-center text-xs">
          <div className="rounded-xl border border-white/10 bg-white/10 p-2 shadow-[inset_0_1px_0_rgba(255,255,255,.2)]">
            <p className="display-numeral text-lg font-bold">{today.questions}/{today.goal}</p>
            <p className="text-brand-100/80">Today</p>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/10 p-2 shadow-[inset_0_1px_0_rgba(255,255,255,.2)]">
            <p className="display-numeral text-lg font-bold">{streak.current_streak}🔥</p>
            <p className="text-brand-100/80">Day streak</p>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/10 p-2 shadow-[inset_0_1px_0_rgba(255,255,255,.2)]">
            <p className="display-numeral text-lg font-bold">{totals.accuracy}%</p>
            <p className="text-brand-100/80">Accuracy</p>
          </div>
        </div>
      </section>

      <section>
        <SectionTitle title="Quick actions" />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            { to: "/app/practice", label: "Practice", hint: "Chapter MCQs", tone: "bg-brand-50 text-brand-700" },
            { to: "/app/tests", label: "Test series", hint: "Timed mocks", tone: "bg-emerald-50 text-emerald-700" },
            { to: "/app/analytics", label: "Analytics", hint: "Weak topics", tone: "bg-amber-50 text-amber-700" },
            { to: "/app/bookmarks", label: "Revision", hint: "Bookmarked", tone: "bg-sky-50 text-sky-700" },
          ].map((item) => (
            <Link
              key={item.to}
              to={item.to}
              className={`card p-4 transition active:translate-y-[1px] ${item.tone}`}
            >
              <p className="font-display text-sm font-semibold">{item.label}</p>
              <p className="text-xs opacity-70">{item.hint}</p>
            </Link>
          ))}
        </div>
      </section>

      <section className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Attempted" value={totals.questions_attempted} hint="Questions" />
        <Stat label="Accuracy" value={`${totals.accuracy}%`} tone="green" hint={`${totals.correct} correct`} />
        <Stat label="Tests" value={totals.tests_completed} tone="brand" hint="Completed" />
        <Stat label="Time" value={formatDuration(totals.time_spent_seconds)} hint="Studied" />
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <SectionTitle title="Subject progress" action={<Link to="/app/practice" className="text-xs font-semibold text-brand-600">Practice</Link>} />
          <div className="space-y-3">
            {data.subjects.map((subject: any) => (
              <div key={subject.id}>
                <div className="mb-1 flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-700">{subject.name}</span>
                  <span className="text-slate-400">
                    {subject.attempted ? `${subject.accuracy}% · ${subject.attempted} q` : "Not started"}
                  </span>
                </div>
                <ProgressBar value={subject.accuracy} tone={subject.accuracy >= 60 ? "green" : "amber"} />
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <SectionTitle title="Activity" action={<span className="text-xs text-slate-400">Last 30 days</span>} />
          <BarChart data={data.trend} valueKey="questions" labelKey="date" height={130} />
          <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
            <span>{data.trend.reduce((sum: number, row: any) => sum + row.questions, 0)} questions in window</span>
            <Link to="/app/analytics" className="font-semibold text-brand-600">
              Details
            </Link>
          </div>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <SectionTitle title="Recommended revision" />
          {data.weak_chapters.length === 0 ? (
            <EmptyState
              title="No weak chapters yet"
              body={data.insufficient_data ? "Answer at least 5 questions so we can spot patterns." : "Keep practising to build a topic picture."}
              action={<Link to="/app/practice" className="btn-primary">Start practice</Link>}
            />
          ) : (
            <div className="space-y-2">
              {data.weak_chapters.map((chapter: any) => (
                <div key={chapter.chapter_id} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                  <div>
                    <p className="text-sm font-medium text-slate-700">{chapter.name}</p>
                    <p className="text-[11px] text-slate-400">{chapter.attempted} attempted</p>
                  </div>
                  <Badge tone={chapter.accuracy < 40 ? "red" : "amber"}>{chapter.accuracy}%</Badge>
                </div>
              ))}
              <Link to="/app/analytics" className="mt-2 block text-xs font-semibold text-brand-600">
                See full analytics →
              </Link>
            </div>
          )}
        </Card>

        <div className="space-y-4">
          <Card>
            <SectionTitle
              title="Weekly leaderboard"
              action={<Link to="/app/leaderboard" className="text-xs font-semibold text-brand-600">View</Link>}
            />
            <div className="flex items-end justify-between">
              <div>
                <p className="text-3xl font-bold tabular text-brand-600">
                  {data.leaderboard.rank ? `#${data.leaderboard.rank}` : "—"}
                </p>
                <p className="text-xs text-slate-500">{data.leaderboard.points} points this week</p>
              </div>
              <Badge tone={data.leaderboard.opted_in ? "green" : "slate"}>
                {data.leaderboard.opted_in ? "Public" : "Private"}
              </Badge>
            </div>
            {!data.leaderboard.opted_in ? (
              <p className="mt-2 text-[11px] text-slate-400">
                You are not listed publicly. Enable participation in Profile to appear on the board.
              </p>
            ) : null}
          </Card>

          <Card>
            <SectionTitle title="Achievements" action={<Link to="/app/profile" className="text-xs font-semibold text-brand-600">All</Link>} />
            <p className="text-sm text-slate-600">
              {data.achievements.unlocked} of {data.achievements.total} unlocked
            </p>
            <ProgressBar value={(data.achievements.unlocked / Math.max(1, data.achievements.total)) * 100} />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {data.achievements.recent.length ? (
                data.achievements.recent.map((item: any) => <Badge key={item.code} tone="brand">{item.title}</Badge>)
              ) : (
                <span className="text-xs text-slate-400">Answer questions to unlock badges</span>
              )}
            </div>
          </Card>
        </div>
      </div>

      {data.announcements.length ? (
        <Card>
          <SectionTitle title="Announcements" />
          <div className="space-y-3">
            {data.announcements.map((item: any) => (
              <div key={item.id}>
                <p className="text-sm font-semibold text-slate-800">{item.title}</p>
                <p className="text-xs text-slate-500">{item.body}</p>
              </div>
            ))}
          </div>
        </Card>
      ) : null}

      {data.recent_attempts.length ? (
        <Card>
          <SectionTitle title="Recent activity" />
          <div className="divide-y divide-slate-100">
            {data.recent_attempts.slice(0, 5).map((attempt: any) => (
              <Link
                key={attempt.attempt_id}
                to={`/app/result/${attempt.attempt_id}`}
                className="flex items-center justify-between py-2.5 text-sm"
              >
                <div>
                  <p className="font-medium text-slate-700">{attempt.title}</p>
                  <p className="text-[11px] text-slate-400">
                    {attempt.kind} · {attempt.correct_count}✔ {attempt.incorrect_count}✘
                  </p>
                </div>
                <span className="tabular text-slate-500">
                  {attempt.score}/{attempt.max_score}
                </span>
              </Link>
            ))}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
