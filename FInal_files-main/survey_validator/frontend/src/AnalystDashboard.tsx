import { useCallback, useEffect, useState } from "react";

type DashboardStats = {
  survey_packets: number;
  documents_uploaded: number;
  documents_processed: number;
  scenarios_identified: number;
  successfully_rated_scenarios: number;
  open_exceptions: number;
  pending_approvals: number;
  processing_status: string;
};

type Activity = {
  id: number;
  action: string;
  actor: string;
  detail: string | null;
  entity_type: string;
  occurred_at: string;
};

type DashboardData = {
  stats: DashboardStats;
  recent_activity: Activity[];
};

export function AnalystDashboard({
  premiumIncreases,
  premiumDecreases,
}: {
  premiumIncreases: number;
  premiumDecreases: number;
}) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await fetch("/api/submissions/dashboard", {
        credentials: "include",
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.error ?? `Request failed (${response.status})`);
      }
      setData(result as DashboardData);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load your dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const stats = data?.stats;
  const metrics = [
    { label: "My survey packets", value: stats?.survey_packets ?? 0 },
    { label: "Documents uploaded", value: stats?.documents_uploaded ?? 0 },
    { label: "Documents processed", value: stats?.documents_processed ?? 0 },
    { label: "Scenarios identified", value: stats?.scenarios_identified ?? 0 },
    { label: "Validated & rated scenarios", value: stats?.successfully_rated_scenarios ?? 0 },
    { label: "Premium increases / decreases", value: `${premiumIncreases} / ${premiumDecreases}` },
    { label: "Open exceptions", value: stats?.open_exceptions ?? 0 },
    { label: "Pending approvals", value: stats?.pending_approvals ?? 0 },
    { label: "Latest processing status", value: stats?.processing_status ?? "—" },
  ];

  return (
    <div className="analyst-dashboard">
      {error && <p className="notice error" role="alert">{error}</p>}
      <section className="admin-stats" aria-label="My survey workflow summary">
        {metrics.map((metric) => (
          <article className="admin-stat" key={metric.label}>
            <span>{metric.label}</span>
            <strong>{loading ? "…" : metric.value}</strong>
          </article>
        ))}
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">WORKFLOW HISTORY</p><h2>My recent activity</h2></div>
          <button className="button secondary compact" onClick={() => void loadDashboard()} disabled={loading}>Refresh</button>
        </div>
        <div className="admin-activity-list">
          {data?.recent_activity.map((event) => (
            <div className="admin-activity-row" key={event.id}>
              <span className="audit-dot" />
              <div>
                <strong>{event.action.replaceAll("_", " ")}</strong>
                <small>{event.actor} · {event.entity_type} · {event.detail || "No additional detail"}</small>
              </div>
              <time>{new Date(event.occurred_at).toLocaleString()}</time>
            </div>
          ))}
          {!loading && data?.recent_activity.length === 0 && (
            <p className="empty-row">Activity for your survey packets will appear here.</p>
          )}
          {loading && <p className="empty-row">Loading your activity…</p>}
        </div>
      </section>
    </div>
  );
}
