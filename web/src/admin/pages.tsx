import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { adminApi, dayLabel, money } from "../api";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBox,
  Input,
  Modal,
  PageLoader,
  SectionTitle,
  Select,
  Stat,
  Textarea,
  useFetch,
  useToast,
  Toast,
} from "../ui";

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */
function statusTone(status: string): "green" | "amber" | "red" | "slate" | "brand" {
  if (["approved", "published", "completed", "active", "licensed"].includes(status)) return "green";
  if (["pending", "queued", "running", "draft", "grace"].includes(status)) return "amber";
  if (["failed", "rejected", "blocked", "expired", "restricted", "archived"].includes(status)) return "red";
  return "slate";
}

function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="card overflow-x-auto p-0">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
          <tr>
            {head.map((cell) => (
              <th key={cell} className="px-4 py-2.5 font-semibold">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  );
}

function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-lg font-bold text-slate-900">{title}</h1>
        {subtitle ? <p className="text-xs text-slate-500">{subtitle}</p> : null}
      </div>
      {action}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Overview                                                            */
/* ------------------------------------------------------------------ */
export function OverviewPage() {
  const { data, error, loading, reload } = useFetch<any>(() => adminApi.get("/admin/overview"));
  if (loading && !data) return <PageLoader label="Loading overview" />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;

  return (
    <div className="space-y-5">
      <PageHeader title="Overview" subtitle="Content, learners and system health at a glance." />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Students" value={data.users} hint={`${data.active_users_24h} active in 24h`} />
        <Stat label="Approved MCQs" value={data.approved_questions} tone="brand" />
        <Stat label="Pending reviews" value={data.pending_reviews} tone="amber" />
        <Stat label="Active tests" value={data.active_tests} />
        <Stat label="Submitted attempts" value={data.submitted_attempts} />
        <Stat label="Open reports" value={data.open_reports} tone={data.open_reports ? "amber" : "slate"} />
        <Stat label="AI engine" value={data.ai.configured ? "Live" : "Rules"} hint={data.ai.provider} />
        <Stat label="Telegram storage" value={data.telegram_storage_enabled ? "On" : "Off"} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <SectionTitle title="Review queue" action={<Link to="/admin/review" className="text-xs font-semibold text-brand-600">Open</Link>} />
          {data.pending_review_items.length ? (
            <ul className="space-y-2">
              {data.pending_review_items.map((item: any) => (
                <li key={item.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs">
                  <span className="text-slate-600">{item.reason}</span>
                  <span className="font-mono text-[10px] text-slate-400">{item.question_id.slice(0, 8)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-400">Nothing pending 🎉</p>
          )}
        </Card>

        <Card>
          <SectionTitle title="Recent imports" action={<Link to="/admin/imports" className="text-xs font-semibold text-brand-600">All</Link>} />
          {data.recent_imports.length ? (
            <ul className="space-y-2 text-xs">
              {data.recent_imports.map((job: any) => (
                <li key={job.id} className="flex items-center justify-between">
                  <span className="font-mono text-slate-500">{job.id.slice(0, 8)}</span>
                  <Badge tone={statusTone(job.status)}>{job.status}</Badge>
                  <span className="text-slate-400">{dayLabel(job.created_at)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-400">No imports yet.</p>
          )}
        </Card>
      </div>

      {data.failed_jobs.length ? (
        <Card className="border-rose-200 bg-rose-50">
          <SectionTitle title="Failed jobs" />
          {data.failed_jobs.map((job: any) => (
            <p key={job.id} className="text-xs text-rose-700">
              {job.id.slice(0, 8)} — {job.error}
            </p>
          ))}
        </Card>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Questions                                                           */
/* ------------------------------------------------------------------ */
type Option = { key: string; text: string };

export function QuestionsPage() {
  const [status, setStatus] = useState("approved");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const { data, error, loading, reload } = useFetch<any>(
    () => adminApi.get(`/admin/questions?status=${status}&search=${encodeURIComponent(query)}&page_size=50`),
    [status, query]
  );
  const subjects = useFetch<any>(() => adminApi.get("/admin/subjects"));
  const { toast, show } = useToast();

  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    subject_id: "",
    chapter_id: "",
    stem: "",
    difficulty: "medium",
    explanation: "",
    options: ["", "", "", ""] as string[],
    correct: "A",
    status: "draft",
  });
  const [busy, setBusy] = useState(false);

  const selectedSubject = subjects.data?.subjects.find((subject: any) => subject.id === form.subject_id);

  const create = async () => {
    setBusy(true);
    try {
      const options: Option[] = form.options
        .map((text, index) => ({ key: String.fromCharCode(65 + index), text: text.trim() }))
        .filter((option) => option.text);
      await adminApi.post("/admin/questions", {
        subject_id: form.subject_id,
        chapter_id: form.chapter_id || null,
        stem: form.stem,
        difficulty: form.difficulty,
        options,
        correct_keys: [form.correct],
        explanation: form.explanation || null,
        status: form.status,
      });
      show("Question created");
      setOpen(false);
      setForm({ ...form, stem: "", explanation: "", options: ["", "", "", ""] });
      reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Question bank"
        subtitle="Every published MCQ keeps provenance and version history."
        action={<Button onClick={() => setOpen(true)}>New question</Button>}
      />

      <div className="flex flex-wrap gap-2">
        <Select value={status} onChange={(event) => setStatus(event.target.value)} className="w-40">
          {["approved", "draft", "restricted", "archived", "rejected"].map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </Select>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            setQuery(search);
          }}
          className="flex flex-1 gap-2"
        >
          <input className="input" placeholder="Search question text…" value={search} onChange={(event) => setSearch(event.target.value)} />
          <Button type="submit" variant="secondary">
            Search
          </Button>
        </form>
      </div>

      {error ? <ErrorBox message={error} /> : null}

      {loading && !data ? (
        <PageLoader />
      ) : data?.items.length ? (
        <Table head={["Question", "Subject / chapter", "Difficulty", "Status", "Source", ""]}>
          {data.items.map((question: any) => (
            <tr key={question.id} className="align-top hover:bg-slate-50">
              <td className="max-w-md px-4 py-3">
                <p className="line-clamp-2 text-slate-800">{question.stem}</p>
                <p className="mt-0.5 font-mono text-[10px] text-slate-400">{question.id.slice(0, 8)} · v{question.version}</p>
              </td>
              <td className="px-4 py-3 text-xs text-slate-500">
                {question.subject_name}
                <br />
                {question.chapter_name || "—"}
              </td>
              <td className="px-4 py-3">
                <Badge tone="slate">{question.difficulty}</Badge>
              </td>
              <td className="px-4 py-3">
                <Badge tone={statusTone(question.status)}>{question.status}</Badge>
                {question.is_ai_generated ? <Badge tone="brand">AI</Badge> : null}
              </td>
              <td className="px-4 py-3 text-[11px] text-slate-500">{question.source_title || "—"}</td>
              <td className="px-4 py-3 text-right">
                <div className="flex justify-end gap-1">
                  {question.status !== "archived" ? (
                    <button
                      className="text-xs font-semibold text-rose-600"
                      onClick={async () => {
                        await adminApi.post(`/admin/questions/${question.id}/archive`);
                        show("Question archived");
                        reload();
                      }}
                    >
                      Archive
                    </button>
                  ) : null}
                </div>
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <EmptyState title="No questions match" body="Create one or import a reviewed PDF." />
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="New question" wide>
        <div className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <Select
              label="Subject"
              value={form.subject_id}
              onChange={(event) => setForm({ ...form, subject_id: event.target.value, chapter_id: "" })}
            >
              <option value="">Select</option>
              {(subjects.data?.subjects || []).map((subject: any) => (
                <option key={subject.id} value={subject.id}>
                  {subject.name}
                </option>
              ))}
            </Select>
            <Select
              label="Chapter"
              value={form.chapter_id}
              onChange={(event) => setForm({ ...form, chapter_id: event.target.value })}
            >
              <option value="">Unassigned</option>
              {(selectedSubject?.chapters || []).map((chapter: any) => (
                <option key={chapter.id} value={chapter.id}>
                  {chapter.name}
                </option>
              ))}
            </Select>
          </div>
          <Textarea label="Question stem" value={form.stem} onChange={(event) => setForm({ ...form, stem: event.target.value })} />
          <div className="grid gap-2 sm:grid-cols-2">
            {form.options.map((option, index) => (
              <Input
                key={index}
                label={`Option ${String.fromCharCode(65 + index)}`}
                value={option}
                onChange={(event) => {
                  const options = [...form.options];
                  options[index] = event.target.value;
                  setForm({ ...form, options });
                }}
              />
            ))}
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <Select label="Correct" value={form.correct} onChange={(event) => setForm({ ...form, correct: event.target.value })}>
              {["A", "B", "C", "D"].map((key) => (
                <option key={key}>{key}</option>
              ))}
            </Select>
            <Select label="Difficulty" value={form.difficulty} onChange={(event) => setForm({ ...form, difficulty: event.target.value })}>
              {["easy", "medium", "hard"].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </Select>
            <Select label="Status" value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}>
              <option value="draft">Draft (review)</option>
              <option value="approved">Approved</option>
            </Select>
          </div>
          <Textarea
            label="Explanation"
            value={form.explanation}
            onChange={(event) => setForm({ ...form, explanation: event.target.value })}
          />
          <Button onClick={create} loading={busy} className="w-full">
            Create question
          </Button>
        </div>
      </Modal>

      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Review queue                                                        */
/* ------------------------------------------------------------------ */
export function ReviewPage() {
  const { data, error, loading, reload } = useFetch<any>(() => adminApi.get("/admin/review-queue"));
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const { toast, show } = useToast();

  const decide = async (id: string, action: "approve" | "reject") => {
    setBusy(id + action);
    try {
      await adminApi.post(`/admin/reviews/${id}/${action}`, { notes: notes || null });
      show(action === "approve" ? "Question approved" : "Question rejected");
      setNotes("");
      reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Review queue" subtitle="Approve only after verifying the answer, explanation and rights." />
      {error ? <ErrorBox message={error} /> : null}
      {loading && !data ? (
        <PageLoader />
      ) : data?.items.length ? (
        <div className="space-y-3">
          {data.items.map((item: any) => (
            <Card key={item.id}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone="amber">{item.reason}</Badge>
                  <span className="text-[11px] text-slate-400">
                    {item.question.subject_name} · {item.question.chapter_name || "—"}
                  </span>
                  {item.question.is_ai_generated ? <Badge tone="brand">AI-generated</Badge> : null}
                </div>
                <span className="font-mono text-[10px] text-slate-400">{item.id.slice(0, 8)}</span>
              </div>
              <p className="mt-2 whitespace-pre-wrap text-sm text-slate-800">{item.question.stem}</p>
              <div className="mt-2 grid gap-1 sm:grid-cols-2">
                {item.question.options.map((option: any) => (
                  <div
                    key={option.key}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs ${
                      item.question.correct_keys.includes(option.key)
                        ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                        : "border-slate-100 text-slate-600"
                    }`}
                  >
                    <span className="font-bold">{option.key}. </span>
                    {option.text}
                  </div>
                ))}
              </div>
              {item.question.explanation ? (
                <p className="mt-2 rounded-lg bg-slate-50 p-2 text-xs text-slate-600">{item.question.explanation}</p>
              ) : null}
              <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                <input
                  className="input"
                  placeholder="Reviewer notes (optional)"
                  value={notes}
                  onChange={(event) => setNotes(event.target.value)}
                />
                <div className="flex gap-2">
                  <Button
                    onClick={() => decide(item.id, "approve")}
                    loading={busy === item.id + "approve"}
                    disabled={!item.question.correct_keys?.length}
                  >
                    Approve
                  </Button>
                  <Button variant="danger" onClick={() => decide(item.id, "reject")} loading={busy === item.id + "reject"}>
                    Reject
                  </Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      ) : (
        <EmptyState title="Review queue is clear" body="New imports and AI drafts will appear here." />
      )}
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Sources                                                             */
/* ------------------------------------------------------------------ */
export function SourcesPage() {
  const { data, error, loading, reload } = useFetch<any>(() => adminApi.get("/admin/sources"));
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    name: "",
    owner: "",
    url: "",
    source_type: "pyq_pdf",
    license_id: "",
    permission_status: "pending",
    evidence_ref: "",
    notes: "",
  });
  const [busy, setBusy] = useState(false);
  const { toast, show } = useToast();

  const create = async () => {
    setBusy(true);
    try {
      await adminApi.post("/admin/sources", { ...form, permitted_actions: [] });
      show("Source registered");
      setOpen(false);
      reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const updatePermission = async (source: any, status: string) => {
    try {
      await adminApi.patch(`/admin/sources/${source.id}/permissions`, {
        permission_status: status,
        permitted_actions: status === "approved" || status === "licensed"
          ? ["display", "extraction", "modification"]
          : [],
        evidence_ref: source.evidence_ref || "Updated in admin portal",
      });
      show("Permission updated");
      reload();
    } catch (err) {
      show((err as Error).message, "red");
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Content sources"
        subtitle="New sources stay pending until rights are recorded. Nothing imports without permission."
        action={<Button onClick={() => setOpen(true)}>Register source</Button>}
      />
      {error ? <ErrorBox message={error} /> : null}
      {loading && !data ? (
        <PageLoader />
      ) : (
        <Table head={["Source", "Type", "Licence", "Permission", "Evidence", ""]}>
          {data.sources.map((source: any) => (
            <tr key={source.id} className="hover:bg-slate-50">
              <td className="px-4 py-3">
                <p className="font-medium text-slate-800">{source.name}</p>
                <p className="text-[11px] text-slate-400">{source.owner || "—"}</p>
              </td>
              <td className="px-4 py-3 text-xs uppercase text-slate-500">{source.source_type}</td>
              <td className="px-4 py-3 text-xs text-slate-500">{source.license_id || "—"}</td>
              <td className="px-4 py-3">
                <Badge tone={statusTone(source.permission_status)}>{source.permission_status}</Badge>
              </td>
              <td className="max-w-[220px] px-4 py-3 text-[11px] text-slate-500">{source.evidence_ref || "—"}</td>
              <td className="px-4 py-3">
                <select
                  className="input py-1 text-xs"
                  value={source.permission_status}
                  onChange={(event) => updatePermission(source, event.target.value)}
                >
                  {["pending", "approved", "licensed", "restricted", "blocked", "expired"].map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </td>
            </tr>
          ))}
        </Table>
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="Register content source">
        <div className="space-y-3">
          <Input label="Name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
          <Input label="Owner" value={form.owner} onChange={(event) => setForm({ ...form, owner: event.target.value })} />
          <Input label="URL" value={form.url} onChange={(event) => setForm({ ...form, url: event.target.value })} />
          <div className="grid gap-2 sm:grid-cols-2">
            <Select label="Type" value={form.source_type} onChange={(event) => setForm({ ...form, source_type: event.target.value })}>
              {["pyq_pdf", "github", "student", "official", "licensed", "other"].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </Select>
            <Select
              label="Permission"
              value={form.permission_status}
              onChange={(event) => setForm({ ...form, permission_status: event.target.value })}
            >
              {["pending", "approved", "licensed", "restricted", "blocked"].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </Select>
          </div>
          <Input label="Licence id" value={form.license_id} onChange={(event) => setForm({ ...form, license_id: event.target.value })} />
          <Input
            label="Evidence reference"
            value={form.evidence_ref}
            placeholder="Contract / terms URL / permission email"
            onChange={(event) => setForm({ ...form, evidence_ref: event.target.value })}
          />
          <Textarea label="Notes" value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} />
          <Button onClick={create} loading={busy} className="w-full">
            Register
          </Button>
        </div>
      </Modal>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Imports                                                             */
/* ------------------------------------------------------------------ */
function DatasetIngestPanel() {
  const status = useFetch<any>(() => adminApi.get("/admin/ingest/status"));
  const { toast, show } = useToast();
  const [busy, setBusy] = useState(false);
  const [limit, setLimit] = useState("0");

  const running = Boolean(status.data?.running);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => status.reload(), 5000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  const start = async (path: string, body?: Record<string, unknown>) => {
    setBusy(true);
    try {
      const result = await adminApi.post<any>(path, body);
      show(
        result.started
          ? "Import started — counts refresh every 5 seconds"
          : result.detail || "Nothing to do",
        result.started ? "green" : "amber",
      );
      status.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const bySource = Object.entries(status.data?.by_source || {});

  return (
    <Card>
      <SectionTitle
        title="Bulk import from open datasets"
        action={
          <Badge tone={running ? "amber" : "green"}>{running ? "importing…" : "idle"}</Badge>
        }
      />
      <p className="mb-3 text-xs text-slate-500">
        Pulls science and medical MCQs from <strong>MMLU</strong> (MIT licence, Hugging Face) with the
        dataset, config and row index stored on every question, so anything off-syllabus can be archived.
        Imports are idempotent: a question already in the bank is skipped.
      </p>

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Live questions" value={status.data?.total ?? "—"} />
        <Stat label="Approved" value={status.data?.by_status?.approved ?? 0} tone="green" />
        <Stat label="Drafts" value={status.data?.by_status?.draft ?? 0} tone="amber" />
        <Stat label="Sources" value={bySource.length} />
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <label className="w-40">
          <span className="label">Rows per config</span>
          <Input
            type="number"
            min={0}
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          />
          <span className="text-[10px] text-slate-400">0 = everything available</span>
        </label>
        <Button
          onClick={() => start("/admin/ingest/mmlu", { preset: "neet_core", limit_per_config: Number(limit) || 0 })}
          disabled={busy || running}
        >
          Import NEET core set
        </Button>
        <Button variant="secondary" onClick={() => start("/admin/ingest/topup")} disabled={busy || running}>
          Top up to target
        </Button>
        <Button variant="ghost" onClick={status.reload} disabled={busy}>
          Refresh
        </Button>
      </div>

      <div className="mt-3 space-y-1 text-xs text-slate-500">
        {bySource.map(([name, count]) => (
          <div key={name} className="flex justify-between gap-2">
            <span className="truncate">{name}</span>
            <span className="tabular">{String(count)}</span>
          </div>
        ))}
        {status.data?.last_job ? (
          <p className="pt-1 text-slate-400">
            Last job {status.data.last_job.status} ·{" "}
            {status.data.last_job.stats?.created ?? 0} created ·{" "}
            {status.data.last_job.stats?.duplicates ?? 0} duplicates
            {status.data.last_job.error ? ` · ${status.data.last_job.error}` : ""}
          </p>
        ) : null}
      </div>
      {toast}
    </Card>
  );
}


export function ImportsPage() {
  const sources = useFetch<any>(() => adminApi.get("/admin/sources"));
  const subjects = useFetch<any>(() => adminApi.get("/admin/subjects"));
  const jobs = useFetch<any>(() => adminApi.get("/admin/imports"));
  const { toast, show } = useToast();

  const [sourceId, setSourceId] = useState("");
  const [subjectId, setSubjectId] = useState("");
  const [chapterId, setChapterId] = useState("");
  const [autoPublish, setAutoPublish] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const [processJob, setProcessJob] = useState<any>(null);
  const [processForm, setProcessForm] = useState({ source_id: "", subject_id: "", chapter_id: "" });

  const selectedSubject = subjects.data?.subjects.find((subject: any) => subject.id === (subjectId || processForm.subject_id));

  const upload = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!file || !sourceId || !subjectId) {
      show("Choose a file, source and subject", "red");
      return;
    }
    const form = new FormData();
    form.append("file", file);
    form.append("source_id", sourceId);
    form.append("subject_id", subjectId);
    if (chapterId) form.append("chapter_id", chapterId);
    form.append("auto_publish", String(autoPublish));
    setBusy(true);
    try {
      const result = await adminApi.upload<any>("/admin/imports/pdf", form);
      show(`Import finished: ${result.stats?.created ?? 0} questions drafted`);
      setFile(null);
      jobs.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const process = async () => {
    if (!processJob) return;
    setBusy(true);
    try {
      const query = new URLSearchParams({
        source_id: processForm.source_id,
        subject_id: processForm.subject_id,
        ...(processForm.chapter_id ? { chapter_id: processForm.chapter_id } : {}),
      });
      await adminApi.post(`/admin/imports/${processJob.id}/process?${query.toString()}`);
      show("Import processed");
      setProcessJob(null);
      jobs.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Imports" subtitle="Fill the bank from open datasets, or turn authorised PDFs into reviewed questions." />

      <DatasetIngestPanel />

      <Card>
        <SectionTitle title="Upload authorized PDF" />
        <form onSubmit={upload} className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <Select label="Source" value={sourceId} onChange={(event) => setSourceId(event.target.value)}>
              <option value="">Select source</option>
              {(sources.data?.sources || []).map((source: any) => (
                <option key={source.id} value={source.id}>
                  {source.name} ({source.permission_status})
                </option>
              ))}
            </Select>
            <Select label="Subject" value={subjectId} onChange={(event) => { setSubjectId(event.target.value); setChapterId(""); }}>
              <option value="">Select subject</option>
              {(subjects.data?.subjects || []).map((subject: any) => (
                <option key={subject.id} value={subject.id}>
                  {subject.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <Select label="Chapter" value={chapterId} onChange={(event) => setChapterId(event.target.value)}>
              <option value="">Unassigned</option>
              {(selectedSubject?.chapters || []).map((chapter: any) => (
                <option key={chapter.id} value={chapter.id}>
                  {chapter.name}
                </option>
              ))}
            </Select>
            <label className="block">
              <span className="label">PDF file</span>
              <input
                type="file"
                accept="application/pdf"
                onChange={(event) => setFile(event.target.files?.[0] || null)}
                className="input py-2"
              />
            </label>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input type="checkbox" checked={autoPublish} onChange={(event) => setAutoPublish(event.target.checked)} />
            Auto-publish questions whose answer key was detected (not recommended)
          </label>
          <Button type="submit" loading={busy}>
            Upload & extract
          </Button>
          <p className="text-[11px] text-slate-400">
            Imports are rejected unless the source permission is approved/licensed. Duplicate files are detected by
            SHA-256.
          </p>
        </form>
      </Card>

      {jobs.error ? <ErrorBox message={jobs.error} /> : null}
      {jobs.data ? (
        <Table head={["Job", "Document", "Status", "Result", "Created", ""]}>
          {jobs.data.imports.map((job: any) => (
            <tr key={job.id} className="hover:bg-slate-50">
              <td className="px-4 py-3 font-mono text-[11px] text-slate-500">{job.id.slice(0, 8)}</td>
              <td className="px-4 py-3 text-xs">
                {job.document ? (
                  <>
                    <p className="font-medium text-slate-700">{job.document.filename}</p>
                    <p className="text-[10px] text-slate-400">
                      {job.document.page_count} pages · {job.document.telegram_file_id ? "Telegram stored" : "local ref"}
                    </p>
                  </>
                ) : (
                  "—"
                )}
              </td>
              <td className="px-4 py-3">
                <Badge tone={statusTone(job.status)}>{job.status}</Badge>
              </td>
              <td className="px-4 py-3 text-[11px] text-slate-500">
                {job.status === "failed" ? (
                  <span className="text-rose-600">{job.error_summary}</span>
                ) : (
                  <>
                    {job.stats?.created ?? 0} created · {job.stats?.flagged ?? 0} flagged · {job.stats?.duplicates ?? 0} dupes
                  </>
                )}
              </td>
              <td className="px-4 py-3 text-[11px] text-slate-400">{dayLabel(job.created_at)}</td>
              <td className="px-4 py-3 text-right">
                {job.status === "queued" && job.document ? (
                  <Button
                    variant="secondary"
                    className="px-2 py-1 text-xs"
                    onClick={() => {
                      setProcessJob(job);
                      setProcessForm({ source_id: "", subject_id: "", chapter_id: "" });
                    }}
                  >
                    Process
                  </Button>
                ) : null}
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <PageLoader />
      )}

      <Modal open={Boolean(processJob)} onClose={() => setProcessJob(null)} title="Process Telegram upload">
        <div className="space-y-3">
          <p className="text-xs text-slate-500">
            {processJob?.document?.filename} — choose where these questions belong.
          </p>
          <Select label="Source" value={processForm.source_id} onChange={(event) => setProcessForm({ ...processForm, source_id: event.target.value })}>
            <option value="">Select</option>
            {(sources.data?.sources || []).map((source: any) => (
              <option key={source.id} value={source.id}>
                {source.name} ({source.permission_status})
              </option>
            ))}
          </Select>
          <Select label="Subject" value={processForm.subject_id} onChange={(event) => setProcessForm({ ...processForm, subject_id: event.target.value, chapter_id: "" })}>
            <option value="">Select</option>
            {(subjects.data?.subjects || []).map((subject: any) => (
              <option key={subject.id} value={subject.id}>
                {subject.name}
              </option>
            ))}
          </Select>
          <Select label="Chapter" value={processForm.chapter_id} onChange={(event) => setProcessForm({ ...processForm, chapter_id: event.target.value })}>
            <option value="">Unassigned</option>
            {(selectedSubject?.chapters || []).map((chapter: any) => (
              <option key={chapter.id} value={chapter.id}>
                {chapter.name}
              </option>
            ))}
          </Select>
          <Button onClick={process} loading={busy} className="w-full">
            Run extraction
          </Button>
        </div>
      </Modal>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Tests                                                               */
/* ------------------------------------------------------------------ */
export function TestsPage() {
  const tests = useFetch<any>(() => adminApi.get("/admin/tests"));
  const bank = useFetch<any>(() => adminApi.get("/admin/questions?status=approved&page_size=100"));
  const { toast, show } = useToast();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    title: "",
    description: "",
    duration_minutes: 60,
    correct_marks: 4,
    negative_marks: 1,
    plan_code: "free",
    attempt_limit: 1,
    release_solutions: false,
    question_ids: [] as string[],
  });

  const create = async () => {
    setBusy(true);
    try {
      const created = await adminApi.post<any>("/admin/tests", { ...form, status: "draft" });
      await adminApi.post(`/admin/tests/${created.id}/publish`);
      show("Test created and published");
      setOpen(false);
      tests.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Test series"
        subtitle="Server-enforced timing, immutable attempt snapshots, configurable marking."
        action={<Button onClick={() => setOpen(true)}>New test</Button>}
      />
      {tests.error ? <ErrorBox message={tests.error} /> : null}
      {tests.data ? (
        tests.data.tests.length ? (
          <Table head={["Test", "Type", "Questions", "Duration", "Status", "Attempts", ""]}>
            {tests.data.tests.map((test: any) => (
              <tr key={test.id} className="hover:bg-slate-50">
                <td className="px-4 py-3">
                  <p className="font-medium text-slate-800">{test.title}</p>
                  <p className="text-[11px] text-slate-400">
                    +{test.correct_marks} / −{test.negative_marks} · {test.plan_code}
                  </p>
                </td>
                <td className="px-4 py-3 text-xs uppercase text-slate-500">{test.test_type}</td>
                <td className="px-4 py-3 text-xs tabular text-slate-600">{test.question_count}</td>
                <td className="px-4 py-3 text-xs tabular text-slate-600">{test.duration_minutes}m</td>
                <td className="px-4 py-3">
                  <Badge tone={statusTone(test.status)}>{test.status}</Badge>
                </td>
                <td className="px-4 py-3 text-xs tabular text-slate-600">{test.attempts}</td>
                <td className="px-4 py-3 text-right">
                  {test.status !== "published" ? (
                    <button
                      className="text-xs font-semibold text-brand-600"
                      onClick={async () => {
                        await adminApi.post(`/admin/tests/${test.id}/publish`);
                        tests.reload();
                      }}
                    >
                      Publish
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
          </Table>
        ) : (
          <EmptyState title="No tests yet" body="Create a chapter test from approved questions." />
        )
      ) : (
        <PageLoader />
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="Create test" wide>
        <div className="space-y-3">
          <Input label="Title" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
          <Textarea label="Description" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
          <div className="grid gap-2 sm:grid-cols-3">
            <Input
              label="Duration (min)"
              type="number"
              value={form.duration_minutes}
              onChange={(event) => setForm({ ...form, duration_minutes: Number(event.target.value) })}
            />
            <Input
              label="Correct marks"
              type="number"
              step="0.5"
              value={form.correct_marks}
              onChange={(event) => setForm({ ...form, correct_marks: Number(event.target.value) })}
            />
            <Input
              label="Negative marks"
              type="number"
              step="0.25"
              value={form.negative_marks}
              onChange={(event) => setForm({ ...form, negative_marks: Number(event.target.value) })}
            />
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            <Select label="Plan access" value={form.plan_code} onChange={(event) => setForm({ ...form, plan_code: event.target.value })}>
              <option value="free">Free</option>
              <option value="premium">Premium</option>
              <option value="pro">Pro</option>
            </Select>
            <Input
              label="Attempt limit"
              type="number"
              value={form.attempt_limit}
              onChange={(event) => setForm({ ...form, attempt_limit: Number(event.target.value) })}
            />
            <label className="flex items-end gap-2 pb-2 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={form.release_solutions}
                onChange={(event) => setForm({ ...form, release_solutions: event.target.checked })}
              />
              Release solutions
            </label>
          </div>

          <div>
            <span className="label">Questions ({form.question_ids.length} selected)</span>
            <div className="max-h-56 space-y-1 overflow-y-auto rounded-xl border border-slate-200 p-2">
              {(bank.data?.items || []).map((question: any) => (
                <label key={question.id} className="flex items-start gap-2 rounded-lg p-1.5 text-xs hover:bg-slate-50">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={form.question_ids.includes(question.id)}
                    onChange={(event) =>
                      setForm({
                        ...form,
                        question_ids: event.target.checked
                          ? [...form.question_ids, question.id]
                          : form.question_ids.filter((id) => id !== question.id),
                      })
                    }
                  />
                  <span className="line-clamp-2 text-slate-700">{question.stem}</span>
                </label>
              ))}
            </div>
          </div>
          <Button onClick={create} loading={busy} className="w-full" disabled={!form.title || !form.question_ids.length}>
            Create & publish
          </Button>
        </div>
      </Modal>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Plans & subscriptions                                               */
/* ------------------------------------------------------------------ */
export function PlansPage() {
  const plans = useFetch<any>(() => adminApi.get("/admin/plans"));
  const subs = useFetch<any>(() => adminApi.get("/admin/subscriptions"));
  const { toast, show } = useToast();
  const [editing, setEditing] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [grant, setGrant] = useState({ user_id: "", plan_code: "premium", days: "" });

  const savePlan = async () => {
    if (!editing) return;
    setBusy(true);
    try {
      await adminApi.patch(`/admin/plans/${editing.id}`, {
        code: editing.code,
        name: editing.name,
        price_cents: Number(editing.price_cents),
        currency: editing.currency,
        duration_days: Number(editing.duration_days),
        benefits: editing.benefits || [],
        limits: editing.limits || {},
        active: Boolean(editing.active),
        sort_order: Number(editing.sort_order || 0),
      });
      show("Plan updated");
      setEditing(null);
      plans.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const grantPlan = async () => {
    setBusy(true);
    try {
      const query = new URLSearchParams({ user_id: grant.user_id, plan_code: grant.plan_code });
      if (grant.days) query.set("days", grant.days);
      await adminApi.post(`/admin/subscriptions/grant?${query.toString()}`);
      show("Subscription granted");
      subs.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Plans & subscriptions" subtitle="Prices, limits and benefits are fully configurable." />

      {plans.data ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {plans.data.plans.map((plan: any) => (
            <Card key={plan.id} className="space-y-2">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-sm font-semibold">{plan.name}</p>
                  <p className="text-[11px] text-slate-400">{plan.code}</p>
                </div>
                <Badge tone={plan.active ? "green" : "slate"}>{plan.active ? "active" : "off"}</Badge>
              </div>
              <p className="text-xl font-bold tabular">{money(plan.price_cents, plan.currency)}</p>
              <p className="text-[11px] text-slate-500">
                {plan.duration_days} days · {plan.active_subscriptions} active
              </p>
              <Button variant="secondary" className="w-full px-2 py-1.5 text-xs" onClick={() => setEditing({ ...plan })}>
                Edit
              </Button>
            </Card>
          ))}
        </div>
      ) : (
        <PageLoader />
      )}

      <Card>
        <SectionTitle title="Grant a plan manually" />
        <div className="grid gap-2 sm:grid-cols-4">
          <Input label="User id" value={grant.user_id} onChange={(event) => setGrant({ ...grant, user_id: event.target.value })} />
          <Select label="Plan" value={grant.plan_code} onChange={(event) => setGrant({ ...grant, plan_code: event.target.value })}>
            {(plans.data?.plans || []).map((plan: any) => (
              <option key={plan.code} value={plan.code}>
                {plan.name}
              </option>
            ))}
          </Select>
          <Input label="Days (optional)" value={grant.days} onChange={(event) => setGrant({ ...grant, days: event.target.value })} />
          <div className="flex items-end">
            <Button onClick={grantPlan} loading={busy} className="w-full">
              Grant
            </Button>
          </div>
        </div>
        <p className="mt-2 text-[11px] text-slate-400">
          Use this for support cases and manual payments. Card data is never stored.
        </p>
      </Card>

      {subs.data ? (
        <Table head={["Learner", "Plan", "Status", "Start", "End"]}>
          {subs.data.subscriptions.map((sub: any) => (
            <tr key={sub.id}>
              <td className="px-4 py-3 text-xs">
                {sub.user.name} <span className="text-slate-400">({sub.user.telegram_id})</span>
              </td>
              <td className="px-4 py-3 text-xs">{sub.plan}</td>
              <td className="px-4 py-3">
                <Badge tone={statusTone(sub.status)}>{sub.status}</Badge>
              </td>
              <td className="px-4 py-3 text-[11px] text-slate-400">{sub.started_at?.slice(0, 10)}</td>
              <td className="px-4 py-3 text-[11px] text-slate-400">{sub.ends_at?.slice(0, 10)}</td>
            </tr>
          ))}
        </Table>
      ) : null}

      <Modal open={Boolean(editing)} onClose={() => setEditing(null)} title={`Edit ${editing?.name || "plan"}`}>
        {editing ? (
          <div className="space-y-3">
            <Input label="Name" value={editing.name} onChange={(event) => setEditing({ ...editing, name: event.target.value })} />
            <div className="grid gap-2 sm:grid-cols-2">
              <Input
                label="Price (cents)"
                type="number"
                value={editing.price_cents}
                onChange={(event) => setEditing({ ...editing, price_cents: event.target.value })}
              />
              <Input
                label="Duration (days)"
                type="number"
                value={editing.duration_days}
                onChange={(event) => setEditing({ ...editing, duration_days: event.target.value })}
              />
            </div>
            <Textarea
              label="Benefits (one per line)"
              value={(editing.benefits || []).join("\n")}
              onChange={(event) => setEditing({ ...editing, benefits: event.target.value.split("\n").filter(Boolean) })}
            />
            <label className="flex items-center gap-2 text-xs text-slate-600">
              <input type="checkbox" checked={Boolean(editing.active)} onChange={(event) => setEditing({ ...editing, active: event.target.checked })} />
              Plan is purchasable
            </label>
            <Button onClick={savePlan} loading={busy} className="w-full">
              Save plan
            </Button>
          </div>
        ) : null}
      </Modal>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Users                                                               */
/* ------------------------------------------------------------------ */
export function UsersPage() {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const users = useFetch<any>(() => adminApi.get(`/admin/users?search=${encodeURIComponent(query)}&limit=100`), [query]);
  const { toast, show } = useToast();

  const toggle = async (user: any) => {
    try {
      await adminApi.patch(`/admin/users/${user.id}?is_active=${!user.is_active}`);
      show(user.is_active ? "User suspended" : "User reactivated");
      users.reload();
    } catch (err) {
      show((err as Error).message, "red");
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Students" subtitle="Support view only. Suspensions are audited." />
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setQuery(search);
        }}
        className="flex gap-2"
      >
        <input className="input" placeholder="Search name, username or Telegram id" value={search} onChange={(event) => setSearch(event.target.value)} />
        <Button type="submit" variant="secondary">
          Search
        </Button>
      </form>

      {users.data ? (
        <Table head={["Learner", "Telegram", "Timezone", "Status", "Joined", ""]}>
          {users.data.users.map((user: any) => (
            <tr key={user.id}>
              <td className="px-4 py-3 text-sm text-slate-800">{user.first_name} {user.last_name || ""}</td>
              <td className="px-4 py-3 text-xs text-slate-500">
                {user.username ? `@${user.username}` : user.telegram_id || "—"}
              </td>
              <td className="px-4 py-3 text-xs text-slate-500">{user.timezone}</td>
              <td className="px-4 py-3">
                <Badge tone={user.is_active ? "green" : "red"}>{user.is_active ? "active" : "suspended"}</Badge>
              </td>
              <td className="px-4 py-3 text-[11px] text-slate-400">{dayLabel(user.created_at)}</td>
              <td className="px-4 py-3 text-right">
                <button className="text-xs font-semibold text-slate-600" onClick={() => toggle(user)}>
                  {user.is_active ? "Suspend" : "Reactivate"}
                </button>
              </td>
            </tr>
          ))}
        </Table>
      ) : (
        <PageLoader />
      )}
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Difficulty insights                                                 */
/* ------------------------------------------------------------------ */
export function InsightsPage() {
  const { data, error, loading, reload } = useFetch<any>(() => adminApi.get("/admin/question-difficulty-insights"));
  const [editing, setEditing] = useState<any>(null);
  const [decision, setDecision] = useState({ difficulty: "medium", reason: "" });
  const [busy, setBusy] = useState(false);
  const { toast, show } = useToast();

  const submit = async (value: "accept" | "reject" | "more_review") => {
    if (!editing) return;
    setBusy(true);
    try {
      await adminApi.post(`/admin/questions/${editing.question_id}/difficulty-review`, {
        decision: value,
        difficulty: value === "accept" ? decision.difficulty : null,
        reason: decision.reason || null,
      });
      show("Difficulty review recorded");
      setEditing(null);
      reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Difficulty insights" subtitle="Compare expert difficulty with student feedback and measured performance." />
      {error ? <ErrorBox message={error} /> : null}
      {loading && !data ? (
        <PageLoader />
      ) : (
        <Table head={["Question", "Expert", "Perceived", "Correct rate", "Median time", "Flag", ""]}>
          {data.insights.map((row: any) => (
            <tr key={row.question_id} className="hover:bg-slate-50">
              <td className="max-w-sm px-4 py-3">
                <p className="line-clamp-2 text-xs text-slate-700">{row.stem}</p>
                <p className="text-[10px] text-slate-400">{row.subject} · {row.chapter}</p>
              </td>
              <td className="px-4 py-3">
                <Badge tone="slate">{row.expert_difficulty}</Badge>
              </td>
              <td className="px-4 py-3 text-xs tabular text-slate-600">
                {row.rating_count ? row.average_rating : "—"}
                <span className="ml-1 text-[10px] text-slate-400">({row.rating_count})</span>
              </td>
              <td className="px-4 py-3 text-xs tabular text-slate-600">
                {row.measured_correct_rate == null ? "—" : `${Math.round(row.measured_correct_rate * 100)}%`}
              </td>
              <td className="px-4 py-3 text-xs tabular text-slate-600">
                {row.median_time_seconds ? `${Math.round(row.median_time_seconds)}s` : "—"}
              </td>
              <td className="px-4 py-3 text-[10px] text-amber-600">{row.flag || ""}</td>
              <td className="px-4 py-3 text-right">
                <button
                  className="text-xs font-semibold text-brand-600"
                  onClick={() => {
                    setEditing(row);
                    setDecision({ difficulty: row.expert_difficulty, reason: "" });
                  }}
                >
                  Review
                </button>
              </td>
            </tr>
          ))}
        </Table>
      )}

      <Modal open={Boolean(editing)} onClose={() => setEditing(null)} title="Difficulty review">
        {editing ? (
          <div className="space-y-3">
            <p className="text-xs text-slate-600">{editing.stem}</p>
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-xl bg-slate-50 p-2 text-xs">
                <p className="font-semibold">Expert</p>
                <p>{editing.expert_difficulty}</p>
              </div>
              <div className="rounded-xl bg-slate-50 p-2 text-xs">
                <p className="font-semibold">Perceived</p>
                <p>{editing.rating_count ? `${editing.average_rating} (${editing.rating_count} ratings)` : "No ratings"}</p>
              </div>
            </div>
            <Select label="New difficulty" value={decision.difficulty} onChange={(event) => setDecision({ ...decision, difficulty: event.target.value })}>
              {["easy", "medium", "hard"].map((value) => (
                <option key={value}>{value}</option>
              ))}
            </Select>
            <Input label="Reason" value={decision.reason} onChange={(event) => setDecision({ ...decision, reason: event.target.value })} />
            <div className="flex flex-wrap gap-2">
              <Button loading={busy} onClick={() => submit("accept")}>
                Accept change
              </Button>
              <Button variant="secondary" loading={busy} onClick={() => submit("more_review")}>
                More review
              </Button>
              <Button variant="ghost" loading={busy} onClick={() => submit("reject")}>
                Reject suggestion
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* System, audit, announcements, community                              */
/* ------------------------------------------------------------------ */
export function SystemPage() {
  const system = useFetch<any>(() => adminApi.get("/admin/system"));
  const logs = useFetch<any>(() => adminApi.get("/admin/audit-logs?limit=100"));
  const announcements = useFetch<any>(() => adminApi.get("/admin/announcements"));
  const community = useFetch<any>(() => adminApi.get("/admin/community-submissions"));
  const { toast, show } = useToast();
  const [form, setForm] = useState({ title: "", body: "" });
  const [busy, setBusy] = useState(false);

  const postAnnouncement = async () => {
    setBusy(true);
    try {
      await adminApi.post("/admin/announcements", form);
      show("Announcement published");
      setForm({ title: "", body: "" });
      announcements.reload();
    } catch (err) {
      show((err as Error).message, "red");
    } finally {
      setBusy(false);
    }
  };

  const reviewSubmission = async (id: string, action: "approve" | "reject") => {
    try {
      await adminApi.post(`/admin/community-submissions/${id}/${action}`, { notes: null });
      show(`Submission ${action}d`);
      community.reload();
    } catch (err) {
      show((err as Error).message, "red");
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader title="System & audit" subtitle="Operational health, audit trail and learner-facing notices." />

      {system.data ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Environment" value={system.data.environment} />
          <Stat label="Questions" value={system.data.questions} />
          <Stat label="Users" value={system.data.users} />
          <Stat label="Failed jobs" value={system.data.jobs.failed} tone={system.data.jobs.failed ? "amber" : "slate"} />
          <Stat label="AI mode" value={system.data.ai.mode} hint={system.data.ai.model || ""} />
          <Stat label="Rate limiting" value="in-process" hint="Redis for multi-instance" />
          <Stat label="Webhook secret" value={system.data.webhook_secret_configured ? "Set" : "Missing"} />
          <Stat label="Telegram storage" value={system.data.telegram_storage.enabled ? "On" : "Off"} />
        </div>
      ) : (
        <PageLoader />
      )}

      <Card>
        <SectionTitle title="Publish announcement" />
        <div className="space-y-2">
          <Input label="Title" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
          <Textarea label="Body" value={form.body} onChange={(event) => setForm({ ...form, body: event.target.value })} />
          <Button onClick={postAnnouncement} loading={busy} disabled={!form.title || !form.body}>
            Publish
          </Button>
        </div>
        {announcements.data?.announcements.length ? (
          <div className="mt-4 space-y-2 border-t border-slate-100 pt-3">
            {announcements.data.announcements.slice(0, 5).map((item: any) => (
              <div key={item.id}>
                <p className="text-sm font-medium text-slate-700">{item.title}</p>
                <p className="text-xs text-slate-500">{item.body}</p>
              </div>
            ))}
          </div>
        ) : null}
      </Card>

      <Card>
        <SectionTitle title="Community submissions" />
        {community.data?.submissions.length ? (
          <div className="space-y-3">
            {community.data.submissions.map((submission: any) => (
              <div key={submission.id} className="rounded-xl border border-slate-200 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs text-slate-400">
                    {submission.submitter.name} · {dayLabel(submission.created_at)} · declaration{" "}
                    {submission.declaration_version}
                  </p>
                  <div className="flex gap-1">
                    <Button className="px-2 py-1 text-xs" onClick={() => reviewSubmission(submission.id, "approve")}>
                      Approve
                    </Button>
                    <Button variant="danger" className="px-2 py-1 text-xs" onClick={() => reviewSubmission(submission.id, "reject")}>
                      Reject
                    </Button>
                  </div>
                </div>
                <p className="mt-1 text-sm text-slate-800">{submission.payload?.stem}</p>
                <div className="mt-1 flex flex-wrap gap-1">
                  {(submission.payload?.options || []).map((option: any) => (
                    <span key={option.key} className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                      {option.key}. {option.text}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate-400">No pending submissions.</p>
        )}
      </Card>

      <Card>
        <SectionTitle title="Audit log" />
        {logs.data ? (
          <div className="max-h-80 divide-y divide-slate-100 overflow-y-auto text-xs">
            {logs.data.logs.map((log: any) => (
              <div key={log.id} className="flex items-center justify-between gap-3 py-2">
                <div>
                  <p className="font-medium text-slate-700">{log.action}</p>
                  <p className="text-[10px] text-slate-400">
                    {log.target || "—"} · actor {log.actor_id?.slice(0, 8) || "system"}
                  </p>
                </div>
                <span className="text-[10px] text-slate-400">{new Date(log.created_at).toLocaleString()}</span>
              </div>
            ))}
          </div>
        ) : (
          <PageLoader />
        )}
      </Card>
      {toast ? <Toast message={toast.message} tone={toast.tone} /> : null}
    </div>
  );
}
