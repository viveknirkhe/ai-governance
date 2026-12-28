import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, fieldError } from "../api";
import { useMe } from "../auth";
import {
  AUDIENCE, BENEFIT, COMMENT_SECTION, CONTENT_LEVEL, CONTENT_LEVEL_HELP, CONTENT_RISKS, DATA_DECLARATIONS, money, payback,
  PERIOD, RISK, SENSITIVITY, shortfalls,
} from "../labels";
import { BLANK_SOURCE, DataSourceEditor, filledSources, type SourceRow } from "../DataSourceEditor";
import { fromRows, TeamEditor, toRows } from "../TeamEditor";
import type { AIModel, Application, CommentSection, Lookup, Proposal } from "../types";
import { ErrorNote, Field, Loading, Options, Picker } from "../ui";

const BLANK = {
  title: "", audience: "internal", use_case: "", ai_approach: "", implementation_weeks: "", upfront_cost: "",
  ai_cost: "", ai_cost_period: "monthly", risk_level: "", data_sensitivity: "",
  uses_personal_data: "", uses_pii: "", uses_financial_data: "", uses_phi: "",
  hate_sensitivity: "", sexual_sensitivity: "", self_harm_sensitivity: "", violence_sensitivity: "",
  security_risks: "", mitigations: "", human_oversight: "", people_affected: "",
  external_disclosure: "", external_failure_impact: "",
};
type Text = typeof BLANK;
const LOOKUPS = { application: null, department: null, category: null } as Record<
  "application" | "department" | "category", number | null
>;
const DECLARATIONS = Object.keys(DATA_DECLARATIONS) as (keyof typeof DATA_DECLARATIONS)[];
const HARMS = Object.keys(CONTENT_RISKS) as (keyof typeof CONTENT_RISKS)[];
const PER_YEAR: Record<string, number> = { daily: 365, weekly: 52, monthly: 12 };
const toNumber = (text: string) => (text.trim() === "" ? null : Number(text));

export function ProposalForm() {
  const { id, applicationId } = useParams();
  const existing = useQuery({
    queryKey: ["proposal", id],
    queryFn: () => api<Proposal>(`proposals/${id}`),
    enabled: !!id,
    refetchOnWindowFocus: false,
  });
  const application = useQuery({
    queryKey: ["applications", applicationId],
    queryFn: () => api<Application>(`applications/${applicationId}`),
    enabled: !!applicationId,
  });
  if (!id) {
    if (application.isError) return <ErrorNote error={application.error} />;
    if (!application.data) return <Loading />;
    if (!application.data.is_active) {
      return <p className="note">This application is retired. <Link to="/applications">Choose another</Link></p>;
    }
    return <Editor application={application.data} />;
  }
  if (existing.isError) return <ErrorNote error={existing.error} />;
  if (!existing.data) return <Loading />;
  if (!existing.data.can.edit) {
    return <p className="note">You can't edit this proposal now. <Link to={`/proposals/${id}`}>View it</Link></p>;
  }
  return <Editor proposal={existing.data} />;
}

function packError(error: unknown) {
  const known = error instanceof ApiError ? error : new ApiError(0, "The proposal could not be submitted.");
  return { status: known.status, message: known.message, fields: known.fields };
}

function initialText(p?: Proposal): Text {
  if (!p) return BLANK;
  const source = p as unknown as Record<string, unknown>;
  return Object.fromEntries(
    Object.keys(BLANK).map((key) => [key, source[key] == null ? "" : String(source[key])]),
  ) as Text;
}

