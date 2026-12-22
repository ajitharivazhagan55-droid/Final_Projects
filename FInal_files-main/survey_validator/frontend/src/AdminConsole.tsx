import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

type AdminUser = {
  id: number;
  username: string;
  email: string;
  role: string;
  is_active: boolean;
  password?: string;
};

type DashboardStats = {
  total_users: number;
  active_users: number;
  analysts: number;
  reviewers: number;
  survey_packets: number;
  documents_processed: number;
  documents_failed: number;
  scenarios_identified: number;
  pending_reviews: number;
  open_exceptions: number;
  blocking_exceptions: number;
};

type Activity = {
  id: number;
  action: string;
  entity_type: string;
  actor: string;
  occurred_at: string;
  detail: string;
};
type AdminRecord = {
  survey: {
    id: number;
    name: string;
    survey_version: string;
    effective_date: string | null;
    scenario_count: number;
  };
  status: string;
  latest_version: string | null;
  open_exceptions: number;
  analyst: string;
};
type AdminException = {
  id: number;
  rule_id: string;
  exception_type: string;
  scenario_code: string | null;
  survey_version: string | null;
  affected_field: string;
  is_blocking: boolean;
  status: string;
  expected_behavior: string;
};
type DemoConfig = {
  rating_mode: string;
  movement_threshold: number;
};

const emptyStats: DashboardStats = {
  total_users: 0,
  active_users: 0,
  analysts: 0,
  reviewers: 0,
  survey_packets: 0,
  documents_processed: 0,
  documents_failed: 0,
  scenarios_identified: 0,
  pending_reviews: 0,
  open_exceptions: 0,
  blocking_exceptions: 0,
};

async function adminApi<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    credentials: "include",
    ...init,
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error ?? `Request failed (${response.status})`);
  }
  return data as T;
}

