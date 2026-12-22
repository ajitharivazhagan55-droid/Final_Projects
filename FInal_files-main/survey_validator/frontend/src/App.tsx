import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { AnalystDashboard } from "./AnalystDashboard";
import { AdminConsole } from "./AdminConsole";
import { ReviewDashboard } from "./ReviewDashboard";
import { SubmissionTracker } from "./SubmissionTracker";

type User = { id: number; username: string; email: string; role: string };
type Role = "Analyst" | "Reviewer" | "Administrator";
const LOGIN_ROLES: { role: Role; label: string; description: string }[] = [
  { role: "Analyst", label: "Analyst", description: "Submit surveys and track corrections." },
  { role: "Reviewer", label: "Reviewer", description: "Review evidence and approve submissions." },
  { role: "Administrator", label: "Administrator", description: "Manage users, records, and audit activity." },
];
type Upload = {
  id: number;
  name: string;
  state: string;
  survey_version: string;
  effective_date: string | null;
  status: string;
  scenario_count: number;
};

type Mapping = {
  id: number;
  field_name: string;
  mapped_value: string | null;
  source_text: string | null;
  source_instruction_id: number | null;
  confidence: number;
  verification_status: string;
  source?: {
    page_number: number;
    section_ref: string | null;
    document_name: string;
    source_text?: string;
  };
};
type ExceptionItem = {
  id: number;
  rule_id: string;
  exception_type: string;
  affected_field: string;
  observed_value: string;
  expected_behavior: string;
  is_blocking: boolean;
  status: string;
};
type Scenario = {
  id: number;
  scenario_code: string;
  description: string;
  driver_profile: string | null;
  vehicle_year: number | null;
  vehicle_type: string | null;
  limits: string | null;
  deductible: string | null;
  discounts: string | null;
  tier: string | null;
  mappings: Mapping[];
  exceptions: ExceptionItem[];
};
type Template = { id: number; status: string; version: string; correction_comment?: string | null };
type TemplateValue = {
  scenario_code: string;
  column_name: string;
  value: string;
  is_mapped: boolean;
  source?: {
    page_number: number;
    section_ref: string | null;
    document_name: string;
  } | null;
};
type Requirement = {
  id: number;
  requirement_type: string;
  description: string;
  confidence: number;
  verification_status: string;
  source?: {
    page_number: number;
    section_ref: string | null;
    document_name: string;
    source_text: string;
  };
};
type AuditEvent = {
  id: number;
  entity_type: string;
  action: string;
  actor: string;
  detail: string;
  occurred_at: string;
};
type AuditReplay = {
  upload: Upload;
  documents: {
    document: { filename: string; status: string; page_count: number | null };
    source_instructions: {
      page_number: number;
      section_ref: string | null;
      source_text: string;
    }[];
  }[];
  requirements: (Requirement & { source: Requirement["source"] | null })[];
  historical_records: {
    scenario_code: string;
    prior_premium: number;
    factor_version: string;
    survey_version: string;
    effective_date: string;
    change_note: string;
  }[];
  exceptions: (ExceptionItem & {
    scenario_id: number | null;
    resolution: { resolution_comment: string; resolved_at: string } | null;
  })[];
  scenarios: {
    scenario: Omit<Scenario, "mappings" | "exceptions">;
    mappings: Mapping[];
    rating_runs: {
      rating_run: {
        engine_mode: string;
        engine_name: string | null;
        engine_version: string | null;
        configuration_version: string | null;
        output_premium: number | null;
        status: string;
        run_at: string;
      };
      configuration: {
        version: string;
        engine_name: string;
        effective_date: string;
        base_premium: number;
        age_factor_young: number;
        age_factor_experienced: number;
        suv_factor: number;
        higher_limits_factor: number;
        home_discount: number;
      } | null;
      inputs: { field_name: string; field_value: string }[];
      outputs: { field_name: string; field_value: string }[];
      calculation_trace: {
        step_order: number;
        step_name: string;
        factor_name: string;
        factor_value: number;
        running_premium: number | null;
        note: string;
      }[];
    }[];
    exceptions: (ExceptionItem & {
      resolution: { resolution_comment: string; resolved_at: string } | null;
    })[];
  }[];
  templates: {
    template: Template;
    columns: { column_name: string; column_order: number }[];
    values: TemplateValue[];
    approval: { decision: string; comment: string; decided_at: string } | null;
  }[];
};
type Comparison = {
  scenario_code: string;
  current_premium: number | null;
  historical: {
    prior_premium: number;
    survey_version: string;
    factor_version: string;
    change_note: string;
    effective_date: string;
    input_snapshot: {
      inputs: Record<string, string | number | null>;
      rating_factors: Record<string, number>;
      source_reference?: string;
    } | null;
  };
  change_amount: number | null;
  change_percent: number | null;
  current_scenario?: Pick<
    Scenario,
    | "scenario_code"
    | "description"
    | "driver_profile"
    | "vehicle_year"
    | "vehicle_type"
    | "limits"
    | "deductible"
    | "discounts"
    | "tier"
  >;
  current_run?: { run_at: string; engine_mode: string } | null;
  calculation_trace?: {
    step_order: number;
    step_name: string;
    factor_name: string;
    factor_value: number;
    running_premium: number | null;
    note: string;
  }[];
};
type ScenarioDetails = { scenario: Scenario; mappings: Mapping[]; exceptions: ExceptionItem[] };
type ApiError = { error?: string; blockers?: string[] };

type FactorImpact = {
  category: string;
  factor: string;
  previous: number;
  current: number;
  amount: number;
};

const FACTOR_ORDER = [
  { name: "age_factor_young", label: "Young driver factor", category: "Driver profile" },
  { name: "age_factor_experienced", label: "Experienced driver factor", category: "Driver profile" },
  { name: "suv_factor", label: "SUV factor", category: "Vehicle profile" },
  { name: "higher_limits_factor", label: "Higher limits factor", category: "Coverage limits" },
  { name: "home_discount", label: "Home discount", category: "Discounts" },
];

const COMPARISON_FIELDS = [
  { key: "driver_profile", label: "Driver profile", category: "Driver profile" },
  { key: "vehicle_year", label: "Vehicle year", category: "Vehicle profile" },
  { key: "vehicle_type", label: "Vehicle type", category: "Vehicle profile" },
  { key: "limits", label: "Coverage limits", category: "Coverage limits" },
  { key: "deductible", label: "Deductible", category: "Deductible" },
  { key: "discounts", label: "Discounts", category: "Discounts" },
  { key: "tier", label: "Tier", category: "Rating inputs" },
] as const;

function factorImpacts(comparison: Comparison): FactorImpact[] {
  const previousFactors = comparison.historical.input_snapshot?.rating_factors;
  const trace = comparison.calculation_trace ?? [];
  const baseStep = trace.find((step) => step.factor_name === "base_premium");
  if (!previousFactors || !baseStep || comparison.current_premium === null) return [];
  const previousBase = previousFactors.base_premium;
  const currentBase = baseStep.factor_value;
  if (!Number.isFinite(previousBase) || !Number.isFinite(currentBase)) return [];

  const currentFactors = Object.fromEntries(
    trace.map((step) => [step.factor_name, step.factor_value]),
  );
  let previousRunning = previousBase;
  let currentRunning = currentBase;
  const impacts: FactorImpact[] = [{
    category: "Base rate",
    factor: "Base premium",
    previous: previousBase,
    current: currentBase,
    amount: currentBase - previousBase,
  }];

  FACTOR_ORDER.forEach(({ name, label, category }) => {
    const previous = previousFactors[name] ?? 1;
    const current = currentFactors[name] ?? 1;
    const previousNext = previousRunning * previous;
    const currentNext = currentRunning * current;
    const amount = (currentNext - previousNext) - (currentRunning - previousRunning);
    if (previous !== current || Math.abs(amount) >= 0.005) {
      impacts.push({ category, factor: label, previous, current, amount });
    }
    previousRunning = previousNext;
    currentRunning = currentNext;
  });
  return impacts;
}

function changedInputs(comparison: Comparison) {
  const previousInputs = comparison.historical.input_snapshot?.inputs;
  const currentScenario = comparison.current_scenario;
  if (!previousInputs || !currentScenario) return [];
  return COMPARISON_FIELDS.flatMap((field) => {
    const previous = previousInputs[field.key];
    const current = currentScenario[field.key as keyof typeof currentScenario];
    const normalizedPrevious = previous == null ? "" : String(previous).trim().toLowerCase();
    const normalizedCurrent = current == null ? "" : String(current).trim().toLowerCase();
    return normalizedPrevious === normalizedCurrent ? [] : [{
      label: field.label,
      category: field.category,
      previous: previous == null || String(previous).trim() === "" ? "Not provided" : String(previous),
      current: current == null || String(current).trim() === "" ? "Not provided" : String(current),
    }];
  });
}

const SECTION_HEADINGS: Record<string, { title: string; description: string }> = {
  "#overview": {
    title: "Analyst dashboard",
    description: "Track survey processing, validation findings, premium movement, and recent activity.",
  },
  "#survey-upload": {
    title: "Upload instructions",
    description: "Add PDF, Word, or Excel instructions and extract source-linked scenarios.",
  },
  "#recent-documents": {
    title: "Survey library",
    description: "Open a survey packet to review its extracted scenarios and evidence.",
  },
  "#scenario-mapping": {
    title: "Scenario extraction",
    description: "Review scenario fields, source evidence, and mapping status.",
  },
  "#exceptions": {
    title: "Decision quality assurance",
    description: "Review validation findings and resolve exceptions that need human attention.",
  },
  "#history-review": {
    title: "Premium analysis",
    description: "Compare simulated premiums with versioned synthetic survey records.",
  },
  "#template-preview": {
    title: "Reports and approval",
    description: "Prepare and review the synthetic submission preview before approval.",
  },
  "#audit-panel": {
    title: "Evidence and governance",
    description: "Review audit events and replay source evidence, calculations, and decisions.",
  },
  "#my-submissions": {
    title: "My submissions",
    description: "Track review outcomes and work through reviewer correction requests.",
  },
};

