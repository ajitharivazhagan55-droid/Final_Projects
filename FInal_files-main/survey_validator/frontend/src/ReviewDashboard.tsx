import { useCallback, useEffect, useState } from "react";

type ReviewItem = {
  template_id: number;
  version: string;
  status: string;
  survey: {
    id: number;
    name: string;
    survey_version: string;
    effective_date: string | null;
  };
  analyst: string;
  submitted_at: string;
  scenario_count: number;
  open_exceptions: number;
  blocking_exceptions: number;
  decision: { decision: string; comment: string; decided_at: string } | null;
};

type ReviewStats = {
  pending_reviews: number;
  blocking_exceptions: number;
  completed_reviews: number;
  rejected_reviews: number;
};

async function reviewApi<T>(): Promise<T> {
  const response = await fetch("/api/reviews/queue", { credentials: "include" });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error ?? `Request failed (${response.status})`);
  return data as T;
}

export function ReviewDashboard({
  onOpen,
}: {
  onOpen: (uploadId: number, templateId: number) => void;
}) {
  const [pending, setPending] = useState<ReviewItem[]>([]);
  const [history, setHistory] = useState<ReviewItem[]>([]);
  const [stats, setStats] = useState<ReviewStats>({
    pending_reviews: 0,
    blocking_exceptions: 0,
    completed_reviews: 0,
    rejected_reviews: 0,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadQueue = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await reviewApi<{
        pending: ReviewItem[];
        history: ReviewItem[];
        stats: ReviewStats;
      }>();
      setPending(result.pending);
      setHistory(result.history);
      setStats(result.stats);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load reviews");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  return (
    <div className="review-dashboard">
      {error && <p className="notice error" role="alert">{error}</p>}
      <section className="admin-stats" aria-label="Reviewer workload">
        <article className="admin-stat"><span>Pending reviews</span><strong>{loading ? "…" : stats.pending_reviews}</strong></article>
        <article className="admin-stat"><span>Blocking findings</span><strong>{loading ? "…" : stats.blocking_exceptions}</strong></article>
        <article className="admin-stat"><span>Completed by me</span><strong>{loading ? "…" : stats.completed_reviews}</strong></article>
        <article className="admin-stat"><span>Rejected by me</span><strong>{loading ? "…" : stats.rejected_reviews}</strong></article>
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">INDEPENDENT REVIEW</p><h2>Pending submissions</h2></div>
          <button className="button secondary compact" onClick={() => void loadQueue()} disabled={loading}>Refresh</button>
        </div>
        <div className="review-queue">
          {pending.map((item) => (
            <article className="review-queue-item" key={item.template_id}>
              <div className="review-queue-info">
                <span className="document-status">{item.status}</span>
                <h3>{item.survey.survey_version || item.survey.name} · v{item.version}</h3>
                <p>{item.survey.name} · submitted by {item.analyst}</p>
                <small>{item.scenario_count} scenarios · {item.open_exceptions} open findings · {item.blocking_exceptions} blocking</small>
              </div>
              <div className="review-queue-action">
                <time>{new Date(item.submitted_at).toLocaleString()}</time>
                <button className="button primary compact" onClick={() => onOpen(item.survey.id, item.template_id)}>Review submission</button>
              </div>
            </article>
          ))}
          {!loading && pending.length === 0 && <p className="empty-row">No submissions are waiting for review.</p>}
        </div>
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">DECISION RECORD</p><h2>My recent reviews</h2></div>
          <span className="count-badge">{history.length}</span>
        </div>
        <div className="review-queue">
          {history.map((item) => (
            <article className="review-queue-item" key={item.template_id}>
              <div className="review-queue-info">
                <span className={`document-status ${item.decision?.decision === "Rejected" ? "status-pending" : ""}`}>{item.decision?.decision ?? item.status}</span>
                <h3>{item.survey.survey_version || item.survey.name} · v{item.version}</h3>
                <p>{item.analyst} · {item.decision?.comment ?? "No decision comment"}</p>
              </div>
              <div className="review-queue-action">
                <time>{item.decision ? new Date(item.decision.decided_at).toLocaleString() : ""}</time>
                <button className="button secondary compact" onClick={() => onOpen(item.survey.id, item.template_id)}>View record</button>
              </div>
            </article>
          ))}
          {!loading && history.length === 0 && <p className="empty-row">Your review history will appear here.</p>}
        </div>
      </section>
    </div>
  );
}
