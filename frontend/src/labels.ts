import type { CommentSection, CommentStatus, ContentLevels, DeliveryStage, Role, Status } from "./types";

export const STATUS: Record<Status, string> = {
  draft: "Draft",
  submitted: "Awaiting team",
  in_review: "In review",
  changes_requested: "Changes requested",
  approved: "Approved",
  development_complete: "Development complete",
  test_deployed: "Test deployment complete",
  production_deployed: "Production deployment complete",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};
/** Approved, and the stages after it. */
export const APPROVED_STAGES: Status[] = ["approved", "development_complete", "test_deployed", "production_deployed"];
export const STAGE: Record<DeliveryStage, { label: string; action: string; checks: string }> = {
  development_complete: {
    label: "Development complete", action: "Mark development complete",
    checks: "Static analysis checks that the code uses the approved model and nothing else.",
  },
  test_deployed: {
    label: "Test deployment complete", action: "Mark test deployment complete",
    checks: "Compliance tools check the test deployment.",
  },
  production_deployed: {
    label: "Production deployment complete", action: "Mark production deployment complete",
    checks: "Monitoring of data security and prompts starts on the deployment URL.",
  },
};
export const ROLE: Record<Role, string> = {
  R: "Responsible",
  A: "Accountable",
  C: "Consulted",
  I: "Informed",
};
export const ROLE_HELP: Record<Role, string> = {
  R: "Edits and reviews",
  A: "Makes the decision",
  C: "Reviews",
  I: "Is told the outcome",
};
export const BENEFIT: Record<string, string> = {
  efficiency: "Efficiency gain",
  cost: "Cost reduction",
  quality: "Quality improvement",
  time: "Time saved",
  revenue: "Revenue growth",
  other: "Other",
};
export const PERIOD: Record<string, string> = { daily: "per day", weekly: "per week", monthly: "per month" };
export const SENSITIVITY: Record<string, string> = {
  public: "Public",
  internal: "Internal",
  confidential: "Confidential",
  restricted: "Restricted",
};
/** What the proposer declares about the data. Each is answered yes or no. */
export const DATA_DECLARATIONS = {
  uses_personal_data: { label: "Personal data", hint: "Anything about an identifiable person, such as a work history." },
  uses_pii: { label: "PII", hint: "Identifying details, such as a name, email or ID number." },
  uses_financial_data: { label: "Financial data", hint: "Such as bank or card details, salaries, or unpublished results." },
  uses_phi: { label: "PHI", hint: "Health details about a person, such as a diagnosis." },
} as const;
/** Harmful content, on the scale Microsoft Foundry guardrails use. */
export const CONTENT_RISKS = {
  hate_sensitivity: "Hate",
  sexual_sensitivity: "Sexual",
  self_harm_sensitivity: "Self-harm",
  violence_sensitivity: "Violence",
} as const;
export const COMMENT_SECTION: Record<CommentSection, string> = {
  general: "The proposal as a whole",
  purpose: "What is being augmented",
  data_sources: "Data sources",
  benefits: "Benefits",
  budget: "Budget",
  risk: "Risk and security",
  team: "RACI team",
};
export const COMMENT_STATUS: Record<CommentStatus, string> = { open: "Open", resolved: "Resolved", rejected: "Rejected" };
export const CONTENT_LEVEL: Record<string, string> = { off: "Off", low: "Low", medium: "Medium", high: "High" };
export const CONTENT_LEVEL_HELP: Record<string, string> = {
  off: "blocks nothing",
  low: "blocks severe content only",
  medium: "blocks moderate and severe content",
  high: "blocks even mild content",
};
const LEVELS = Object.keys(CONTENT_LEVEL); // least to most strict
/** The risks a model isn't approved for at the levels needed. The API applies the same rule. */
export const shortfalls = (model: ContentLevels, needed: ContentLevels) =>
  (Object.keys(CONTENT_RISKS) as (keyof ContentLevels)[])
    .filter((key) => !model[key] || LEVELS.indexOf(model[key]) < LEVELS.indexOf(needed[key]))
    .map((key) => CONTENT_RISKS[key].toLowerCase());
export const SOURCE_KIND: Record<string, string> = {
  sharepoint_site: "SharePoint site",
  sharepoint_folder: "SharePoint folder",
  database: "Database",
  external_url: "External URL",
  other: "Other",
};
export const RISK: Record<number, string> = { 1: "Low", 2: "Medium", 3: "High" };
export const AUDIENCE: Record<string, string> = { internal: "Internal", external: "External" };
export const KIND: Record<string, string> = { application: "Application", system: "System", service: "Service" };
export const FIELD: Record<string, string> = {
  audience: "Internal or external",
  ai_approach: "How AI would be used",
  ai_cost: "Ongoing AI cost",
  ai_cost_period: "AI cost period",
  ai_model: "AI model",
  any_ai_model: "Any approved model",
  no_data_sources: "Uses no data",
  data_sources: "Data sources",
  is_cio: "CIO",
  is_cio_team: "CIO team",
  uses_personal_data: "Personal data",
  uses_pii: "PII",
  uses_financial_data: "Financial data",
  uses_phi: "PHI",
  hate_sensitivity: "Sensitivity to hate",
  sexual_sensitivity: "Sensitivity to sexual content",
  self_harm_sensitivity: "Sensitivity to self-harm",
  violence_sensitivity: "Sensitivity to violence",
  external_disclosure: "Telling people it is AI",
  external_failure_impact: "If the AI is wrong",
  team: "RACI team",
  is_active: "Active",
  is_verified: "Verified",
  is_admin: "Admin",
  is_manager: "Manager",
  statement: "Control",
  shadow_ai: "Shadow AI",
  short_name: "Short name",
  lowest_tier: "Lowest risk tier",
  critical_from: "Critical from",
  tested_by: "Tested by",
  test_method: "How we test it",
  job_title: "Job title",
  // Names from before organizations, still found in older audit entries.
  is_system_admin: "System administrator",
  is_governance_admin: "Governance administrator",
};
export const fieldName = (key: string) =>
  FIELD[key] ?? (key[0].toUpperCase() + key.slice(1)).replaceAll("_", " ");

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const usdCents = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
export const money = (value: number | null | undefined) =>
  value == null ? "Not set" : (Number.isInteger(value) ? usd : usdCents).format(value);

const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const dayTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
export const date = (value: string | null) => (value ? day.format(new Date(value)) : "Never");
export const dateTime = (value: string) => dayTime.format(new Date(value));

export function payback(months: number | null) {
  if (months == null) return "Not covered by the dollar benefits";
  if (months === 0) return "Immediate";
  return months < 24 ? `${months} months` : `${(months / 12).toFixed(1)} years`;
}
/** The trust bar. A control's short name usually starts with its domain's letter. */
export const DOMAIN: Record<string, string> = {
  G: "Governance and ownership",
  D: "Data and knowledge",
  Q: "Quality and grounding",
  S: "Security",
  C: "Cost",
  R: "Release and change",
  O: "Operations and evidence",
  T: "Tools and MCP",
};
export const RISK_TIER = { low: "Low", medium: "Medium", high: "High" } as const;
export const TIER_MEANING = {
  low: "Internal productivity, no sensitive data, no actions.",
  medium: "Customer-facing, or handles personal or confidential data.",
  high: "Automated decisions about people or money, regulated data or industries (HIPAA, financial, biometric), or actions that change data.",
} as const;
export const TIER_FROM = { low: "Low (all tiers)", medium: "Medium (and High)", high: "High only" } as const;
