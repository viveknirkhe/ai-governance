export type Role = "R" | "A" | "C" | "I";
export type Status =
  | "draft" | "submitted" | "in_review" | "changes_requested" | "approved"
  | "development_complete" | "test_deployed" | "production_deployed" | "rejected" | "withdrawn";
/** Stages reported after approval, in order. */
export type DeliveryStage = "development_complete" | "test_deployed" | "production_deployed";

export interface Person {
  id: number;
  full_name: string;
  email: string;
  job_title: string;
  department: number | null;
  department_name: string | null;
  is_active: boolean;
}
export interface Roles {
  /** Manages the organization's people. */
  is_admin: boolean;
  /** Confirms RACI teams and manages lists. */
  is_manager: boolean;
  /** Approves the AI vendors and models. */
  is_cio: boolean;
}
/** A person's place in one of their organizations. */
export interface OwnMembership extends Roles {
  id: number;
  name: string;
  department: number | null;
  job_title: string;
}
/** The sign-in, which may belong to several organizations. */
export interface Account {
  id: number;
  full_name: string;
  email: string;
  is_platform_operator: boolean;
  organizations: OwnMembership[];
  /** Testing setups let admins create people with a password instead of inviting them. */
  can_set_passwords: boolean;
}
/** The signed-in person, in the current organization. */
export interface Me extends Account, Roles {
  department: number | null;
}
export interface Member extends Person, Roles {
  has_password: boolean;
}
export interface Organization {
  id: number;
  name: string;
  is_active: boolean;
  member_count: number;
  created_at: string;
}
export interface Lookup {
  id: number;
  name: string;
  is_active: boolean;
}
export interface Repository {
  id: number;
  url: string;
  /** A clone on the server, read when the address is missing or unreachable. */
  local_path: string;
}
export type Environment = "development" | "test" | "production";
export interface Deployment {
  id: number;
  environment: Environment;
  url: string;
}
export interface Application extends Lookup {
  kind: "application" | "system" | "service";
  description: string;
  /** Compliance tools check this code, and monitor these deployments. */
  repositories: Repository[];
  deployments: Deployment[];
  is_verified: boolean;
  created_by_name: string | null;
  proposal_count: number;
  in_progress_count: number;
  approved_count: number;
  approved_cost: number;
}
/** Needed by a proposal, or passed by a model. Empty means not answered or not tested. */
export interface ContentLevels {
  hate_sensitivity: string;
  sexual_sensitivity: string;
  self_harm_sensitivity: string;
  violence_sensitivity: string;
}
export interface AIModel extends ContentLevels {
  id: number;
  vendor: number;
  vendor_name: string;
  name: string;
  description: string;
  is_active: boolean;
}
export interface DataSource {
  id: number;
  kind: string;
  name: string;
  location: string;
  purpose: string;
  data_sensitivity: string;
  approved: boolean | null;
  decision_note: string;
}
export interface TeamMember {
  user: number;
  role: Role;
  full_name?: string;
  email?: string;
  is_active?: boolean;
}
export interface Benefit {
  kind: string;
  description: string;
  annual_value: number | null;
}
export type CommentSection = "general" | "purpose" | "data_sources" | "benefits" | "budget" | "risk" | "team";
export type CommentStatus = "open" | "resolved" | "rejected";
export type CommentAction = "resolved" | "rejected" | "reopened";
export interface Comment {
  id: number; user: number; user_name: string; body: string; created_at: string;
  review: number | null; decision: number | null; parent: number | null;
  /** Set on comments that start a thread; blank on replies. */
  section: CommentSection | ""; status: CommentStatus | ""; version: number | null;
  /** Set on replies that changed the comment's status. */
  action: CommentAction | "";
  can: Record<"resolve" | "reject" | "reopen", boolean>;
}
export interface ProposalRow {
  id: number;
  reference: string;
  title: string;
  status: Status;
  audience: "internal" | "external";
  application: number | null;
  application_name: string | null;
  department_name: string | null;
  category_name: string | null;
  proposer_name: string;
  risk_level: 1 | 2 | 3 | null;
  first_year_cost: number | null;
  /** Comments nobody has resolved or rejected yet. */
  open_comments: number | null;
  updated_at: string;
}
export interface Proposal extends ProposalRow, ContentLevels {
  application_verified: boolean | null;
  department: number | null;
  category: number | null;
  use_case: string;
  ai_approach: string;
  benefits: Benefit[];
  implementation_weeks: number | null;
  upfront_cost: number | null;
  ai_cost: number | null;
  ai_cost_period: "daily" | "weekly" | "monthly";
  annual_ai_cost: number | null;
  annual_benefit: number;
  payback_months: number | null;
  data_sensitivity: string;
  uses_personal_data: boolean | null;
  uses_pii: boolean | null;
  uses_financial_data: boolean | null;
  uses_phi: boolean | null;
  ai_model: number | null;
  ai_model_name: string | null;
  any_ai_model: boolean;
  model_problem: string | null;
  suitable_models: string[];
  no_data_sources: boolean;
  data_sources: DataSource[];
  security_risks: string;
  mitigations: string;
  human_oversight: string;
  people_affected: string;
  external_disclosure: string;
  external_failure_impact: string;
  proposer: number;
  version: number;
  revision: number;
  team: TeamMember[];
  team_confirmed_at: string | null;
  submitted_at: string | null;
  decided_at: string | null;
  reviews: {
    id: number; version: number; user: number; user_name: string; role: Role;
    recommendation: "support" | "concerns"; comment: string; updated_at: string;
  }[];
  decisions: {
    id: number; version: number; user_name: string; outcome: string; comment: string; created_at: string;
  }[];
  comments: Comment[];
  milestones: {
    id: number; stage: DeliveryStage; user: number; user_name: string; reference: string; note: string; created_at: string;
  }[];
  next_stage: DeliveryStage | null;
  application_repos: string[];
  application_test_urls: string[];
  application_deployment_urls: string[];
  my_role: Role | null;
  waiting_for: string[];
  can: Record<
    | "edit" | "edit_team" | "submit" | "confirm_team" | "review" | "approve" | "reject"
    | "request_changes" | "withdraw" | "advance" | "comment",
    boolean
  >;
}
export interface AuditEvent {
  id: number;
  created_at: string;
  actor_label: string;
  action: string;
  summary: string;
  proposal: number | null;
  proposal_reference: string | null;
  changes: Record<string, { from: unknown; to: unknown }>;
  ip_address?: string | null;
}
export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
export interface ActionItem {
  kind: "confirm_team" | "review" | "decide" | "revise" | "answer_comments" | "finish_draft";
  proposal: ProposalRow;
}
export type RiskTier = "low" | "medium" | "high";
export interface ControlContent {
  domain: string;
  /** Such as G1. */
  short_name: string;
  statement: string;
  /** The control applies to this tier and higher ones. Empty means not decided yet. */
  lowest_tier: RiskTier | "";
  evidence: string;
}
export interface Control extends ControlContent {
  id: number;
}
export interface DraftControl extends Control {
  is_active: boolean;
  was_published: boolean;
}
export interface VersionSummary {
  number: number;
  note: string;
  published_by: string;
  published_at: string;
}
export interface TrustBarVersion extends VersionSummary {
  controls: Control[];
}
export interface TrustBar {
  published: TrustBarVersion | null;
  versions: VersionSummary[];
  /** The CIO's only: what the draft would change, and default controls not yet taken. */
  pending?: { added: string[]; changed: string[]; removed: string[] };
  missing_defaults?: string[];
}
export interface AIUse {
  id: number;
  name: string;
  purpose: string;
  vendor: string;
  model: string;
  prompt: string;
  files: string[];
  /** The approved use case that covers it, if any. */
  proposal: number | null;
  proposal_reference: string | null;
  proposal_title: string | null;
  model_check: "same" | "different" | "unknown";
  match_reason: string;
  first_seen: string;
  last_seen: string;
}
export interface RepoScan {
  status: "waiting" | "running" | "ok" | "failed";
  requested_at: string | null;
  finished_at: string | null;
  scanned_at: string | null;
  error: string;
  source: "" | "remote" | "local";
  commit: string;
  complete: boolean;
  notes: string;
}
export interface RegisterRow {
  id: number;
  name: string;
  is_verified: boolean;
  repositories: RegisterRepository[];
}
export interface RegisterRepository {
  id: number;
  name: string;
  location: string;
  scan: RepoScan | null;
  uses: AIUse[];
}
