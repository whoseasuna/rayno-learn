import React, { useEffect, useState } from "react";
import { api, money } from "../api";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Input,
  PageLoader,
  ProgressBar,
  SectionTitle,
  Select,
  Textarea,
  useFetch,
  useToast,
  Toast,
} from "../ui";

export default function ProfilePage() {
  const { data, error, loading, reload } = useFetch<any>(() => api.get("/auth/me"));
  const plans = useFetch<any>(() => api.get("/plans"));
  const streak = useFetch<any>(() => api.get("/streaks/me"));
  const achievements = useFetch<any>(() => api.get("/achievements/me"));
  const prefs = useFetch<any>(() => api.get("/leaderboards/preferences"));
  const subjects = useFetch<any>(() => api.get("/subjects"));

  const [goal, setGoal] = useState<number>(30);
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [optedIn, setOptedIn] = useState(false);
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const { toast, show } = useToast();

  const [submission, setSubmission] = useState({
    subject_id: "",
    stem: "",
    options: ["", "", "", ""],
    correct: "A",
    explanation: "",
    source_note: "",
    declaration: false,
  });

  useEffect(() => {
    if (data?.user) {
      setGoal(data.user.daily_goal || 30);
      setTimezone(data.user.timezone || "Asia/Kolkata");
    }
  }, [data]);
  useEffect(() => {
    if (prefs.data) {
      setOptedIn(Boolean(prefs.data.opted_in));
      setDisplayName(prefs.data.display_name || "");
    }
  }, [prefs.data]);

  if (loading && !data) return <PageLoader label="Loading profile" />;
  if (error) return <div className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</div>;

  const user = data.user;
  const ent = data.entitlements;

  const saveProfile = async () => {
    setBusy(true);
    try {
      await api.patch("/me", { daily_goal: goal, timezone });
      show("Profile updated");
      reload();
      streak.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const savePrivacy = async () => {
    setBusy(true);
    try {
      await api.patch("/leaderboards/preferences", { opted_in: optedIn, display_name: displayName || null });
      show("Privacy updated");
      prefs.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const submitQuestion = async () => {
    const options = submission.options
      .map((text, index) => ({ key: String.fromCharCode(65 + index), text: text.trim() }))
      .filter((option) => option.text);
    if (!submission.subject_id || !submission.stem.trim() || options.length < 2) {
      show("Add a subject, question and at least two options", "red");
      return;
    }
    setBusy(true);
    try {
      await api.post("/community-submissions", {
        subject_id: submission.subject_id,
        stem: submission.stem,
        options,
        correct_keys: [submission.correct],
        explanation: submission.explanation || null,
        source_note: submission.source_note || null,
        declaration: submission.declaration,
      });
      show("Submitted for moderation");
      setSubmission({ ...submission, stem: "", options: ["", "", "", ""], explanation: "", declaration: false });
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-600 text-lg font-bold text-white">
          {(user.first_name || "R")[0]}
        </div>
        <div>
          <h1 className="text-lg font-bold">{user.first_name} {user.last_name || ""}</h1>
          <p className="text-xs text-slate-500">
            {user.username ? `@${user.username}` : `Telegram ${user.telegram_id}`} · {ent.plan_name}
          </p>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <SectionTitle title="Daily goal & timezone" />
          <div className="space-y-3">
            <Input
              label="Daily question goal"
              type="number"
              min={5}
              max={200}
              value={goal}
              onChange={(event) => setGoal(Number(event.target.value))}
            />
            <Input label="Timezone" value={timezone} onChange={(event) => setTimezone(event.target.value)} />
            <Button onClick={saveProfile} loading={busy}>
              Save changes
            </Button>
          </div>
        </Card>

        <Card>
          <SectionTitle title="Streak" />
          {streak.data ? (
            <>
              <div className="flex items-end gap-4">
                <div>
                  <p className="text-3xl font-bold tabular text-brand-600">{streak.data.current_streak}🔥</p>
                  <p className="text-xs text-slate-500">current streak</p>
                </div>
                <div>
                  <p className="text-xl font-bold tabular">{streak.data.longest_streak}</p>
                  <p className="text-xs text-slate-500">longest</p>
                </div>
              </div>
              <p className="mt-3 text-xs text-slate-500">
                {streak.data.today_questions} / {streak.data.daily_goal} questions today
              </p>
              <ProgressBar value={(streak.data.today_questions / streak.data.daily_goal) * 100} />
              <div className="mt-3 flex flex-wrap gap-1">
                {streak.data.calendar.slice(0, 21).reverse().map((day: any) => (
                  <span
                    key={day.date}
                    title={`${day.date}: ${day.points} points`}
                    className={`h-4 w-4 rounded ${day.qualifying ? "bg-emerald-400" : "bg-slate-200"}`}
                  />
                ))}
              </div>
              <p className="mt-2 text-[11px] text-slate-400">Study days are counted from eligible answers, not app opens.</p>
            </>
          ) : (
            <div className="h-24 animate-pulse rounded-xl bg-slate-100" />
          )}
        </Card>
      </div>

      <Card>
        <SectionTitle title="Leaderboard privacy" />
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={optedIn} onChange={(event) => setOptedIn(event.target.checked)} />
          Show me on public leaderboards
        </label>
        <Input
          className="mt-2"
          label="Display name (optional)"
          value={displayName}
          placeholder="e.g. Aspirant_2027"
          onChange={(event) => setDisplayName(event.target.value)}
        />
        <p className="mt-1 text-[11px] text-slate-400">
          If you stay private, your entries appear as “Learner XXXX”. Your real name is never exposed.
        </p>
        <Button className="mt-3" variant="secondary" onClick={savePrivacy} loading={busy}>
          Save privacy
        </Button>
      </Card>

      <Card>
        <SectionTitle title="Achievements" />
        {achievements.data ? (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {achievements.data.achievements.map((item: any) => (
              <div
                key={item.code}
                className={`rounded-xl border p-3 ${item.unlocked ? "border-brand-200 bg-brand-50" : "border-slate-200 bg-white opacity-70"}`}
              >
                <p className="text-sm font-semibold text-slate-800">{item.title}</p>
                <p className="text-[11px] text-slate-500">{item.description}</p>
                {item.unlocked ? <Badge tone="brand">Unlocked</Badge> : <Badge tone="slate">Locked</Badge>}
              </div>
            ))}
          </div>
        ) : (
          <div className="h-20 animate-pulse rounded-xl bg-slate-100" />
        )}
      </Card>

      <Card>
        <SectionTitle title="Plans" />
        <div className="grid gap-2 sm:grid-cols-2">
          {(plans.data?.plans || []).map((plan: any) => (
            <div
              key={plan.id}
              className={`rounded-xl border p-3 ${
                plan.code === ent.plan_code ? "border-brand-400 bg-brand-50" : "border-slate-200"
              }`}
            >
              <div className="flex items-center justify-between">
                <p className="text-sm font-semibold">{plan.name}</p>
                {plan.code === ent.plan_code ? <Badge tone="brand">Current</Badge> : null}
              </div>
              <p className="mt-1 text-lg font-bold tabular">{money(plan.price_cents, plan.currency)}</p>
              <p className="text-[11px] text-slate-500">{plan.duration_days} days</p>
              <ul className="mt-2 space-y-0.5 text-[11px] text-slate-600">
                {(plan.benefits || []).map((benefit: string) => (
                  <li key={benefit}>· {benefit}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        {ent.subscription ? (
          <p className="mt-3 text-xs text-slate-500">
            Active until {ent.subscription.ends_at?.slice(0, 10) || "—"}. Contact support to renew or cancel.
          </p>
        ) : (
          <p className="mt-3 text-xs text-slate-500">
            Payments are not enabled in this deployment. An admin can grant a plan manually.
          </p>
        )}
      </Card>

      <Card>
        <SectionTitle title="Contribute a question" />
        <p className="mb-3 text-xs text-slate-500">
          Submit an original MCQ. It stays private until a reviewer approves it.
        </p>
        <div className="space-y-2">
          <Select
            label="Subject"
            value={submission.subject_id}
            onChange={(event) => setSubmission({ ...submission, subject_id: event.target.value })}
          >
            <option value="">Select subject</option>
            {(subjects.data?.subjects || []).map((subject: any) => (
              <option key={subject.id} value={subject.id}>
                {subject.name}
              </option>
            ))}
          </Select>
          <Textarea
            label="Question"
            value={submission.stem}
            onChange={(event) => setSubmission({ ...submission, stem: event.target.value })}
          />
          <div className="grid grid-cols-2 gap-2">
            {submission.options.map((option, index) => (
              <Input
                key={index}
                label={`Option ${String.fromCharCode(65 + index)}`}
                value={option}
                onChange={(event) => {
                  const options = [...submission.options];
                  options[index] = event.target.value;
                  setSubmission({ ...submission, options });
                }}
              />
            ))}
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <Select
              label="Correct option"
              value={submission.correct}
              onChange={(event) => setSubmission({ ...submission, correct: event.target.value })}
            >
              {["A", "B", "C", "D"].map((key) => (
                <option key={key} value={key}>
                  {key}
                </option>
              ))}
            </Select>
            <Input
              label="Source note (optional)"
              value={submission.source_note}
              onChange={(event) => setSubmission({ ...submission, source_note: event.target.value })}
            />
          </div>
          <Textarea
            label="Explanation (optional)"
            value={submission.explanation}
            onChange={(event) => setSubmission({ ...submission, explanation: event.target.value })}
          />
          <label className="flex items-start gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={submission.declaration}
              onChange={(event) => setSubmission({ ...submission, declaration: event.target.checked })}
            />
            I confirm this question is my original work and I have the right to share it with Rayno Learn.
          </label>
          <Button onClick={submitQuestion} loading={busy}>
            Submit for review
          </Button>
        </div>
      </Card>

      <Card>
        <SectionTitle title="Account" />
        <Button
          variant="secondary"
          onClick={() => {
            localStorage.removeItem("rayno_token");
            window.location.reload();
          }}
        >
          Sign out
        </Button>
        <p className="mt-2 text-[11px] text-slate-400">
          Need your data deleted? Contact support from the Telegram bot.
        </p>
      </Card>

      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}