export function AdminConsole() {
  const [stats, setStats] = useState(emptyStats);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [records, setRecords] = useState<AdminRecord[]>([]);
  const [exceptions, setExceptions] = useState<AdminException[]>([]);
  const [system, setSystem] = useState<{ ai_provider: string; rating_mode: string; database: string } | null>(null);
  const [showFullAudit, setShowFullAudit] = useState(false);
  const [auditPage, setAuditPage] = useState(1);
  const [auditTotal, setAuditTotal] = useState(0);
  const [config, setConfig] = useState<DemoConfig>({
    rating_mode: "SIMULATED_RATING_ENGINE",
    movement_threshold: 0.15,
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [draft, setDraft] = useState({
    username: "",
    email: "",
    password: "",
    role: "Analyst",
  });

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [dashboard, userList, recordList, exceptionList, savedConfig] = await Promise.all([
        adminApi<{ stats: DashboardStats; recent_activity: Activity[]; system: typeof system }>("/api/admin/dashboard"),
        adminApi<{ users: AdminUser[] }>("/api/admin/users"),
        adminApi<{ records: AdminRecord[] }>("/api/submissions/admin/records"),
        adminApi<{ exceptions: AdminException[] }>("/api/admin/exceptions"),
        adminApi<DemoConfig>("/api/admin/config"),
      ]);
      setStats(dashboard.stats);
      setActivity(dashboard.recent_activity);
      setUsers(userList.users);
      setRecords(recordList.records);
      setExceptions(exceptionList.exceptions);
      setSystem(dashboard.system);
      setConfig(savedConfig);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load administration data");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const createUser = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await adminApi("/api/admin/users", {
        method: "POST",
        body: JSON.stringify(draft),
      });
      setDraft({ username: "", email: "", password: "", role: "Analyst" });
      setMessage("Account created.");
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to create account");
    } finally {
      setSaving(false);
    }
  };

  const updateUser = async (user: AdminUser) => {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const payload = {
        username: user.username,
        email: user.email,
        role: user.role,
        is_active: user.is_active,
        ...(user.password ? { password: user.password } : {}),
      };
      await adminApi(`/api/admin/users/${user.id}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
      setMessage(`Updated ${user.username}.`);
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to update account");
    } finally {
      setSaving(false);
    }
  };

  const loadAudit = async () => {
    setSaving(true);
    setError("");
    try {
      const result = await adminApi<{ events: Activity[]; total: number; page: number }>(
        `/api/admin/audit?page=${auditPage}&per_page=50`,
      );
      setActivity(result.events);
      setAuditTotal(result.total);
      setAuditPage(result.page);
      setShowFullAudit(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load audit history");
    } finally {
      setSaving(false);
    }
  };

  const loadAuditPage = async (page: number) => {
    setSaving(true);
    setError("");
    try {
      const result = await adminApi<{ events: Activity[]; total: number; page: number }>(
        `/api/admin/audit?page=${page}&per_page=50`,
      );
      setActivity(result.events);
      setAuditTotal(result.total);
      setAuditPage(result.page);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load audit history");
    } finally {
      setSaving(false);
    }
  };

  const saveConfig = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const saved = await adminApi<DemoConfig>("/api/admin/config", {
        method: "PATCH",
        body: JSON.stringify(config),
      });
      setConfig(saved);
      setMessage("Demo configuration saved to SQLite.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to save demo configuration");
    } finally {
      setSaving(false);
    }
  };

  const changeUser = (id: number, patch: Partial<AdminUser>) => {
    setUsers((current) => current.map((user) => user.id === id ? { ...user, ...patch } : user));
  };

  const cards: [string, number][] = [
    ["Registered users", stats.total_users],
    ["Active users", stats.active_users],
    ["Analysts", stats.analysts],
    ["Reviewers", stats.reviewers],
    ["Survey packets", stats.survey_packets],
    ["Documents processed", stats.documents_processed],
    ["Documents failed", stats.documents_failed],
    ["Scenarios identified", stats.scenarios_identified],
    ["Pending reviews", stats.pending_reviews],
    ["Open exceptions", stats.open_exceptions],
  ];

  return (
    <div className="admin-console">
      <section className="admin-stats" aria-label="Live administration statistics">
        {cards.map(([label, value]) => (
          <article className="admin-stat" key={label}>
            <span>{label}</span>
            <strong>{loading ? "…" : value}</strong>
          </article>
        ))}
      </section>
      {system && <section className="admin-system-status" aria-label="System configuration">
        <span>Database: <strong>{system.database}</strong></span>
        <span>Extraction: <strong>{system.ai_provider}</strong></span>
        <span>Rating: <strong>{system.rating_mode}</strong></span>
        <span>Open blocking findings: <strong>{stats.blocking_exceptions}</strong></span>
      </section>}

      {error && <p className="notice error" role="alert">{error}</p>}
      {message && <p className="notice success" role="status">{message}</p>}

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">DEMO CONFIGURATION</p><h2>Simulation settings</h2></div>
        </div>
        <form className="admin-create-form admin-config-form" onSubmit={(event) => void saveConfig(event)}>
          <label>Rating mode<select value={config.rating_mode} onChange={(event) => setConfig({ ...config, rating_mode: event.target.value })}>
            <option value="SIMULATED_RATING_ENGINE">Simulated rating engine</option>
            <option value="MOCKED_RATING_ENGINE">Local mocked engine</option>
          </select></label>
          <label>Premium movement warning threshold (%)<input type="number" min="5" max="100" step="1" value={Math.round(config.movement_threshold * 100)} onChange={(event) => setConfig({ ...config, movement_threshold: Number(event.target.value) / 100 })} /></label>
          <button className="button primary" disabled={saving}>{saving ? "Saving…" : "Save settings"}</button>
        </form>
        <p className="admin-help">Settings are stored in SQLite. Both available rating modes are local prototypes and never call an insurer engine.</p>
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">ACCESS MANAGEMENT</p><h2>Create account</h2></div>
        </div>
        <form className="admin-create-form" onSubmit={(event) => void createUser(event)}>
          <label>Username<input required maxLength={80} value={draft.username} onChange={(event) => setDraft({ ...draft, username: event.target.value })} /></label>
          <label>Email<input required type="email" maxLength={120} value={draft.email} onChange={(event) => setDraft({ ...draft, email: event.target.value })} /></label>
          <label>Temporary password<input required type="password" minLength={10} value={draft.password} onChange={(event) => setDraft({ ...draft, password: event.target.value })} /></label>
          <label>Role<select value={draft.role} onChange={(event) => setDraft({ ...draft, role: event.target.value })}>
            <option>Analyst</option><option>Reviewer</option><option>Administrator</option>
          </select></label>
          <button className="button primary" disabled={saving}>{saving ? "Saving…" : "Create account"}</button>
        </form>
        <p className="admin-help">Passwords are stored as secure hashes. New accounts are active by default.</p>
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">WORKFLOW MONITORING</p><h2>All survey records</h2></div>
          <span className="count-badge">{records.length}</span>
        </div>
        <div className="table-wrap">
          <table className="admin-users-table">
            <thead><tr><th>SURVEY</th><th>ANALYST</th><th>SCENARIOS</th><th>OPEN FINDINGS</th><th>STATUS</th><th>VERSION</th></tr></thead>
            <tbody>
              {records.map((record) => (
                <tr key={record.survey.id}>
                  <td><strong>{record.survey.survey_version || record.survey.name}</strong><small>{record.survey.name}</small></td>
                  <td>{record.analyst}</td>
                  <td>{record.survey.scenario_count}</td>
                  <td>{record.open_exceptions}</td>
                  <td><span className="document-status">{record.status}</span></td>
                  <td>{record.latest_version ?? "—"}</td>
                </tr>
              ))}
              {!loading && records.length === 0 && <tr><td colSpan={6} className="empty-row">No survey records found.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">ACCOUNT DIRECTORY</p><h2>Users</h2></div>
          <button className="button secondary compact" onClick={() => void refresh()} disabled={loading}>Refresh</button>
        </div>
        <div className="table-wrap">
          <table className="admin-users-table">
            <thead><tr><th>USERNAME</th><th>EMAIL</th><th>ROLE</th><th>STATUS</th><th>PASSWORD RESET</th><th /></tr></thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id}>
                  <td><input aria-label={`Username for ${user.username}`} value={user.username} onChange={(event) => changeUser(user.id, { username: event.target.value })} /></td>
                  <td><input aria-label={`Email for ${user.username}`} type="email" value={user.email} onChange={(event) => changeUser(user.id, { email: event.target.value })} /></td>
                  <td><select aria-label={`Role for ${user.username}`} value={user.role} onChange={(event) => changeUser(user.id, { role: event.target.value })}>
                    <option>Analyst</option><option>Reviewer</option><option>Administrator</option>
                  </select></td>
                  <td><label className="admin-active-toggle"><input type="checkbox" checked={user.is_active} onChange={(event) => changeUser(user.id, { is_active: event.target.checked })} />{user.is_active ? "Active" : "Inactive"}</label></td>
                  <td><input aria-label={`New password for ${user.username}`} type="password" minLength={10} placeholder="Leave blank to keep" value={user.password ?? ""} onChange={(event) => changeUser(user.id, { password: event.target.value })} /></td>
                  <td><button className="button secondary compact" disabled={saving} onClick={() => void updateUser(user)}>Save</button></td>
                </tr>
              ))}
              {!loading && users.length === 0 && <tr><td colSpan={6} className="empty-row">No user accounts found.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">GOVERNANCE</p><h2>{showFullAudit ? "Audit trail" : "Recent activity"}</h2></div>
          <span className="count-badge">{activity.length}</span>
          <button className="button secondary compact" onClick={() => void loadAudit()} disabled={saving}>Load full audit</button>
        </div>
        <div className="admin-activity-list">
          {activity.map((event) => (
            <div className="admin-activity-row" key={event.id}>
              <span className="audit-dot" />
              <div><strong>{event.action.replaceAll("_", " ")}</strong><small>{event.actor} · {event.entity_type} · {event.detail || "No additional detail"}</small></div>
              <time>{new Date(event.occurred_at).toLocaleString()}</time>
            </div>
          ))}
          {!loading && activity.length === 0 && <p className="empty-message">No recorded activity yet.</p>}
        </div>
        {showFullAudit && <div className="admin-audit-pagination">
          <button className="button secondary compact" disabled={saving || auditPage <= 1} onClick={() => void loadAuditPage(auditPage - 1)}>Previous</button>
          <span>Page {auditPage} · {auditTotal} events</span>
          <button className="button secondary compact" disabled={saving || auditPage * 50 >= auditTotal} onClick={() => void loadAuditPage(auditPage + 1)}>Next</button>
        </div>}
      </section>

      <section className="panel admin-panel">
        <div className="panel-title">
          <div><p className="eyebrow">VALIDATION MONITORING</p><h2>Exception register</h2></div>
          <span className="count-badge">{exceptions.length}</span>
        </div>
        <div className="table-wrap">
          <table className="admin-users-table">
            <thead><tr><th>SURVEY</th><th>SCENARIO</th><th>FINDING</th><th>FIELD</th><th>SEVERITY</th><th>STATUS</th></tr></thead>
            <tbody>
              {exceptions.map((exception) => (
                <tr key={exception.id}>
                  <td>{exception.survey_version ?? "Unversioned"}</td>
                  <td>{exception.scenario_code ?? "—"}</td>
                  <td><strong>{exception.exception_type}</strong><small>{exception.expected_behavior}</small></td>
                  <td>{exception.affected_field}</td>
                  <td>{exception.is_blocking ? "Blocking" : "Warning"}</td>
                  <td>{exception.status}</td>
                </tr>
              ))}
              {!loading && exceptions.length === 0 && <tr><td colSpan={6} className="empty-row">No validation findings found.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