/** Edits a proposal, or starts one for the given application. */
function Editor({ proposal, application }: { proposal?: Proposal; application?: Application }) {
  const me = useMe();
  const navigate = useNavigate();
  const location = useLocation();
  const client = useQueryClient();
  const [text, setText] = useState(() => initialText(proposal));
  const [ids, setIds] = useState(() =>
    proposal
      ? { application: proposal.application, department: proposal.department, category: proposal.category }
      : { ...LOOKUPS, application: application?.id ?? null, department: me.department });
  const [moving, setMoving] = useState(!ids.application);
  const applicationName = application?.name ?? proposal?.application_name;
  const back = proposal ? `/proposals/${proposal.id}` : `/applications/${application?.id}`;
  const [benefits, setBenefits] = useState(() =>
    (proposal?.benefits.length ? proposal.benefits : [{ kind: "efficiency", description: "", annual_value: null }]).map(
      (b) => ({ ...b, annual_value: b.annual_value == null ? "" : String(b.annual_value) }),
    ));
  const [team, setTeam] = useState(() => toRows(proposal?.team ?? []));
  const [sources, setSources] = useState<SourceRow[]>(() =>
    proposal?.data_sources.length
      ? proposal.data_sources.map(({ kind, name, location, purpose, data_sensitivity }) =>
          ({ kind, name, location, purpose, data_sensitivity }))
      : [BLANK_SOURCE]);
  const [noData, setNoData] = useState(proposal?.no_data_sources ?? false);
  // "any", a model's id, or "" when nothing is chosen yet
  const [model, setModel] = useState(() =>
    proposal?.any_ai_model ? "any" : proposal?.ai_model ? String(proposal.ai_model) : "");
  // Kept outside the query cache so a background refresh can't hide someone else's edit.
  const [revision, setRevision] = useState(proposal?.revision);
  const errorRef = useRef<HTMLDivElement>(null);

  const lookup = (path: string) => ({ queryKey: [path], queryFn: () => api<Lookup[]>(path) });
  const departments = useQuery(lookup("departments"));
  const categories = useQuery(lookup("categories"));
  const models = useQuery({ queryKey: ["ai-models"], queryFn: () => api<AIModel[]>("ai-models") });
  const status = proposal?.status ?? "draft";
  const teamEditable = proposal ? proposal.can.edit_team && !proposal.team_confirmed_at : true;
  const canSubmit = proposal ? proposal.can.submit : true;

  const suitable = models.data?.filter((m) => m.is_active && shortfalls(m, text).length === 0) ?? [];
  const chosen = models.data?.find((m) => String(m.id) === model);
  const missing = chosen ? shortfalls(chosen, text) : [];
  let modelProblem: string | undefined;
  if (missing.length) modelProblem = `${chosen?.name} isn't approved at the level needed for ${missing.join(", ")}.`;
  else if (model === "any" && models.data && !suitable.length) modelProblem = "No model is approved for all of these levels.";

  const save = useMutation({
    onMutate: () => setChanged(new Set()),
    mutationFn: async (submit: boolean) => {
      const { risk_level, implementation_weeks, upfront_cost, ai_cost, ...rest } = text;
      const body = {
        ...rest, ...ids, revision,
        risk_level: toNumber(risk_level),
        implementation_weeks: toNumber(implementation_weeks),
        upfront_cost: toNumber(upfront_cost),
        ai_cost: toNumber(ai_cost),
        ...Object.fromEntries(DECLARATIONS.map((key) => [key, text[key] === "" ? null : text[key] === "true"])),
        benefits: benefits
          .filter((b) => b.description.trim() || b.annual_value)
          .map((b) => ({ ...b, annual_value: toNumber(b.annual_value) })),
        ai_model: model && model !== "any" ? Number(model) : null,
        any_ai_model: model === "any",
        no_data_sources: noData,
        data_sources: noData ? [] : filledSources(sources),
        ...(teamEditable && { team: fromRows(team) }),
      };
      const saved = proposal
        ? await api<Proposal>(`proposals/${proposal.id}`, "PATCH", body)
        : await api<Proposal>("proposals", "POST", body);
      setRevision(saved.revision);
      if (!submit) return { saved, error: null };
      try {
        return { saved: await api<Proposal>(`proposals/${saved.id}/submit`, "POST"), error: null };
      } catch (error) {
        return { saved, error }; // it is saved, so stay here and show what is missing
      }
    },
    onSuccess: ({ saved, error }) => {
      client.setQueryData(["proposal", String(saved.id)], saved);
      for (const key of ["proposals", "applications", "my-actions", "history"]) client.invalidateQueries({ queryKey: [key] });
      if (!error) navigate(`/proposals/${saved.id}`);
      else if (!proposal) navigate(`/proposals/${saved.id}/edit`, { replace: true, state: { error: packError(error) } });
    },
  });
  // After the first save the page moves to the edit address, bringing any problems along.
  const carried = (location.state as { error?: ReturnType<typeof packError> } | null)?.error;
  const submitError =
    save.data?.error ?? (save.isIdle && carried ? new ApiError(carried.status, carried.message, carried.fields) : null);
  const error = save.error ?? submitError;
  // A message disappears once its field is changed, and comes back on saving if it still applies.
  const [changed, setChanged] = useState<Set<string>>(new Set());
  const touch = (field: string) => setChanged((fields) => new Set(fields).add(field));
  const problem = (field: string) => (changed.has(field) ? undefined : fieldError(error, field));
  useEffect(() => {
    if (error) void errorRef.current?.scrollIntoView({ block: "center" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [save.error, save.data]);

  const on = (key: keyof Text) => ({
    value: text[key],
    onChange: (e: { target: { value: string } }) => {
      touch(key);
      setText((t) => ({ ...t, [key]: e.target.value }));
    },
  });
  const area = (key: keyof Text, label: string, hint?: string) => (
    <Field label={label} hint={hint} error={problem(key)}>
      <textarea rows={3} maxLength={10000} {...on(key)} />
    </Field>
  );
  const choice = (key: "department" | "category", label: string, items?: Lookup[]) => (
    <Field label={label} error={problem(key)}>
      <select value={ids[key] ?? ""}
        onChange={(e) => { touch(key); setIds({ ...ids, [key]: e.target.value ? Number(e.target.value) : null }); }}>
        <option value="">Choose…</option>
        {items?.filter((i) => i.is_active || i.id === ids[key]).map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
      </select>
    </Field>
  );

  return (
    <form className="form" onSubmit={(e) => { e.preventDefault(); save.mutate(canSubmit); }}>
      <div className="heading">
        <div>
          <p className="crumbs">
            <Link to="/applications">Applications</Link>
            {ids.application && <> / <Link to={`/applications/${ids.application}`}>{moving ? "Chosen application" : applicationName}</Link></>}
          </p>
          <h1>{proposal ? `Edit ${proposal.reference}` : "Propose a use case"}</h1>
          {!proposal && <p className="muted">Cover one use of AI in {applicationName}. Propose others separately, so each gets its own review.</p>}
        </div>
      </div>
      <div ref={errorRef}>
        <ErrorNote error={error} />
        {!!submitError && <p className="note">Your changes are saved, but the proposal hasn't been submitted yet.</p>}
      </div>
      {status === "in_review" && (
        <p className="note">
          This proposal is in review. Changing anything other than the title, department or category creates a new
          version, and everyone will need to review it again.
        </p>
      )}
      <OpenComments proposal={proposal} about="general" />

      <Section title="What is being augmented" about="purpose" proposal={proposal}>
        {!moving && (
          <p className="fixed-application">
            <span className="muted">Application, system or service</span>
            <strong>{applicationName}</strong>
            {proposal && <button type="button" className="link" onClick={() => setMoving(true)}>Move to another application</button>}
          </p>
        )}
        {moving && <ApplicationField value={ids.application}
          onChange={(application) => { touch("application"); setIds((c) => ({ ...c, application })); }}
          error={problem("application")} />}
        <Field label="Proposal title" hint="Name the use case, for example Match invoices to purchase orders." error={problem("title")}>
          <input required maxLength={200} {...on("title")} />
        </Field>
        <div className="columns">
          {choice("department", "Department", departments.data)}
          {choice("category", "Category", categories.data)}
          <Field label="Who will use it" error={problem("audience")}>
            <select {...on("audience")}>
              <option value="internal">{AUDIENCE.internal}: our own staff</option>
              <option value="external">{AUDIENCE.external}: customers or the public</option>
            </select>
          </Field>
        </div>
        {area("use_case", "Use case", "What happens today, and what problem does it cause?")}
        {area("ai_approach", "How AI would be used", "What would the AI do, and what would people still do?")}
      </Section>

      <Section title="Data sources" about="data_sources" proposal={proposal}
        intro="Everything the AI will read: SharePoint sites and folders, databases and outside websites. The Accountable person approves each one, and the AI may only use the approved ones.">
        <DataSourceEditor rows={sources} none={noData} error={problem("data_sources")}
          onChange={(rows) => { touch("data_sources"); setSources(rows); }}
          onNone={(none) => { touch("data_sources"); setNoData(none); }} />
      </Section>

      <Section title="Benefits" about="benefits" proposal={proposal} intro="Add a dollar value where you can. It is used to estimate payback.">
        {benefits.map((b, index) => {
          const update = (change: Partial<typeof b>) => {
            touch("benefits");
            setBenefits(benefits.map((item, i) => (i === index ? { ...item, ...change } : item)));
          };
          return (
            <div className="benefit-row" key={index}>
              <Field label="Type">
                <select value={b.kind} onChange={(e) => update({ kind: e.target.value })}><Options labels={BENEFIT} /></select>
              </Field>
              <Field label="Expected benefit">
                <input maxLength={2000} value={b.description} onChange={(e) => update({ description: e.target.value })} />
              </Field>
              <Field label="Value per year ($)">
                <input type="number" min={0} step="0.01" value={b.annual_value} placeholder="Optional"
                  onChange={(e) => update({ annual_value: e.target.value })} />
              </Field>
              <button type="button" className="link" onClick={() => setBenefits(benefits.filter((_, i) => i !== index))}>Remove</button>
            </div>
          );
        })}
        {problem("benefits") && <p className="error">{problem("benefits")}</p>}
        <button type="button" onClick={() => setBenefits([...benefits, { kind: "cost", description: "", annual_value: "" }])}>
          Add benefit
        </button>
      </Section>

      <Section title="Budget" about="budget" proposal={proposal} intro="All amounts are in US dollars.">
        <div className="columns">
          <Field label="Time to implement (weeks)" error={problem("implementation_weeks")}>
            <input type="number" min={1} max={520} step={1} {...on("implementation_weeks")} />
          </Field>
          <Field label="Upfront development cost ($)" error={problem("upfront_cost")}>
            <input type="number" min={0} step="0.01" {...on("upfront_cost")} />
          </Field>
          <Field label="Ongoing cost of AI ($)" error={problem("ai_cost")}>
            <input type="number" min={0} step="0.01" {...on("ai_cost")} />
          </Field>
          <Field label="Paid" error={problem("ai_cost_period")}>
            <select {...on("ai_cost_period")}><Options labels={PERIOD} /></select>
          </Field>
        </div>
        <Estimate text={text} benefit={benefits.reduce((sum, b) => sum + Number(b.annual_value || 0), 0)} />
      </Section>

      <Section title="Risk and security" about="risk" proposal={proposal}>
        <div className="columns">
          <Field label="Overall risk" error={problem("risk_level")}>
            <select {...on("risk_level")}><option value="">Choose…</option><Options labels={RISK} /></select>
          </Field>
          <Field label="Most sensitive data involved" error={problem("data_sensitivity")}>
            <select {...on("data_sensitivity")}><option value="">Choose…</option><Options labels={SENSITIVITY} /></select>
          </Field>
        </div>
        <fieldset>
          <legend>Does the AI use any of these?</legend>
          <p className="hint">Count anything it reads, stores or produces, including what people type into it.</p>
          <div className="columns pairs">
            {DECLARATIONS.map((key) => (
              <Field key={key} label={DATA_DECLARATIONS[key].label} hint={DATA_DECLARATIONS[key].hint} error={problem(key)}>
                <select {...on(key)}>
                  <option value="">Choose…</option><option value="true">Yes</option><option value="false">No</option>
                </select>
              </Field>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Sensitivity to harmful content</legend>
          <p className="hint">
            How strictly each kind should be blocked, in what people enter and in what the AI replies. The higher the
            level, the more is blocked. These are the levels{" "}
            <a href="https://learn.microsoft.com/en-us/azure/foundry/guardrails/guardrails-overview?view=foundry"
              target="_blank" rel="noreferrer noopener">Microsoft Foundry guardrails</a> use.
          </p>
          <div className="columns pairs">
            {HARMS.map((key) => (
              <Field key={key} label={CONTENT_RISKS[key]} error={problem(key)}>
                <select {...on(key)}>
                  <option value="">Choose…</option>
                  {Object.entries(CONTENT_LEVEL).map(([level, label]) => (
                    <option key={level} value={level}>{label}: {CONTENT_LEVEL_HELP[level]}</option>
                  ))}
                </select>
              </Field>
            ))}
          </div>
        </fieldset>
        <Field label="AI model" error={modelProblem ?? problem("ai_model")}
          hint={"You can choose models the CIO team has approved for the levels above."
            + (model === "any" && suitable.length ? ` Any of these could be used: ${suitable.map((m) => m.name).join(", ")}.` : "")}>
          <select value={model} onChange={(e) => { touch("ai_model"); setModel(e.target.value); }}>
            <option value="">Choose…</option>
            <option value="any">Any approved vendor or model</option>
            {[...new Set(models.data?.map((m) => m.vendor_name))].map((vendor) => (
              <optgroup key={vendor} label={vendor}>
                {models.data
                  ?.filter((m) => m.vendor_name === vendor && (m.is_active || String(m.id) === model))
                  .map((m) => {
                    const short = shortfalls(m, text);
                    return (
                      <option key={m.id} value={m.id} disabled={short.length > 0}>
                        {m.name}{m.is_active ? "" : " (retired)"}
                        {short.length > 0 && ` (not approved for ${short.join(", ")})`}
                      </option>
                    );
                  })}
              </optgroup>
            ))}
          </select>
        </Field>
        {area("security_risks", "Security risks", "For example data leaks, prompt injection, or access the AI shouldn't have.")}
        {area("mitigations", "How the risks will be reduced")}
        {area("human_oversight", "Human oversight", "Who checks the AI's work, and how can they stop or correct it?")}
        {area("people_affected", "Who is affected")}
        {text.audience === "external" && (
          <>
            {area("external_disclosure", "How people will know they are dealing with AI")}
            {area("external_failure_impact", "What happens to customers if the AI is wrong")}
          </>
        )}
      </Section>

      {teamEditable && (
        <Section title="Suggested RACI team" about="team" proposal={proposal}
          intro="Choose one Accountable person and at least one Responsible person. A governance administrator confirms the team before anyone is notified.">
          <TeamEditor rows={team} onChange={(rows) => { touch("team"); setTeam(rows); }} proposer={proposal?.proposer ?? me.id} error={problem("team")} />
        </Section>
      )}

      <div className="form-actions">
        {canSubmit && (
          <button type="submit" className="primary" disabled={save.isPending}>
            {status === "changes_requested" ? "Save and resubmit" : "Submit proposal"}
          </button>
        )}
        <button type="button" className={canSubmit ? "" : "primary"} disabled={save.isPending}
          onClick={(e) => e.currentTarget.form?.reportValidity() && save.mutate(false)}>
          {status === "draft" ? "Save draft" : "Save changes"}
        </button>
        <Link to={back}>Cancel</Link>
      </div>
    </form>
  );
}

function Section({ title, intro, about, proposal, children }: {
  title: string; intro?: string; about?: CommentSection; proposal?: Proposal; children: ReactNode;
}) {
  return (
    <section>
      <h2>{title}</h2>
      {intro && <p className="muted">{intro}</p>}
      {about && <OpenComments proposal={proposal} about={about} />}
      {children}
    </section>
  );
}

/** Open comments about this part of the proposal, to answer while editing. */
function OpenComments({ proposal, about }: { proposal?: Proposal; about: CommentSection }) {
  const open = proposal?.comments.filter((c) => c.status === "open" && c.section === about) ?? [];
  if (!proposal || open.length === 0) return null;
  return (
    <div className="open-comments">
      <p>
        <strong>{open.length === 1 ? "Open comment" : `${open.length} open comments`}</strong>
        {about === "general" && ` about ${COMMENT_SECTION.general.toLowerCase()}`}{" "}
        <Link to={`/proposals/${proposal.id}?tab=discussion&section=${about}`} target="_blank" rel="noopener">
          Answer in the discussion
        </Link>{" "}
        <span className="muted">(opens in a new tab)</span>
      </p>
      <ul>
        {open.map((c) => <li key={c.id}><span className="muted">{c.user_name}:</span> <span className="prose">{c.body}</span></li>)}
      </ul>
    </div>
  );
}

function Estimate({ text, benefit }: { text: Text; benefit: number }) {
  const upfront = toNumber(text.upfront_cost);
  const cost = toNumber(text.ai_cost);
  if (upfront === null || cost === null) return null;
  const yearly = cost * PER_YEAR[text.ai_cost_period];
  const net = benefit - yearly;
  const months = net > 0 ? Math.round((upfront / (net / 12)) * 10) / 10 : null;
  return (
    <dl className="figures">
      <div><dt>AI cost per year</dt><dd>{money(yearly)}</dd></div>
      <div><dt>First-year cost</dt><dd>{money(upfront + yearly)}</dd></div>
      <div><dt>Benefit per year</dt><dd>{money(benefit)}</dd></div>
      <div><dt>Payback</dt><dd>{payback(months)}</dd></div>
    </dl>
  );
}

function ApplicationField({ value, onChange, error }: {
  value: number | null; onChange: (id: number | null) => void; error?: string;
}) {
  const applications = useQuery({ queryKey: ["applications"], queryFn: () => api<Application[]>("applications") });
  const options = (applications.data ?? [])
    .filter((a) => a.is_active || a.id === value)
    .map((a) => ({ id: a.id, label: a.is_verified ? a.name : `${a.name} (unverified)` }));
  return (
    <Field label="Application, system or service" hint="If it isn't listed, add it on the Applications page first." error={error}>
      <Picker options={options} value={value} onChange={onChange} placeholder="Search by name" />
    </Field>
  );
}
