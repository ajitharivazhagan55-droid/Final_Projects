import { useCallback, useEffect, useState } from "react";

type Submission = {
  template_id: number;
  version: string;
  status: string;
  created_at: string | null;
  analyst: string;
  correction_comment: string | null;
  survey: {
    id: number;
    name: string;
    survey_version: string;
    effective_date: string | null;
    scenario_count: number;
  };
  decision: {
    decision: string;
    comment: string;
    decided_at: string;
  } | null;
};

async function loadSubmissions() {
  const response = await fetch("/api/submissions", { credentials: "include" });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? `Request failed (${response.status})`);
  return data as { submissions: Submission[] };
}

export function SubmissionTracker({
  onOpen,
}: {
  onOpen: (uploadId: number, templateId: number) => void;
}) {
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await loadSubmissions();
      setSubmissions(result.submissions);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load submissions");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const corrections = submissions.filter((item) => item.status === "Correction Requested");
  return (
    <div className="submission-tracker">
      {error && <p className="notice error" role="alert">{error}</p>}
      <section className="admin-stats" aria-label="My submission summary">
        <article className="admin-stat"><span>All versions</span><strong>{loading ? "…" : submissions.length}</strong></article>
        <article className="admin-stat"><span>Needs correction</span><strong>{loading ? "…" : corrections.length}</strong></article>
        <article className="admin-stat"><span>Awaiting review</span><strong>{loading ? "…" : submissions.filter((item) => item.status === "Ready for Review").length}</strong></article>
        <article className="admin-stat"><span>Approved</span><strong>{loading ? "…" : submissions.filter((item) => item.status === "Approved").length}</strong></article>
      </section>
      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">ANALYST WORKSPACE</p><h2>My submissions and corrections</h2></div>
          <button className="button secondary compact" onClick={() => void refresh()} disabled={loading}>Refresh</button>
        </div>
        <div className="submission-list">
          {submissions.map((item) => (
            <article className="submission-row" key={item.template_id}>
              <div className="submission-main">
                <span className={`document-status ${item.status === "Rejected" ? "status-pending" : ""}`}>{item.status}</span>
                <h3>{item.survey.survey_version || item.survey.name} · v{item.version}</h3>
                <p>{item.survey.name} · {item.survey.scenario_count} scenarios</p>
                {item.correction_comment && <blockquote><strong>Reviewer feedback:</strong> {item.correction_comment}</blockquote>}
                {item.decision && <p className="submission-decision">{item.decision.decision}: {item.decision.comment}</p>}
              </div>
              <div className="submission-actions">
                <time>{item.created_at ? new Date(item.created_at).toLocaleString() : "Date unavailable"}</time>
                <button className="button secondary compact" onClick={() => onOpen(item.survey.id, item.template_id)}>
                  {item.status === "Correction Requested" ? "Work on correction" : "Open submission"}
                </button>
                {item.status === "Approved" && <a className="button primary compact" href={`/api/templates/${item.template_id}/report`}>Download final report</a>}
              </div>
            </article>
          ))}
          {!loading && submissions.length === 0 && <p className="empty-row">No submissions yet. Generate a report and submit it for review from a survey packet.</p>}
        </div>
      </section>
    </div>
  );
}