async function api<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { credentials: "include", ...init });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const body = data as ApiError;
    throw new Error([body.error ?? `Request failed (${response.status})`, ...(body.blockers ?? [])].join(" — "));
  }
  return data as T;
}

const sourceLocation = (source?: {
  page_number?: number | null;
  section_ref?: string | null;
} | null) => source?.section_ref ?? (source?.page_number ? `p.${source.page_number}` : "location unavailable");

const money = (value: number | null | undefined) =>
  value == null ? "—" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);

const ratingModeLabel = (mode: string) => {
  if (mode === "SIMULATED_RATING_ENGINE") return "SIMULATED";
  if (mode === "MOCKED_RATING_ENGINE") return "MOCKED";
  if (mode === "NOT_RATED") return "NOT RATED";
  return mode;
};

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [showLogin, setShowLogin] = useState(() => window.location.hash === "#login");
  const [loginRole, setLoginRole] = useState<Role | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [template, setTemplate] = useState<Template | null>(null);
  const [templateValues, setTemplateValues] = useState<TemplateValue[]>([]);
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [comparisons, setComparisons] = useState<Comparison[]>([]);
  const [selectedPriorVersion, setSelectedPriorVersion] = useState("");
  const [selectedComparisonCode, setSelectedComparisonCode] = useState("");
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [auditReplay, setAuditReplay] = useState<AuditReplay | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [mappingDrafts, setMappingDrafts] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [generatingTemplate, setGeneratingTemplate] = useState(false);
  const [templateFeedback, setTemplateFeedback] = useState("");
  const [activeSection, setActiveSection] = useState(() => window.location.hash || "#overview");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const isReviewer = user?.role === "Reviewer";
  const canEdit = user?.role === "Analyst";
  const selected = scenarios.find((scenario) => scenario.id === selectedId) ?? scenarios[0] ?? null;
  const blockingCount = scenarios.flatMap((item) => item.exceptions)
    .filter((item) => item.is_blocking && item.status === "Open").length;
  const openCount = scenarios.flatMap((item) => item.exceptions)
    .filter((item) => item.status === "Open").length;
  const allExceptions = scenarios.flatMap((scenario) =>
    scenario.exceptions.map((exception) => ({ scenario, exception })),
  );
  const pendingMappingCount = scenarios.flatMap((scenario) => scenario.mappings)
    .filter((mapping) => mapping.verification_status !== "Verified").length;
  const allMappings = scenarios.flatMap((scenario) => scenario.mappings);
  const sourceLinkedCount = allMappings.filter((mapping) => mapping.source_instruction_id !== null).length;
  const templateRatingProvenance = Array.from(new Set(
    templateValues
      .filter((item) => item.column_name === "rating_mode" && item.value)
      .map((item) => ratingModeLabel(item.value)),
  )).join(" / ") || "NOT RATED";
  const historyVersions = Array.from(new Map(
    comparisons.map((comparison) => [
      comparison.historical.survey_version,
      comparison.historical.effective_date,
    ]),
  ).entries())
    .map(([version, effectiveDate]) => ({ version, effectiveDate }))
    .sort((first, second) => first.effectiveDate.localeCompare(second.effectiveDate));
  const activePriorVersion = historyVersions.some((item) => item.version === selectedPriorVersion)
    ? selectedPriorVersion
    : historyVersions.at(-1)?.version ?? "";
  const selectedComparisons = comparisons.filter(
    (comparison) => comparison.historical.survey_version === activePriorVersion,
  );
  const ratedComparisons = selectedComparisons.filter((comparison) => comparison.current_premium !== null);
  const premiumIncreases = ratedComparisons.filter(
    (comparison) => comparison.current_premium !== null
      && comparison.current_premium > comparison.historical.prior_premium,
  ).length;
  const premiumDecreases = ratedComparisons.filter(
    (comparison) => comparison.current_premium !== null
      && comparison.current_premium < comparison.historical.prior_premium,
  ).length;
  const previousTotal = ratedComparisons.reduce(
    (total, comparison) => total + comparison.historical.prior_premium,
    0,
  );
  const currentTotal = ratedComparisons.reduce(
    (total, comparison) => total + (comparison.current_premium ?? 0),
    0,
  );
  const totalChange = ratedComparisons.length ? currentTotal - previousTotal : null;
  const totalChangePercent = previousTotal
    ? ((currentTotal - previousTotal) / previousTotal) * 100
    : null;
  const categoryTotals = new Map<string, number>();
  ratedComparisons.forEach((comparison) => {
    factorImpacts(comparison).forEach((impact) => {
      categoryTotals.set(impact.category, (categoryTotals.get(impact.category) ?? 0) + impact.amount);
    });
  });
  const categoryRows = Array.from(categoryTotals.entries())
    .map(([category, amount]) => ({ category, amount }))
    .sort((first, second) => Math.abs(second.amount) - Math.abs(first.amount));
  const maxCategoryImpact = Math.max(1, ...categoryRows.map((item) => Math.abs(item.amount)));
  const explanationChecks = ratedComparisons.filter((comparison) => {
    const impacts = factorImpacts(comparison);
    const explainedChange = impacts.reduce((total, impact) => total + impact.amount, 0);
    return impacts.length > 0
      && Math.abs(explainedChange - (comparison.current_premium! - comparison.historical.prior_premium)) < 0.02;
  }).length;
  const selectedComparison = selectedComparisons.find(
    (comparison) => comparison.scenario_code === selectedComparisonCode,
  ) ?? selectedComparisons[0] ?? null;
  const selectedImpacts = selectedComparison ? factorImpacts(selectedComparison) : [];
  const selectedInputChanges = selectedComparison ? changedInputs(selectedComparison) : [];
  const selectedScenario = selectedComparison
    ? scenarios.find((scenario) => scenario.scenario_code === selectedComparison.scenario_code)
    : null;
  const lastRatingAt = ratedComparisons
    .map((comparison) => comparison.current_run?.run_at)
    .filter((runAt): runAt is string => Boolean(runAt))
    .sort()
    .at(-1);
  const pageHeading = SECTION_HEADINGS[activeSection] ?? SECTION_HEADINGS["#overview"];
  const adminPage = activeSection === "#admin-dashboard";
  const reviewPage = activeSection === "#review-queue";
  const submissionsPage = activeSection === "#my-submissions";
  const isOverview = activeSection === "#overview";
  const isSurveyLibrary = activeSection === "#recent-documents";
  const isDetailSection = [
    "#scenario-mapping",
    "#exceptions",
    "#history-review",
    "#template-preview",
    "#audit-panel",
  ].includes(activeSection);

  const openLogin = (role?: Role) => {
    setShowLogin(true);
    setLoginRole(role ?? null);
    setUsername("");
    setPassword("");
    setError("");
  };
  const returnHome = () => {
    setShowLogin(false);
    setLoginRole(null);
    setUsername("");
    setPassword("");
    setError("");
    window.location.hash = "";
  };

  useEffect(() => {
    const updateActiveSection = () => {
      const requested = window.location.hash || "#overview";
      if (!user) {
        setActiveSection(requested);
        return;
      }
      const allowedByRole: Record<string, string[]> = {
        Analyst: [
          "#overview", "#survey-upload", "#recent-documents", "#scenario-mapping",
          "#exceptions", "#history-review", "#template-preview", "#audit-panel",
          "#my-submissions",
        ],
        Reviewer: [
          "#review-queue", "#recent-documents", "#scenario-mapping", "#exceptions",
          "#history-review", "#template-preview", "#audit-panel",
        ],
        Administrator: ["#admin-dashboard", "#recent-documents", "#audit-panel"],
      };
      if (allowedByRole[user.role]?.includes(requested)) {
        setActiveSection(requested);
        return;
      }
      const home = user.role === "Administrator"
        ? "#admin-dashboard"
        : user.role === "Reviewer" ? "#review-queue" : "#overview";
      window.location.hash = home.slice(1);
      setActiveSection(home);
    };
    window.addEventListener("hashchange", updateActiveSection);
    return () => window.removeEventListener("hashchange", updateActiveSection);
  }, [user]);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [activeSection]);

  const loadScenarios = useCallback(async (uploadId: number) => {
    const summary = await api<{ scenarios: Omit<Scenario, "mappings" | "exceptions">[] }>(
      `/api/scenarios?upload_id=${uploadId}`,
    );
    const details = await Promise.all(summary.scenarios.map((item) =>
      api<ScenarioDetails>(`/api/scenarios/${item.id}`),
    ));
    setScenarios(details.map((item) => ({
      ...item.scenario,
      mappings: item.mappings,
      exceptions: item.exceptions,
    })));
  }, []);

  const selectUpload = useCallback(async (item: Upload) => {
    setUpload(item);
    setTemplate(null);
    setTemplateValues([]);
    setRequirements([]);
    setComparisons([]);
    setAudit([]);
    setAuditReplay(null);
    setMappingDrafts({});
    setSelectedId(null);
    await loadScenarios(item.id);
    const uploadDetails = await api<{ templates: Template[] }>(`/api/uploads/${item.id}`);
    const latestTemplate = uploadDetails.templates
      .sort((first, second) => Number(first.version) - Number(second.version))
      .at(-1) ?? null;
    if (latestTemplate) {
      const savedTemplate = await api<{ template: Template; values: TemplateValue[] }>(
        `/api/templates/${latestTemplate.id}`,
      );
      setTemplate(savedTemplate.template);
      setTemplateValues(savedTemplate.values);
    }
    const requirementData = await api<{ requirements: Requirement[] }>(
      `/api/uploads/${item.id}/requirements`,
    );
    setRequirements(requirementData.requirements);
    const comparisonData = await api<{ comparisons: Comparison[] }>(
      `/api/historical/comparisons?upload_id=${item.id}`,
    );
    setComparisons(comparisonData.comparisons);
    const newestHistory = comparisonData.comparisons
      .map((comparison) => comparison.historical)
      .sort((first, second) => first.effective_date.localeCompare(second.effective_date))
      .at(-1);
    setSelectedPriorVersion(newestHistory?.survey_version ?? "");
    setSelectedComparisonCode("");
  }, [loadScenarios]);

  const loadWorkspace = useCallback(async () => {
    const result = await api<{ uploads: Upload[] }>("/api/uploads");
    setUploads(result.uploads);
    if (result.uploads.length > 0) {
      await selectUpload(result.uploads[0]);
    }
  }, [selectUpload]);

  useEffect(() => {
    api<{ user: User }>("/api/auth/me")
      .then(async (result) => {
        setUser(result.user);
        const home = result.user.role === "Administrator"
          ? "#admin-dashboard"
          : result.user.role === "Reviewer" ? "#review-queue" : "#overview";
        setActiveSection(home);
        window.location.hash = home.slice(1);
        await loadWorkspace();
      })
      .catch(() => undefined);
  }, [loadWorkspace]);

  const runAction = async (action: () => Promise<void>, success?: string) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      if (success) setNotice(success);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };

  const handleLogin = async (event: FormEvent) => {
    event.preventDefault();
    await runAction(async () => {
      const result = await api<{ user: User }>("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (loginRole && result.user.role !== loginRole) {
        await api("/api/auth/logout", { method: "POST" });
        throw new Error(`This account belongs to the ${result.user.role} role. Please use its sign-in page.`);
      }
      setUser(result.user);
      if (result.user.role === "Administrator") {
        window.location.hash = "admin-dashboard";
        setActiveSection("#admin-dashboard");
      } else if (result.user.role === "Reviewer") {
        window.location.hash = "review-queue";
        setActiveSection("#review-queue");
      } else {
        window.location.hash = "overview";
        setActiveSection("#overview");
      }
      await loadWorkspace();
    });
  };

  const handleLogout = async () => {
    await runAction(async () => {
      await api("/api/auth/logout", { method: "POST" });
      setUser(null);
      setShowLogin(false);
      window.location.hash = "";
      setUploads([]);
      setUpload(null);
      setScenarios([]);
      setTemplate(null);
      setTemplateValues([]);
      setRequirements([]);
      setComparisons([]);
      setSelectedPriorVersion("");
      setSelectedComparisonCode("");
      setAudit([]);
      setAuditReplay(null);
    });
  };

  const openReview = async (uploadId: number, templateId: number) => {
    const item = uploads.find((candidate) => candidate.id === uploadId);
    if (!item) {
      setError("This survey packet is no longer available.");
      return;
    }
    await runAction(async () => {
      await selectUpload(item);
      const saved = await api<{ template: Template; values: TemplateValue[] }>(
        `/api/templates/${templateId}`,
      );
      setTemplate(saved.template);
      setTemplateValues(saved.values);
      window.location.hash = "template-preview";
      setActiveSection("#template-preview");
    });
  };

  const uploadSelectedFile = async () => {
    if (!file) return setError("Choose a PDF, Word (.docx), or Excel (.xlsx) instruction file first.");
    await runAction(async () => {
      const body = new FormData();
      body.append("file", file);
      const result = await api<{ upload: Upload }>("/api/uploads", { method: "POST", body });
      await api(`/api/uploads/${result.upload.id}/extract`, { method: "POST" });
      setFile(null);
      await loadWorkspace();
      await selectUpload(result.upload);
    }, "Survey uploaded and extracted with source evidence.");
  };

  const handleUpload = async (event: FormEvent) => {
    event.preventDefault();
    await uploadSelectedFile();
  };

  const exportComparison = () => {
    if (ratedComparisons.length === 0 || !activePriorVersion || !upload) {
      setError("Rate at least one scenario before exporting the comparison.");
      return;
    }
    const rows = [
      ["scenario", "previous_survey", "previous_premium", "current_survey", "current_premium", "change_amount", "change_percent", "rating_mode", "data_classification"],
      ...ratedComparisons.map((comparison) => [
        comparison.scenario_code,
        comparison.historical.survey_version,
        comparison.historical.prior_premium.toFixed(2),
        upload.survey_version,
        comparison.current_premium?.toFixed(2) ?? "",
        comparison.change_amount?.toFixed(2) ?? "",
        comparison.change_percent?.toFixed(1) ?? "",
        comparison.current_run ? ratingModeLabel(comparison.current_run.engine_mode) : "NOT RATED",
        "SYNTHETIC DATA ONLY",
      ]),
    ];
    const csv = rows.map((row) => row.map((value) => `"${String(value).replaceAll('"', '""')}"`).join(",")).join("\r\n");
    const objectUrl = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = `synthetic-premium-comparison-${activePriorVersion}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  };

  const runScenario = async (scenario: Scenario, action: "validate" | "rate") => {
    await runAction(async () => {
      await api(`/api/scenarios/${scenario.id}/${action}`, { method: "POST" });
      await loadScenarios(upload!.id);
      const comparisonData = await api<{ comparisons: Comparison[] }>(
        `/api/historical/comparisons?upload_id=${upload!.id}`,
      );
      setComparisons(comparisonData.comparisons);
    }, action === "rate"
      ? "Rating run complete. Check the template preview for its provenance label."
      : "Validation complete.");
  };

  const confirmMapping = async (mapping: Mapping) => {
    await runAction(async () => {
      await api(`/api/mappings/${mapping.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ verification_status: "Verified" }),
      });
      await loadScenarios(upload!.id);
    }, "Mapping confirmed with its source citation.");
  };

  const confirmScenarioMappings = async (scenario: Scenario) => {
    await runAction(async () => {
      for (const mapping of scenario.mappings) {
        if (mapping.verification_status !== "Verified" && mapping.source_instruction_id) {
          await api(`/api/mappings/${mapping.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ verification_status: "Verified" }),
          });
        }
      }
      await loadScenarios(upload!.id);
    }, `${scenario.scenario_code} source-backed mappings confirmed.`);
  };

  const saveMapping = async (mapping: Mapping) => {
    const mappedValue = mappingDrafts[mapping.id] ?? mapping.mapped_value ?? "";
    await runAction(async () => {
      await api(`/api/mappings/${mapping.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mapped_value: mappedValue || null }),
      });
      setMappingDrafts((drafts) => {
        const next = { ...drafts };
        delete next[mapping.id];
        return next;
      });
      await loadScenarios(upload!.id);
    }, "Mapping value saved; re-review its source evidence.");
  };

  const resolveException = async (scenarioId: number, item: ExceptionItem) => {
    const comment = window.prompt(`Resolution note for ${item.rule_id}:`);
    if (!comment?.trim()) return;
    await runAction(async () => {
      await api(`/api/scenarios/${scenarioId}/exceptions/${item.id}/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      });
      await loadScenarios(upload!.id);
    }, "Exception resolution recorded in the audit trail.");
  };

  const generateTemplate = async () => {
    if (!upload) return;
    setTemplateFeedback("");
    setGeneratingTemplate(true);
    try {
      await runAction(async () => {
        const result = await api<{ template: Template; values: TemplateValue[] }>(
          `/api/templates/${upload.id}/generate`,
          { method: "POST" },
        );
        setTemplate(result.template);
        setTemplateValues(result.values);
        setTemplateFeedback(
          `Preview version ${result.template.version} generated with ${result.values.length} values.`,
        );
      }, "Reviewable synthetic template generated.");
    } finally {
      setGeneratingTemplate(false);
    }
  };

  const submitTemplate = async () => {
    if (!template) return;
    await runAction(async () => {
      const result = await api<{ template: Template }>(
        `/api/templates/${template.id}/submit-for-review`,
        { method: "POST" },
      );
      setTemplate((previous) => previous ? { ...previous, ...result.template } : result.template);
    }, "Template sent to the reviewer queue.");
  };

  const returnTemplateForCorrections = async () => {
    if (!template) return;
    const reason = window.prompt("Reason for returning this template for corrections:");
    if (!reason?.trim()) return;
    await runAction(async () => {
      const result = await api<{ template: Template }>(
        `/api/templates/${template.id}/return-for-corrections`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reason }),
        },
      );
      setTemplate(result.template);
    }, "Correction request sent to the Analyst.");
  };

  const reviewTemplate = async (decision: "approve" | "reject") => {
    if (!template) return;
    const comment = window.prompt(decision === "approve" ? "Reviewer comments:" : "Reason for rejection:");
    if (!comment?.trim()) return;
    await runAction(async () => {
      const result = await api<{ template: Template }>(`/api/templates/${template.id}/${decision}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ comment }),
      });
      setTemplate((previous) => previous ? { ...previous, ...result.template } : result.template);
    }, `Template ${decision === "approve" ? "approved" : "rejected"} and audited.`);
  };

  const showAudit = async () => {
    if (!upload) return;
    await runAction(async () => {
      const result = await api<{ events: AuditEvent[]; replay: AuditReplay }>(
        `/api/audit?upload_id=${upload.id}`,
      );
      setAudit(result.events);
      setAuditReplay(result.replay);
    });
  };

  if (!user) {
    if (!showLogin) {
      return (
        <main className="public-home">
          <header className="public-nav">
            <a className="public-brand" href="#" onClick={(event) => event.preventDefault()}>
              <span className="brand-mark">SV</span>
              <span><strong>Survey Validator</strong><small>INSURANCE OPERATIONS</small></span>
            </a>
            <button className="button secondary" onClick={() => openLogin()}>Sign in</button>
          </header>
          <section className="public-hero">
            <div className="public-hero-copy">
              <p className="eyebrow">SURVEY REVIEW · VALIDATION · GOVERNANCE</p>
              <h1>Review survey data with evidence and control.</h1>
              <p>Extract survey instructions, validate scenario inputs, understand simulated premium movement, and route submissions through independent review.</p>
              <div className="public-hero-actions">
                <div className="public-role-actions" aria-label="Sign in by role">
                  <button className="button primary" onClick={() => openLogin("Analyst")}>Analyst sign in</button>
                  <button className="button secondary" onClick={() => openLogin("Reviewer")}>Reviewer sign in</button>
                  <button className="button secondary" onClick={() => openLogin("Administrator")}>Administrator sign in</button>
                </div>
                <span>Role-based access · Source-linked checks · Auditable decisions</span>
              </div>
            </div>
            <div className="public-preview" aria-label="Product workflow overview">
              <div className="public-preview-head"><span className="brand-mark">SV</span><div><strong>Survey quality overview</strong><small>Illustrative interface · live records require sign-in</small></div><b>DEMO</b></div>
              <div className="public-preview-stats">
                <div><small>Workflow</small><strong>Upload → Review</strong></div>
                <div><small>Evidence</small><strong>Source-linked</strong></div>
              </div>
              <div className="public-preview-row"><span><i className="preview-dot green" /> Extraction and mapping</span><b>Human verified</b></div>
              <div className="public-preview-row"><span><i className="preview-dot amber" /> Validation findings</span><b>Resolve before approval</b></div>
              <div className="public-preview-row"><span><i className="preview-dot blue" /> Premium analysis</span><b>SIMULATED only</b></div>
              <div className="public-preview-footer">Fictional data only · No live insurer rating or DOI submission</div>
            </div>
          </section>
          <section className="public-capabilities">
            <article><span>01</span><h2>Analyst workflow</h2><p>Upload supported documents, verify extracted values, run checks, and prepare evidence-backed submissions.</p></article>
            <article><span>02</span><h2>Independent review</h2><p>Reviewers inspect evidence and validation outcomes before approving, rejecting, or requesting corrections.</p></article>
            <article><span>03</span><h2>Governance</h2><p>Administrators manage accounts and monitor records, processing status, and audit activity.</p></article>
          </section>
          <footer className="public-footer">Prototype for synthetic survey workflows. Premium outputs are simulated; no live BRM/Earnix integration or DOI filing.</footer>
        </main>
      );
    }
    if (!loginRole) {
      return (
        <main className="login-page">
          <section className="login-card">
            <button className="quiet-button login-back" onClick={returnHome}>← Back to home</button>
            <div className="brand-mark">SV</div>
            <p className="eyebrow">MIRANOVA · SURVEY OPERATIONS</p>
            <h1>Choose your workspace</h1>
            <p className="muted">Select your role to continue to its sign-in page.</p>
            <div className="role-options">
              {LOGIN_ROLES.map(({ role, label, description }) => (
                <button key={role} className="role-choice" onClick={() => openLogin(role)}>
                  <strong>{label}</strong><span>{description}</span>
                </button>
              ))}
            </div>
            <SyntheticMark />
          </section>
        </main>
      );
    }
    return (
      <main className="login-page">
        <section className="login-card">
          <button className="quiet-button login-back" onClick={() => openLogin()}>← Choose another role</button>
          <div className="brand-mark">SV</div>
          <p className="eyebrow">MIRANOVA · SURVEY OPERATIONS</p>
          <h1>{loginRole} sign in</h1>
          <p className="muted">Sign in to access the {loginRole.toLowerCase()} workspace.</p>
          <form onSubmit={handleLogin} className="stack">
            <label>Username or email<input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" /></label>
            <label>Password<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" /></label>
            <button className="button primary full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          </form>
          {error && <p className="notice error">{error}</p>}
          <div className="login-note">Use an account provisioned by your Administrator.</div>
          <SyntheticMark />
        </section>
      </main>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark">SV</div>
          <div><strong>Survey Validator</strong><small>REGULATORY WORKSPACE</small></div>
        </div>
        <div className="sidebar-label">WORKSPACE</div>
        {user.role === "Administrator" && <a className={`nav-item ${adminPage ? "active" : ""}`} href="#admin-dashboard" title="Administration dashboard" aria-current={adminPage ? "location" : undefined}><span>⚙</span>Admin dashboard</a>}
        {user.role === "Reviewer" && <a className={`nav-item ${reviewPage ? "active" : ""}`} href="#review-queue" title="Pending review queue" aria-current={reviewPage ? "location" : undefined}><span>✓</span>Pending reviews</a>}
        {canEdit && <a className={`nav-item ${submissionsPage ? "active" : ""}`} href="#my-submissions" title="My submissions and corrections" aria-current={submissionsPage ? "location" : undefined}><span>◷</span>My submissions</a>}
        {canEdit && <a className={`nav-item ${activeSection === "#overview" ? "active" : ""}`} href="#overview" title="Dashboard" aria-current={activeSection === "#overview" ? "location" : undefined}><span>▦</span>Dashboard</a>}
        {canEdit && <a className={`nav-item ${activeSection === "#survey-upload" ? "active" : ""}`} href="#survey-upload" title="Upload and extract instructions" aria-current={activeSection === "#survey-upload" ? "location" : undefined}><span>↑</span>Upload &amp; Extract</a>}
        {(canEdit || isReviewer || user.role === "Administrator") && <a className={`nav-item ${activeSection === "#recent-documents" ? "active" : ""}`} href="#recent-documents" title="Survey documents" aria-current={activeSection === "#recent-documents" ? "location" : undefined}><span>▤</span>{user.role === "Administrator" ? "All records" : "Surveys"}</a>}
        {(canEdit || isReviewer) && <>
          <a className={`nav-item ${activeSection === "#scenario-mapping" ? "active" : ""}`} href="#scenario-mapping" title="Scenario mapping" aria-current={activeSection === "#scenario-mapping" ? "location" : undefined}><span>◫</span>Scenario review</a>
          <a className={`nav-item ${activeSection === "#exceptions" ? "active" : ""}`} href="#exceptions" title="Validation rules and exceptions" aria-current={activeSection === "#exceptions" ? "location" : undefined}><span>⌁</span>Quality assurance <b>{openCount}</b></a>
          <a className={`nav-item ${activeSection === "#history-review" ? "active" : ""}`} href="#history-review" title="Premium analysis" aria-current={activeSection === "#history-review" ? "location" : undefined}><span>↗</span>Premium analysis</a>
          <a className={`nav-item ${activeSection === "#template-preview" ? "active" : ""}`} href="#template-preview" title="Reports and approval" aria-current={activeSection === "#template-preview" ? "location" : undefined}><span>▧</span>Reports &amp; approval</a>
        </>}
        {(canEdit || isReviewer || user.role === "Administrator") && <a className={`nav-item ${activeSection === "#audit-panel" ? "active" : ""}`} href="#audit-panel" title="Evidence and governance" aria-current={activeSection === "#audit-panel" ? "location" : undefined} onClick={() => void showAudit()}><span>◷</span>{user.role === "Administrator" ? "Audit trail" : "Evidence & governance"}</a>}
        <div className="sidebar-bottom">
          <SyntheticMark />
          <p>Prototype only. Never submits to a DOI or changes a real premium.</p>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar" id="overview">
          <div className="breadcrumb">Workspace <span>/</span> Premium survey</div>
          <div className="user-menu">
            <div className="avatar">{user.username.slice(0, 1).toUpperCase()}</div>
            <div><strong>{user.username}</strong><small>{user.role}</small></div>
            <button className="quiet-button" onClick={handleLogout}>Log out</button>
          </div>
        </header>

        <section className="page-heading">
          <div>
            <p className="eyebrow">MIRANOVA · SURVEY OPERATIONS</p>
            <h1>{adminPage ? "Administration dashboard" : reviewPage ? "Reviewer dashboard" : pageHeading.title}</h1>
            <p className="muted">{adminPage ? "Manage user access and monitor live survey workflow activity." : reviewPage ? "Review submitted work, prioritize blocking findings, and track your decisions." : pageHeading.description}</p>
          </div>
          <div className="header-actions">
            <span className="engine-pill"><i /> SYNTHETIC WORKSPACE</span>
            {canEdit && <a className="button primary" href="#survey-upload">＋ Upload survey</a>}
          </div>
        </section>

        <div className="synthetic-banner"><strong>SYNTHETIC DATA</strong><span>Fictional Miranova survey · No live BRM/Earnix connection · No DOI filing</span></div>
        {adminPage && <AdminConsole />}
        {reviewPage && <ReviewDashboard onOpen={(uploadId, templateId) => void openReview(uploadId, templateId)} />}
        {submissionsPage && <SubmissionTracker onOpen={(uploadId, templateId) => void openReview(uploadId, templateId)} />}
        {error && <div className="notice error"><span>{error}
          {error.toLowerCase().includes("mappings need confirmation") &&
            <small>Reviewer comments do not verify fields. Check the source evidence and confirm the mappings.</small>}
        </span>
          {error.toLowerCase().includes("mappings need confirmation") &&
            <a className="button secondary compact" href="#scenario-mapping">Review &amp; confirm fields</a>}
          <button onClick={() => setError("")}>×</button>
        </div>}
        {notice && <div className="notice success">{notice}<button onClick={() => setNotice("")}>×</button></div>}

        <section className="stats-grid" hidden={!isOverview}>
          <StatCard label="Current scenarios rated" value={`${ratedComparisons.length}/${selectedComparisons.length || scenarios.length}`} detail="Only matched rated scenarios are totaled" icon="▦" tone="blue" />
          <StatCard label="Premium movement" value={totalChangePercent === null ? "—" : `${totalChangePercent > 0 ? "+" : ""}${totalChangePercent.toFixed(1)}%`} detail={totalChange === null ? "Rate current scenarios to compare" : `${money(totalChange)} across matched scenarios`} icon="↗" tone={totalChange !== null && totalChange > 0 ? "amber" : "green"} />
          <StatCard label="Source traceability" value={`${allMappings.length ? Math.round((sourceLinkedCount / allMappings.length) * 100) : 0}%`} detail={`${sourceLinkedCount} of ${allMappings.length} current fields linked`} icon="⌕" tone="green" />
          <StatCard label="Open exceptions" value={String(openCount)} detail={`${blockingCount} currently blocking`} icon="⚑" tone="violet" />
        </section>

        {canEdit && isOverview && (
          <AnalystDashboard
            premiumIncreases={premiumIncreases}
            premiumDecreases={premiumDecreases}
          />
        )}

        <section
          className={`dashboard-grid ${isSurveyLibrary ? "survey-library-view" : ""}`}
          aria-label={isOverview ? "Premium comparison and quality dashboard" : "Survey library"}
          hidden={!isOverview && !isSurveyLibrary}
        >
          <section className="panel comparison-controls" hidden={!isOverview}>
            <div className="panel-title">
              <div><p className="eyebrow">COMPARISON INPUTS</p><h2>Choose survey periods</h2></div>
              <button className="button secondary compact" onClick={exportComparison} disabled={!ratedComparisons.length}>Export comparison CSV</button>
            </div>
            <div className="comparison-inputs">
              <label>Previous-year synthetic reference
                <select
                  aria-label="Previous-year synthetic reference"
                  value={activePriorVersion}
                  onChange={(event) => {
                    setSelectedPriorVersion(event.target.value);
                    setSelectedComparisonCode("");
                  }}
                  disabled={!historyVersions.length}
                >
                  {historyVersions.map((item) => <option value={item.version} key={item.version}>{item.version}</option>)}
                </select>
              </label>
              <label>Current survey packet
                <select
                  aria-label="Current survey packet"
                  value={upload?.id ?? ""}
                  onChange={(event) => {
                    const next = uploads.find((item) => item.id === Number(event.target.value));
                    if (next) void runAction(() => selectUpload(next));
                  }}
                  disabled={!uploads.length}
                >
                  {uploads.map((item) => <option value={item.id} key={item.id}>{item.survey_version || item.name}</option>)}
                </select>
              </label>
              <div className="comparison-run-meta">
                <span>Latest rating run</span>
                <strong>{lastRatingAt ? new Date(lastRatingAt).toLocaleString() : "No completed runs"}</strong>
              </div>
            </div>
            <p className="chart-footnote">Prior-year figures are versioned synthetic reference records. Current totals include only scenarios with completed simulated ratings; blocked or unrated scenarios are excluded, never treated as zero.</p>
          </section>

          <article className="panel premium-summary" hidden={!isOverview}>
            <div className="panel-title">
              <div><p className="eyebrow">PREMIUM COMPARISON · SIMULATED</p><h2>{activePriorVersion || "Prior year"} vs {upload?.survey_version || "Current survey"}</h2></div>
              <span className="comparison-scope">{ratedComparisons.length} matched / {selectedComparisons.length} scenarios</span>
            </div>
            <div className="premium-figures">
              <div><span>Previous year</span><strong>{ratedComparisons.length ? money(previousTotal) : "—"}</strong><small>{activePriorVersion || "Reference not selected"}</small></div>
              <div><span>Current year</span><strong>{ratedComparisons.length ? money(currentTotal) : "—"}</strong><small>{upload?.survey_version || "Survey not selected"}</small></div>
              <div className={totalChange !== null && totalChange > 0 ? "movement-up" : "movement-down"}>
                <span>Difference</span>
                <strong>{totalChange === null ? "—" : `${totalChange > 0 ? "+" : ""}${money(totalChange)}`}</strong>
                <small>{totalChangePercent === null ? "Waiting for rated scenarios" : `${totalChangePercent > 0 ? "+" : ""}${totalChangePercent.toFixed(1)}%`}</small>
              </div>
            </div>
            <div className="comparison-bars" aria-label="Previous and current matched scenario premium totals">
              <div><span>Previous</span><i><b style={{ width: `${previousTotal || currentTotal ? (previousTotal / Math.max(previousTotal, currentTotal)) * 100 : 0}%` }} /></i><strong>{money(previousTotal)}</strong></div>
              <div><span>Current</span><i><b className="current-bar" style={{ width: `${previousTotal || currentTotal ? (currentTotal / Math.max(previousTotal, currentTotal)) * 100 : 0}%` }} /></i><strong>{money(currentTotal)}</strong></div>
            </div>
          </article>

          <article className="panel reason-analysis" hidden={!isOverview}>
            <div className="panel-title">
              <div><p className="eyebrow">REASON ANALYSIS</p><h2>Explained factor movement</h2></div>
              <span className="count-badge">{categoryRows.length} categories</span>
            </div>
            {categoryRows.length > 0 ? categoryRows.map((item) => {
              const candidate = ratedComparisons
                .map((comparison) => ({
                  comparison,
                  amount: factorImpacts(comparison)
                    .filter((impact) => impact.category === item.category)
                    .reduce((total, impact) => total + impact.amount, 0),
                }))
                .sort((first, second) => Math.abs(second.amount) - Math.abs(first.amount))[0];
              return (
                <button
                  className="reason-row"
                  key={item.category}
                  onClick={() => candidate && setSelectedComparisonCode(candidate.comparison.scenario_code)}
                  aria-label={`View ${item.category} premium impact details`}
                >
                  <span>{item.category}</span>
                  <i><b className={item.amount < 0 ? "negative-impact" : ""} style={{ width: `${Math.max(4, Math.abs(item.amount) / maxCategoryImpact * 100)}%` }} /></i>
                  <strong className={item.amount < 0 ? "negative-impact-text" : ""}>{item.amount > 0 ? "+" : ""}{money(item.amount)}</strong>
                </button>
              );
            }) : <p className="empty-message">Factor reasons appear after at least one current scenario is rated and the selected history includes a factor snapshot.</p>}
            <p className="chart-footnote">Amounts are synthetic factor-attribution deltas and reconcile to the matched scenario premium change when prior factor snapshots are available.</p>
          </article>

          <article className="panel quality-summary" hidden={!isOverview}>
            <div className="panel-title">
              <div><p className="eyebrow">DECISION QUALITY ASSURANCE</p><h2>Review checks</h2></div>
              <span className={`validation-state ${blockingCount ? "attention" : "clear"}`}>{blockingCount ? "Action needed" : "No blockers"}</span>
            </div>
            <div className="quality-checks">
              <div><span>Current ratings</span><strong>{ratedComparisons.length}/{selectedComparisons.length || scenarios.length}</strong></div>
              <div><span>Factor math reconciled</span><strong>{explanationChecks}/{ratedComparisons.filter((item) => item.historical.input_snapshot).length}</strong></div>
              <div><span>Current fields source-linked</span><strong>{sourceLinkedCount}/{allMappings.length}</strong></div>
              <div><span>Open exceptions</span><strong className={blockingCount ? "text-danger" : "text-good"}>{openCount}</strong></div>
              <div><span>Report approval</span><strong>{template?.status ?? "Not generated"}</strong></div>
            </div>
            <p className="chart-footnote">These are live completeness and arithmetic checks, not a measured extraction or explanation accuracy score.</p>
            <div className="quality-links"><a href="#exceptions">Resolve findings</a><a href="#template-preview">Review report &amp; approval</a></div>
          </article>

          <section className="panel comparison-table-panel" hidden={!isOverview}>
            <div className="panel-title">
              <div><p className="eyebrow">SCENARIO-LEVEL CHANGE</p><h2>Click a percentage to drill down</h2></div>
              <span className="count-badge">{selectedComparisons.length} scenarios</span>
            </div>
            <div className="recent-table-wrap">
              <table className="comparison-table">
                <thead><tr><th>SCENARIO</th><th>PREVIOUS PREMIUM</th><th>CURRENT PREMIUM</th><th>CHANGE</th><th>STATUS</th></tr></thead>
                <tbody>
                  {selectedComparisons.map((comparison) => (
                    <tr key={comparison.scenario_code} className={selectedComparison?.scenario_code === comparison.scenario_code ? "selected-row" : ""}>
                      <td><strong>{comparison.scenario_code}</strong><small>{comparison.current_scenario?.description ?? "Synthetic scenario"}</small></td>
                      <td>{money(comparison.historical.prior_premium)}</td>
                      <td>{money(comparison.current_premium)}</td>
                      <td>
                        <button
                          className="comparison-change"
                          disabled={comparison.current_premium === null}
                          onClick={() => setSelectedComparisonCode(comparison.scenario_code)}
                          aria-label={`View ${comparison.scenario_code} change reasons`}
                        >
                          {comparison.change_percent === null ? "Not rated" : `${comparison.change_percent > 0 ? "+" : ""}${comparison.change_percent.toFixed(1)}%`}
                        </button>
                      </td>
                      <td><span className={`document-status ${comparison.current_premium === null ? "status-pending" : ""}`}>{comparison.current_premium === null ? "Not rated / blocked" : ratingModeLabel(comparison.current_run?.engine_mode ?? "NOT_RATED")}</span></td>
                    </tr>
                  ))}
                  {selectedComparisons.length === 0 && <tr><td colSpan={5} className="empty-row">No historical comparison rows are available for this survey.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          {selectedComparison && (
            <section className="panel comparison-drilldown" hidden={!isOverview} aria-label={`${selectedComparison.scenario_code} premium change details`}>
              <div className="panel-title">
                <div><p className="eyebrow">CLICKABLE DRILL-DOWN · {selectedComparison.scenario_code}</p><h2>Changed inputs, factors, calculations &amp; evidence</h2></div>
                <span className="comparison-scope">{money(selectedComparison.historical.prior_premium)} → {money(selectedComparison.current_premium)}</span>
              </div>
              {!selectedComparison.historical.input_snapshot && <p className="review-blocker">No structured prior-year input/factor snapshot is available for this version. Premium movement is shown, but its cause is not attributed.</p>}
              {selectedComparison.current_premium === null && <p className="review-blocker">No completed current rating exists for this scenario. Resolve blocking validation findings and run the simulated rating before comparing.</p>}
              <div className="drilldown-columns">
                <div>
                  <h3>Input changes</h3>
                  {selectedInputChanges.length > 0 ? (
                    <div className="drill-input-list">
                      {selectedInputChanges.map((item) => <div key={item.label}><strong>{item.label}</strong><span>{item.previous} <b>→</b> {item.current}</span><small>{item.category}</small></div>)}
                    </div>
                  ) : <p className="empty-message">{selectedComparison.historical.input_snapshot ? "No mapped scenario input differences." : selectedComparison.historical.change_note}</p>}
                  <h3>Factor impact</h3>
                  {selectedImpacts.length > 0 ? (
                    <div className="drill-input-list">
                      {selectedImpacts.map((impact) => <div key={impact.factor}><strong>{impact.factor}</strong><span>{impact.previous.toFixed(3)} → {impact.current.toFixed(3)} · {impact.amount > 0 ? "+" : ""}{money(impact.amount)}</span><small>{impact.category}</small></div>)}
                    </div>
                  ) : <p className="empty-message">Factor attribution is unavailable until both a historical factor snapshot and current rating trace exist.</p>}
                  {selectedInputChanges.some((item) => item.label === "Deductible") &&
                    <p className="chart-footnote">The deductible changed, but the current synthetic simulator does not use deductible as a rating factor.</p>}
                </div>
                <div>
                  <h3>Calculation trace · {selectedComparison.current_run ? ratingModeLabel(selectedComparison.current_run.engine_mode) : "NOT RATED"}</h3>
                  {(selectedComparison.calculation_trace?.length ?? 0) > 0 ? (
                    <ol className="drill-trace">
                      {selectedComparison.calculation_trace?.map((step) => <li key={`${selectedComparison.scenario_code}-${step.step_order}`}><span>{step.step_name}</span><strong>{step.factor_name} × {step.factor_value}</strong><small>{money(step.running_premium)} · {step.note}</small></li>)}
                    </ol>
                  ) : <p className="empty-message">No current calculation trace is available.</p>}
                  <h3>Source evidence</h3>
                  <p className="source-reference">Previous reference: {selectedComparison.historical.input_snapshot?.source_reference ?? `${selectedComparison.historical.factor_version} · ${selectedComparison.historical.change_note}`}</p>
                  {selectedScenario?.mappings.filter((mapping) => mapping.source_instruction_id !== null).slice(0, 5).map((mapping) => (
                    <article className="drill-evidence" key={mapping.id}>
                      <strong>{mapping.field_name.replaceAll("_", " ")}: {mapping.mapped_value ?? "Not provided"}</strong>
                      <small>{mapping.source?.document_name ?? "Current survey"} · {sourceLocation(mapping.source)}</small>
                      <p>{mapping.source?.source_text ?? mapping.source_text ?? "No supporting excerpt."}</p>
                    </article>
                  ))}
                  {!selectedScenario?.mappings.some((mapping) => mapping.source_instruction_id !== null) && <p className="empty-message">Current source citations are not available for this scenario.</p>}
                </div>
              </div>
            </section>
          )}

          <section className="panel recent-documents" id="recent-documents">
            <div className="panel-title">
              <div><p className="eyebrow">SURVEY LIBRARY</p><h2>Recent surveys</h2></div>
              <span className="count-badge">{uploads.length} packets</span>
            </div>
            <div className="recent-table-wrap">
              <table className="recent-table">
                <thead><tr><th>SURVEY VERSION</th><th>SOURCE PACKET</th><th>SCENARIOS</th><th>STATE</th><th>STATUS</th><th /></tr></thead>
                <tbody>
                  {uploads.map((item) => (
                    <tr key={item.id} className={upload?.id === item.id ? "selected-row" : ""}>
                      <td><strong>{item.survey_version || "Unversioned"}</strong><small>{item.effective_date || "Effective date not set"}</small></td>
                      <td>{item.name}</td>
                      <td>{item.scenario_count}/6</td>
                      <td>{item.state}</td>
                      <td><span className="document-status">{item.status}</span></td>
                      <td><button className="table-action" onClick={() => void runAction(() => selectUpload(item))}>Open</button></td>
                    </tr>
                  ))}
                  {uploads.length === 0 && <tr><td colSpan={6} className="empty-row">No survey packets yet. Upload synthetic instructions to begin.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </section>

        {activeSection === "#survey-upload" && (
          <section className="panel upload-panel" id="survey-upload">
            <div className="panel-title"><div><p className="eyebrow">START HERE</p><h2>Upload survey instructions</h2></div><span className="step-number">01</span></div>
            <p className="muted">Add a synthetic PDF, Word (.docx), or Excel (.xlsx) instruction packet. Source text stays attached to each extracted scenario.</p>
            <form className="upload-row" onSubmit={handleUpload}>
              <label className="file-picker">
                <input type="file" accept=".pdf,.docx,.xlsx" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
                <span className="file-icon">↑</span><span>{file?.name ?? "Choose a PDF, Word (.docx), or Excel (.xlsx)"}</span>
              </label>
              <button className="button primary" disabled={!file || busy}>{busy ? "Processing…" : "Upload & extract"}</button>
            </form>
            <div className="sample-downloads">
              <span>Download synthetic sample files to test uploads:</span>
              <a className="button secondary compact" href="/api/uploads/samples/miranova_synthetic_survey_2027_formatted.pdf" download>PDF sample</a>
              <a className="button secondary compact" href="/api/uploads/samples/miranova_synthetic_survey_2027_scenarios.docx" download>Word sample</a>
              <a className="button secondary compact" href="/api/uploads/samples/miranova_synthetic_survey_2027_scenarios.xlsx" download>Excel sample</a>
            </div>
          </section>
        )}

        {upload && (
          <>
            <section className="panel survey-strip" hidden={isOverview || isSurveyLibrary}>
              <div className="survey-file-icon">{upload.name.split(".").pop()?.toUpperCase() ?? "FILE"}</div>
              <div className="survey-info"><strong>{upload.name}</strong><small>{upload.state} · {upload.survey_version} · {upload.status}</small></div>
              <select aria-label="Select survey" value={upload.id} onChange={(event) => {
                const next = uploads.find((item) => item.id === Number(event.target.value));
                if (next) void runAction(() => selectUpload(next));
              }}>
                {uploads.map((item) => <option value={item.id} key={item.id}>{item.survey_version || item.name}</option>)}
              </select>
              <label className="button secondary compact upload-again">
                Add another
                <input type="file" accept=".pdf,.docx,.xlsx" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
              </label>
              {file && <button className="button primary compact" onClick={() => void uploadSelectedFile()}>Upload</button>}
            </section>

            <div className="content-grid detail-view" hidden={!isDetailSection}>
              <section
                className="panel scenarios-panel"
                id="scenario-mapping"
                hidden={activeSection !== "#scenario-mapping"}
              >
                <div className="panel-title">
                  <div><p className="eyebrow">01 · SCENARIO MAPPING</p><h2>Survey scenarios <span className="count-badge">{scenarios.length}</span></h2></div>
                  {canEdit && <button className="button secondary compact" onClick={() => selected && void runScenario(selected, "validate")} disabled={!selected || busy}>Run checks</button>}
                </div>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>SCENARIO</th><th>PROFILE</th><th>VEHICLE</th><th>LIMITS</th><th>STATUS</th></tr></thead>
                    <tbody>
                      {scenarios.map((item) => {
                        const open = item.exceptions.filter((exception) => exception.status === "Open");
                        const needsMappingReview = item.mappings.some((mapping) => mapping.verification_status !== "Verified");
                        const state = open.some((exception) => exception.is_blocking) || needsMappingReview
                          ? "Needs review" : open.length ? "Flagged" : "Ready";
                        return <tr key={item.id} className={selected?.id === item.id ? "selected-row" : ""} onClick={() => setSelectedId(item.id)}>
                          <td><strong className="scenario-code">{item.scenario_code}</strong><small>{item.description}</small></td>
                          <td>{item.driver_profile ?? "—"}</td>
                          <td>{item.vehicle_year ?? "—"} {item.vehicle_type ?? ""}</td>
                          <td>{item.limits ?? "—"}</td>
                          <td><span className={`status ${state === "Ready" ? "good" : state === "Flagged" ? "warning" : "critical"}`}><i />{state}</span></td>
                        </tr>;
                      })}
                      {scenarios.length === 0 && <tr><td colSpan={5} className="empty-row">No scenarios found in this document.</td></tr>}
                    </tbody>
                  </table>
                </div>
                {selected && (
                  <div className="scenario-detail">
                    <div className="detail-heading"><div><p className="eyebrow">SOURCE EVIDENCE</p><h3>{selected.scenario_code} · {selected.description}</h3></div>
                      <div className="detail-actions">
                        {(canEdit || isReviewer) && selected.mappings.some((item) => item.verification_status !== "Verified") &&
                          <button className="button secondary compact" onClick={() => void confirmScenarioMappings(selected)} disabled={busy}>Confirm sourced fields</button>}
                        {canEdit && <button className="button primary compact" onClick={() => void runScenario(selected, "rate")} disabled={busy}>Run rating</button>}
                      </div>
                    </div>
                    <div className="mapping-list">
                      {selected.mappings.map((mapping) => (
                        <article className="mapping-row" key={mapping.id}>
                          <div className="mapping-label">{mapping.field_name.replaceAll("_", " ")}</div>
                          <div className="mapping-value">
                            <input
                              className="mapping-edit"
                              aria-label={`${mapping.field_name} value`}
                              value={mappingDrafts[mapping.id] ?? mapping.mapped_value ?? ""}
                              placeholder="Not provided"
                              onChange={(event) => setMappingDrafts((drafts) => ({
                                ...drafts,
                                [mapping.id]: event.target.value,
                              }))}
                              disabled={!canEdit || Boolean(template && ["Ready for Review", "Approved"].includes(template.status))}
                            />
                            {canEdit && mappingDrafts[mapping.id] !== undefined &&
                              mappingDrafts[mapping.id] !== (mapping.mapped_value ?? "") &&
                              <button className="text-button" onClick={() => void saveMapping(mapping)}>Save value</button>}
                          </div>
                          <div className="mapping-source">
                            <span>{mapping.source?.document_name ?? "Source pending"} · {sourceLocation(mapping.source)}</span>
                            <small>{mapping.source_text ?? "No supporting excerpt"}</small>
                          </div>
                          <div className="mapping-state">{mapping.verification_status}
                            {(canEdit || isReviewer) && mapping.verification_status !== "Verified" && mapping.source_instruction_id &&
                              <button className="text-button" onClick={() => void confirmMapping(mapping)}>Confirm</button>}
                          </div>
                        </article>
                      ))}
                    </div>
                    {requirements.length > 0 && (
                      <div className="requirements-block">
                        <p className="eyebrow">EXTRACTED INSTRUCTIONS</p>
                        {requirements.slice(0, 4).map((item) => (
                          <article className="requirement-row" key={item.id}>
                            <strong>{item.requirement_type.replaceAll("_", " ")}</strong>
                            <span>{item.description}</span>
                            <small>{item.source?.document_name ?? "Source"} · {sourceLocation(item.source)} · {Math.round(item.confidence * 100)}% confidence</small>
                            {item.source?.source_text && <blockquote>{item.source.source_text.slice(0, 240)}</blockquote>}
                          </article>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </section>

              <aside className="right-column" hidden={activeSection === "#scenario-mapping"}>
                <section className="panel validation-panel" hidden={activeSection !== "#exceptions"}>
                  <div className="panel-title">
                    <div><p className="eyebrow">LIVE RULE CHECKS</p><h2>Validation checks</h2></div>
                    <span className={`validation-state ${blockingCount ? "attention" : "clear"}`}>
                      {blockingCount ? "Review needed" : "Clear"}
                    </span>
                  </div>
                  <div className="validation-metrics">
                    <div><span>Blocking findings</span><strong className={blockingCount ? "text-danger" : "text-good"}>{blockingCount}</strong></div>
                    <div><span>Fields to confirm</span><strong>{pendingMappingCount}</strong></div>
                  </div>
                  <div className="validation-list">
                    {allExceptions.slice(0, 3).map(({ scenario, exception }) => (
                      <div className="validation-row" key={exception.id}>
                        <span className={`validation-dot ${exception.is_blocking ? "critical" : "warning"}`} />
                        <div><strong>{scenario.scenario_code} · {exception.exception_type}</strong><small>{exception.rule_id} · {exception.status}</small></div>
                      </div>
                    ))}
                    {allExceptions.length === 0 && <p className="empty-message">No validation findings.</p>}
                  </div>
                  <a className="panel-link" href="#exceptions">Review all findings <span>→</span></a>
                </section>

                <section className="panel activity-panel" hidden={activeSection !== "#audit-panel"}>
                  <div className="panel-title">
                    <div><p className="eyebrow">AUDIT STREAM</p><h2>Activity timeline</h2></div>
                    <button className="text-button" onClick={() => void showAudit()} disabled={busy}>
                      {audit.length ? "Refresh" : "Load"}
                    </button>
                  </div>
                  {audit.length > 0 ? (
                    <div className="activity-list">
                      {audit.slice(-4).reverse().map((event) => (
                        <div className="activity-row" key={event.id}>
                          <span className="audit-dot" />
                          <div><strong>{event.action.replaceAll("_", " ")}</strong><small>{event.actor} · {event.detail}</small></div>
                          <time>{new Date(event.occurred_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>
                        </div>
                      ))}
                    </div>
                  ) : <p className="empty-message activity-empty">Load the survey audit stream to see recent actions.</p>}
                </section>

                <section className="panel history-panel" id="history-review" hidden={activeSection !== "#history-review"}>
                  <div className="panel-title"><div><p className="eyebrow">02 · HISTORICAL REVIEW</p><h2>Premium movement</h2></div><span className="mini-icon violet">↗</span></div>
                  <p className="muted small">Compare simulated results with versioned synthetic survey records.</p>
                  <div className="history-list">
                    {comparisons.slice(0, 5).map((item, index) => (
                      <div className="history-row" key={`${item.scenario_code}-${item.historical.survey_version}-${index}`}>
                        <div><strong>{item.scenario_code}</strong><small>{item.historical.survey_version} · {item.historical.factor_version}</small><small>{item.historical.change_note}</small></div>
                        <div className="history-numbers"><strong>{money(item.current_premium)}</strong><small>{item.change_percent == null ? "Not rated" : `${item.change_percent > 0 ? "+" : ""}${item.change_percent}%`}</small></div>
                      </div>
                    ))}
                    {comparisons.length === 0 && <p className="empty-message">Historical comparison appears after rating or seeding.</p>}
                  </div>
                </section>

                <section className="panel template-panel" id="template-preview" hidden={activeSection !== "#template-preview"}>
                  <div className="panel-title"><div><p className="eyebrow">03 · REVIEW TEMPLATE</p><h2>Submission preview</h2></div><span className="mini-icon blue">▤</span></div>
                  <div className="template-preview">
                    <div className="template-preview-head"><span>SYNTHETIC DATA</span><span>v{template?.version ?? "—"}</span></div>
                    {template?.correction_comment && <div className="template-status">Reviewer correction note: {template.correction_comment}</div>}
                    <div className="template-preview-row"><span>Scenarios mapped</span><strong>{scenarios.length} / 6</strong></div>
                    <div className="template-preview-row"><span>Open exceptions</span><strong className={blockingCount ? "text-danger" : ""}>{openCount}</strong></div>
                    <div className="template-preview-row"><span>Rating provenance</span><strong>{templateRatingProvenance}</strong></div>
                    <div className="template-status">{template?.status ?? "No template generated"}</div>
                  </div>
                  {templateValues.length > 0 && (
                    <div className="template-table-wrap">
                      <table className="template-table">
                        <thead><tr><th>SCENARIO</th><th>DRIVER</th><th>VEHICLE</th><th>PREMIUM</th><th>ENGINE VERSION</th><th>MODE</th></tr></thead>
                        <tbody>
                          {scenarios.map((scenario) => {
                            const values = Object.fromEntries(
                              templateValues
                                .filter((item) => item.scenario_code === scenario.scenario_code)
                                .map((item) => [item.column_name, item.value]),
                            );
                            return <tr key={scenario.scenario_code}>
                              <td>{scenario.scenario_code}</td>
                              <td>{values.driver_profile || "—"}</td>
                              <td>{values.vehicle_year || "—"} {values.vehicle_type || ""}</td>
                              <td>{values.premium ? money(Number(values.premium)) : "—"}</td>
                              <td>{values.engine_version ? `${values.engine_version} / ${values.configuration_version}` : "—"}</td>
                              <td>{ratingModeLabel(values.rating_mode || "NOT_RATED")}</td>
                            </tr>;
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                  <div className="template-actions">
                    {templateFeedback && <p className="template-feedback" role="status">{templateFeedback}</p>}
                    {canEdit && <button className="button primary full" onClick={() => void generateTemplate()} disabled={!upload || !scenarios.length || busy || generatingTemplate}>{generatingTemplate ? "Generating preview…" : template ? "Generate new version" : "Generate preview"}</button>}
                    {canEdit && template?.status === "Draft" && <button className="button secondary full" onClick={submitTemplate} disabled={busy}>Submit for review</button>}
                    {isReviewer && template?.status === "Ready for Review" &&
                      <button className="button secondary full" onClick={() => void returnTemplateForCorrections()} disabled={busy}>
                        Request corrections
                      </button>}
                    {isReviewer && template?.status === "Ready for Review" && <>
                      <button className="button primary full" onClick={() => void reviewTemplate("approve")} disabled={busy || blockingCount > 0}>Approve template</button>
                      <button className="button danger-quiet full" onClick={() => void reviewTemplate("reject")} disabled={busy}>Reject with reason</button>
                    </>}
                    {template?.status === "Approved" && <a className="button primary full report-download" href={`/api/templates/${template.id}/report`}>Download final validation report</a>}
                  </div>
                  {isReviewer && template?.status === "Ready for Review" && blockingCount > 0 &&
                    <p className="review-blocker">{blockingCount} blocking exception(s) must be resolved before approval.</p>}
                </section>
              </aside>
            </div>

            <section className="panel exceptions-panel" id="exceptions" hidden={activeSection !== "#exceptions"}>
              <div className="panel-title"><div><p className="eyebrow">REVIEW QUEUE</p><h2>Exceptions <span className="count-badge">{openCount} open</span></h2></div></div>
              <div className="exception-list">
                {allExceptions.map(({ scenario, exception }) => (
                  <article className={`exception-item ${exception.is_blocking ? "blocking" : ""}`} key={exception.id}>
                    <div className="exception-symbol">{exception.is_blocking ? "!" : "i"}</div>
                    <div><strong>{scenario.scenario_code} · {exception.exception_type}</strong><p>{exception.observed_value}</p><p>{exception.expected_behavior}</p><small>{exception.rule_id} · {exception.affected_field} · {exception.status}</small></div>
                    {isReviewer && exception.status === "Open" &&
                      <button className="button secondary compact" onClick={() => void resolveException(scenario.id, exception)}>Resolve</button>}
                  </article>
                ))}
                {allExceptions.length === 0 && <p className="empty-message">No exceptions were raised for this survey.</p>}
              </div>
            </section>

            <section className="panel audit-panel" id="audit-panel" hidden={activeSection !== "#audit-panel"}>
                <div className="panel-title">
                  <div><p className="eyebrow">04 · AUDIT REPLAY</p><h2>Evidence history</h2></div>
                  <div className="audit-actions">
                    <span className="count-badge">{audit.length} events</span>
                    <button className="button secondary compact" onClick={() => void showAudit()} disabled={busy}>
                      {audit.length ? "Refresh" : "Load audit"}
                    </button>
                  </div>
                </div>
                {audit.length > 0 ? (
                <div className="audit-list">
                  {audit.map((event) => <div className="audit-row" key={event.id}>
                    <span className="audit-dot" /><div><strong>{event.action.replaceAll("_", " ")}</strong><small>{event.actor} · {event.entity_type} · {event.detail}</small></div>
                    <time>{new Date(event.occurred_at).toLocaleString()}</time>
                  </div>)}
                </div>
                ) : <p className="empty-message audit-empty">Select this tab or use Load audit to retrieve survey events.</p>}
                {auditReplay && (
                  <details className="audit-replay">
                    <summary>
                      Consolidated evidence replay · {auditReplay.documents.length} documents ·{" "}
                      {auditReplay.scenarios.length} scenarios · {auditReplay.templates.length} templates
                    </summary>
                    <div className="audit-replay-content">
                      <h3>Source documents</h3>
                      {auditReplay.documents.map(({ document, source_instructions }) => (
                        <details key={document.filename}>
                          <summary>
                            {document.filename} · {document.status} · {document.page_count ?? 0}{" "}
                            {document.filename.toLowerCase().endsWith(".pdf") ? "pages" : "source sections"}
                          </summary>
                          <div className="audit-evidence-list">
                            {source_instructions.map((instruction) => (
                              <article key={instruction.page_number}>
                                <strong>{instruction.section_ref ?? `Page ${instruction.page_number}`}</strong>
                                <p>{instruction.source_text}</p>
                              </article>
                            ))}
                          </div>
                        </details>
                      ))}

                      <h3>Extracted requirements</h3>
                      <div className="audit-evidence-list">
                        {auditReplay.requirements.map((requirement) => (
                          <article key={requirement.id}>
                            <strong>{requirement.requirement_type.replaceAll("_", " ")}</strong>
                            <p>{requirement.description}</p>
                            <small>
                              {requirement.verification_status} ·{" "}
                              {requirement.source
                                ? `${requirement.source.document_name} · ${sourceLocation(requirement.source)}`
                                : "No source citation"}
                            </small>
                            {requirement.source && <p>{requirement.source.source_text}</p>}
                          </article>
                        ))}
                        {auditReplay.requirements.length === 0 && <p>No extracted requirements.</p>}
                      </div>

                      <h3>Historical reference records</h3>
                      <div className="audit-evidence-list">
                        {auditReplay.historical_records.map((record, index) => (
                          <article key={`${record.scenario_code}-${record.survey_version}-${index}`}>
                            <strong>{record.scenario_code} · {record.survey_version}</strong>
                            <p>{money(record.prior_premium)} · factor {record.factor_version} · effective {record.effective_date}</p>
                            <small>{record.change_note}</small>
                          </article>
                        ))}
                        {auditReplay.historical_records.length === 0 && <p>No historical reference records.</p>}
                      </div>

                      <h3>Scenario mappings and rating runs</h3>
                      {auditReplay.scenarios.map(({ scenario, mappings, rating_runs, exceptions }) => (
                        <details key={scenario.id}>
                          <summary>
                            {scenario.scenario_code} · {scenario.description} · {mappings.length} mapped fields · {rating_runs.length} rating runs
                          </summary>
                          <div className="audit-evidence-list">
                            <h4>Source-linked fields</h4>
                            {mappings.map((mapping) => (
                              <article key={mapping.id}>
                                <strong>{mapping.field_name.replaceAll("_", " ")}: {mapping.mapped_value ?? "Not provided"}</strong>
                                <small>
                                  {mapping.verification_status} ·{" "}
                                  {mapping.source
                                    ? `${mapping.source.document_name} · ${sourceLocation(mapping.source)}`
                                    : "No source citation"}
                                </small>
                                <p>{mapping.source?.source_text ?? mapping.source_text ?? "No supporting excerpt."}</p>
                              </article>
                            ))}

                            {rating_runs.map(({ rating_run, configuration, inputs, outputs, calculation_trace }) => (
                              <details key={`${scenario.id}-${rating_run.run_at}`}>
                                <summary>
                                  {ratingModeLabel(rating_run.engine_mode)} · {money(rating_run.output_premium)} · {rating_run.run_at}
                                </summary>
                                <p>
                                  {rating_run.engine_name ?? "Unknown engine"} · engine {rating_run.engine_version ?? "—"} · config {rating_run.configuration_version ?? "—"}
                                </p>
                                {configuration && <p>
                                  Effective {configuration.effective_date} · base {money(configuration.base_premium)} · young {configuration.age_factor_young} · experienced {configuration.age_factor_experienced} · SUV {configuration.suv_factor} · higher limits {configuration.higher_limits_factor} · home discount {configuration.home_discount}
                                </p>}
                                <div className="audit-run-columns">
                                  <div><h4>Inputs</h4><ul>{inputs.map((item) => <li key={item.field_name}>{item.field_name}: {item.field_value}</li>)}</ul></div>
                                  <div><h4>Outputs</h4><ul>{outputs.map((item, index) => <li key={`${item.field_name}-${index}`}>{item.field_name}: {item.field_value}</li>)}</ul></div>
                                </div>
                                <h4>Calculation trace</h4>
                                <ol>{calculation_trace.map((step) => (
                                  <li key={step.step_order}>
                                    {step.step_name}: {step.factor_name} × {step.factor_value} → {money(step.running_premium)} ({step.note})
                                  </li>
                                ))}</ol>
                              </details>
                            ))}

                            {exceptions.length > 0 && <>
                              <h4>Exceptions and resolutions</h4>
                              {exceptions.map((exception) => (
                                <article key={exception.id}>
                                  <strong>{exception.rule_id} · {exception.exception_type} · {exception.status}</strong>
                                  <p>{exception.affected_field}: {exception.observed_value}</p>
                                  <p>{exception.expected_behavior}</p>
                                  {exception.resolution && <small>Resolution: {exception.resolution.resolution_comment}</small>}
                                </article>
                              ))}
                            </>}
                          </div>
                        </details>
                      ))}

                      {auditReplay.exceptions.some((exception) => exception.scenario_id === null) && <>
                        <h3>Upload-level exceptions</h3>
                        <div className="audit-evidence-list">
                          {auditReplay.exceptions.filter((exception) => exception.scenario_id === null).map((exception) => (
                            <article key={exception.id}>
                              <strong>{exception.rule_id} · {exception.exception_type} · {exception.status}</strong>
                              <p>{exception.affected_field}: {exception.observed_value}</p>
                              <p>{exception.expected_behavior}</p>
                              {exception.resolution && <small>Resolution: {exception.resolution.resolution_comment}</small>}
                            </article>
                          ))}
                        </div>
                      </>}

                      <h3>Template versions and decisions</h3>
                      {auditReplay.templates.map(({ template: replayTemplate, columns, values, approval }) => (
                        <details key={replayTemplate.id}>
                          <summary>Version {replayTemplate.version} · {replayTemplate.status} · {values.length} values</summary>
                          <p>
                            Columns: {columns.map((column) => column.column_name).join(", ") || "None"}
                          </p>
                          {approval && <p>Decision: {approval.decision} · {approval.comment}</p>}
                          <div className="table-wrap">
                            <table>
                              <thead><tr><th>SCENARIO</th><th>FIELD</th><th>VALUE</th><th>SOURCE</th></tr></thead>
                              <tbody>{values.map((value, index) => (
                                <tr key={`${value.scenario_code}-${value.column_name}-${index}`}>
                                  <td>{value.scenario_code}</td>
                                  <td>{value.column_name}</td>
                                  <td>{value.value || "—"}</td>
                                  <td>{value.source
                                    ? `${value.source.document_name} · ${sourceLocation(value.source)}`
                                    : value.is_mapped ? "No citation" : "Unmapped"}</td>
                                </tr>
                              ))}</tbody>
                            </table>
                          </div>
                        </details>
                      ))}
                    </div>
                  </details>
                )}
            </section>
          </>
        )}

        {!upload && !isOverview && !isSurveyLibrary && activeSection !== "#survey-upload" && (
          <section className="panel empty-workspace">
            <div className="panel-title">
              <div><p className="eyebrow">NO SURVEY SELECTED</p><h2>Upload instructions to continue</h2></div>
            </div>
            <p className="muted">Choose a synthetic survey packet before reviewing extraction, validation, history, templates, or activity.</p>
            <a className="button primary" href="#survey-upload">Go to upload</a>
          </section>
        )}
      </main>
    </div>
  );
}

function SyntheticMark() {
  return <div className="synthetic-mark"><span>◆</span> SYNTHETIC DATA ONLY</div>;
}

function StatCard({ label, value, detail, icon, tone }: {
  label: string; value: string; detail: string; icon: string; tone: string;
}) {
  return <article className="stat-card"><div className={`stat-icon ${tone}`}>{icon}</div>
    <div><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>
  </article>;
}

export default App;
