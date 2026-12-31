import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError, fieldError } from "../api";
import { useMe } from "../auth";
import {
  APPROVED_STAGES, AUDIENCE, BENEFIT, COMMENT_SECTION, COMMENT_STATUS, CONTENT_LEVEL, CONTENT_LEVEL_HELP, CONTENT_RISKS,
  DATA_DECLARATIONS, date, dateTime, money, payback, PERIOD, RISK, ROLE, SENSITIVITY, SOURCE_KIND, STAGE,
} from "../labels";
import { fromRows, TeamEditor, toRows } from "../TeamEditor";
import type { AuditEvent, Comment, CommentAction, CommentSection, DeliveryStage, Proposal, Role } from "../types";
import { Empty, ErrorNote, Field, Loading, StatusTag, Timeline } from "../ui";

/** Runs an action on the proposal and refreshes everything it could affect. */
function useAction(id: number, path: string, method = "POST") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: unknown) => api<Proposal>(`proposals/${id}/${path}`, method, body ?? {}),
    onSuccess: (data) => {
      client.setQueryData(["proposal", String(id)], data);
      for (const key of ["proposals", "applications", "my-actions", "history", "audit"]) client.invalidateQueries({ queryKey: [key] });
    },
  });
}

type Tab = "proposal" | "discussion" | "history";

/** Open comments, all of them or those about one section. */
export function openComments(p: Proposal, section?: CommentSection) {
  return p.comments.filter((c) => c.status === "open" && (!section || c.section === section));
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function ProposalPage() {
  const { id } = useParams();
  const query = useQuery({ queryKey: ["proposal", id], queryFn: () => api<Proposal>(`proposals/${id}`) });
  // The tab and section are in the address, so a link can open the comments about one section.
  const [params, setParams] = useSearchParams();
  const tab: Tab = params.get("tab") === "discussion" || params.get("tab") === "history" ? params.get("tab") as Tab : "proposal";
  const section = (params.get("section") as CommentSection | null) ?? undefined;
  const show = (next: Tab, about?: CommentSection) =>
    setParams(next === "proposal" ? {} : { tab: next, ...(about && { section: about }) }, { replace: true });
  if (query.error instanceof ApiError && query.error.status === 404) {
    return (
      <Empty title="You can't open this proposal">
        <p>Only the proposer, its RACI team and administrators can see a proposal. The link may also be wrong.</p>
      </Empty>
    );
  }
  if (query.isError) return <ErrorNote error={query.error} />;
  if (!query.data) return <Loading />;
  const p = query.data;
  const discussion = p.reviews.length + p.decisions.length + p.comments.filter((c) => !c.action).length;
  const open = openComments(p).length;
  const tabs = {
    proposal: "Proposal",
    discussion: `Reviews and comments (${discussion})${open ? ` · ${open} open` : ""}`,
    history: "History",
  };

  return (
    <article>
      <p className="crumbs">
        <Link to="/applications">Applications</Link>
        {p.application && <> / <Link to={`/applications/${p.application}`}>{p.application_name}</Link></>}
      </p>
      <div className="heading">
        <div>
          <p className="muted">
            {p.reference}{p.version > 0 && ` · Version ${p.version}`} · Proposed by {p.proposer_name}
          </p>
          <h1>{p.title}</h1>
          <p className="meta">
            <StatusTag status={p.status} />
            {[p.department_name, p.category_name, AUDIENCE[p.audience], p.risk_level && `${RISK[p.risk_level]} risk`]
              .filter(Boolean).map((text) => <span key={String(text)}>{text}</span>)}
          </p>
        </div>
        <div className="buttons">
          {p.can.edit && <Link className="button" to={`/proposals/${p.id}/edit`}>Edit</Link>}
          {p.can.withdraw && <Withdraw proposal={p} />}
        </div>
      </div>

      {/* A new version or stage starts the forms afresh. */}
      <NextStep key={`${p.status}-${p.version}-${p.my_role}`} proposal={p} />

      <div className="split">
        <div>
          <div className="tabs" role="tablist">
            {(Object.keys(tabs) as (keyof typeof tabs)[]).map((key) => (
              <button key={key} role="tab" id={`tab-${key}`} aria-selected={tab === key} aria-controls="tab-panel"
                onClick={() => show(key)}>
                {tabs[key]}
              </button>
            ))}
          </div>
          <div role="tabpanel" id="tab-panel" aria-labelledby={`tab-${tab}`}>
            {tab === "proposal" && <Content proposal={p} onComments={(about) => show("discussion", about)} />}
            {tab === "discussion" && (
              <Discussion key={section} proposal={p} section={section} showAll={() => show("discussion")} />
            )}
            {tab === "history" && <History id={p.id} />}
          </div>
        </div>
        <aside>
          <Team proposal={p} />
          <Delivery proposal={p} />
        </aside>
      </div>
    </article>
  );
}

function OpenNote({ proposal: p }: { proposal: Proposal }) {
  const open = openComments(p).length;
  if (!open) return null;
  return (
    <p className="note">
      {open === 1 ? "1 comment is" : `${open} comments are`} still open.{" "}
      <Link to="?tab=discussion">Read {open === 1 ? "it" : "them"}</Link>
    </p>
  );
}

function Withdraw({ proposal }: { proposal: Proposal }) {
  const withdraw = useAction(proposal.id, "withdraw");
  return (
    <>
      <button disabled={withdraw.isPending}
        onClick={() => window.confirm("Withdraw this proposal? This can't be undone.") && withdraw.mutate({})}>
        Withdraw
      </button>
      <ErrorNote error={withdraw.error} />
    </>
  );
}

function NextStep({ proposal: p }: { proposal: Proposal }) {
  const me = useMe();
  const accountable = p.team.find((m) => m.role === "A")?.full_name ?? "the Accountable person";
  const lastDecision = p.decisions[0];

  if (p.can.confirm_team) return <ConfirmTeam proposal={p} />;
  if (p.can.reject) return <Decide proposal={p} />;
  const reviewed = p.reviews.some((r) => r.user === me.id && r.version === p.version);
  if (p.can.review && !reviewed) return <ReviewForm proposal={p} />;
  if (p.can.submit) return <Submit proposal={p} />;
  if (p.can.advance) return <Advance proposal={p} />;

  let message = "";
  if (p.status === "submitted") message = "Waiting for a manager to confirm the RACI team.";
  if (p.status === "in_review") {
    message = p.waiting_for.length
      ? `Waiting for reviews from ${p.waiting_for.join(", ")}.`
      : `All reviews are in. Waiting for ${accountable} to decide.`;
  }
  if (p.status === "changes_requested") message = `Waiting for ${p.proposer_name} to make the requested changes.`;
  if (p.status === "rejected") message = `Rejected by ${lastDecision?.user_name} on ${date(p.decided_at)}.`;
  if (APPROVED_STAGES.includes(p.status)) {
    message = latestStage(p);
    if (p.next_stage) message += ` Waiting for ${p.proposer_name} or a Responsible member to report: ${STAGE[p.next_stage].label.toLowerCase()}.`;
  }
  if (!message) return null;
  return (
    <div className={`step ${p.status}`}>
      <p>{message}</p>
      {lastDecision?.comment && ["approved", "rejected", "changes_requested"].includes(p.status) && (
        <blockquote>{lastDecision.comment}</blockquote>
      )}
    </div>
  );
}

/** The last stage reached after approval, as a sentence. */
function latestStage(p: Proposal) {
  const last = p.milestones[p.milestones.length - 1];
  if (!last) return `Approved by ${p.decisions[0]?.user_name} on ${date(p.decided_at)}.`;
  return `${STAGE[last.stage].label} on ${date(last.created_at)}, reported by ${last.user_name}.`;
}

const isLink = (address: string) => /^https?:\/\//.test(address);

function Advance({ proposal: p }: { proposal: Proposal }) {
  const stage = p.next_stage as DeliveryStage;
  const [form, setForm] = useState({
    reference: "", note: "", source_repo_url: "", test_deployment_url: "", deployment_url: "",
  });
  const advance = useAction(p.id, "stage");
  const set = (key: keyof typeof form) => ({
    value: form[key], onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }),
  });
  const development = stage === "development_complete";
  const needsRepo = development && p.application_repos.length === 0;
  const needsTestUrl = stage === "test_deployed" && p.application_test_urls.length === 0;
  const needsUrl = stage === "production_deployed" && p.application_deployment_urls.length === 0;
  const savedOn = `It is saved on ${p.application_name}, and used for all of its use cases.`;
  return (
    <form className="step todo" onSubmit={(e) => {
      e.preventDefault();
      advance.mutate({ stage, ...form });
    }}>
      <h2>Next: {STAGE[stage].label.toLowerCase()}</h2>
      <p>{latestStage(p)} {STAGE[stage].checks}</p>
      <ErrorNote error={advance.error} />
      {needsRepo && (
        <Field label="Source repository" error={fieldError(advance.error, "source_repo_url")}
          hint={`For example https://github.com/company/app or git@github.com:company/app.git. ${savedOn}`}>
          <input required maxLength={500} {...set("source_repo_url")} />
        </Field>
      )}
      {development && !needsRepo && <p className="muted">Code is in: {p.application_repos.join(", ")}</p>}
      {needsTestUrl && (
        <Field label="Test deployment URL" hint={`The address of the test environment. ${savedOn}`}
          error={fieldError(advance.error, "test_deployment_url")}>
          <input type="url" required maxLength={500} placeholder="https://" {...set("test_deployment_url")} />
        </Field>
      )}
      {needsUrl && (
        <Field label="Production deployment URL" hint={`The address people use it at. ${savedOn}`}
          error={fieldError(advance.error, "deployment_url")}>
          <input type="url" required maxLength={500} placeholder="https://" {...set("deployment_url")} />
        </Field>
      )}
      <Field label={development ? "Code to check" : "Release or version deployed (optional)"}
        hint={development ? "The commit, branch, tag or pull request that holds this use case." : undefined}
        error={fieldError(advance.error, "reference")}>
        <input required={development} maxLength={300} {...set("reference")} />
      </Field>
      <Field label="Note (optional)" error={fieldError(advance.error, "note")}>
        <textarea rows={2} maxLength={2000} {...set("note")} />
      </Field>
      <div className="buttons">
        <button className="primary" disabled={advance.isPending}>{STAGE[stage].action}</button>
      </div>
    </form>
  );
}

/** Approval, then the stages the compliance tools check. */
function Delivery({ proposal: p }: { proposal: Proposal }) {
  if (!APPROVED_STAGES.includes(p.status)) return null;
  const reached = new Map(p.milestones.map((m) => [m.stage, m]));
  const address = (label: string, values: string[]) => (
    <div>
      <dt>{label}</dt>
      {values.length === 0 && <dd>Not given yet</dd>}
      {values.map((value) => (
        <dd key={value}>{isLink(value) ? <a href={value} target="_blank" rel="noreferrer noopener">{value}</a> : value}</dd>
      ))}
    </div>
  );
  return (
    <section className="team delivery">
      <h2>Delivery</h2>
      <ol className="stages">
        <li className="done">
          <strong>Approved</strong>
          <span className="muted">{date(p.decided_at)}</span>
        </li>
        {(Object.keys(STAGE) as DeliveryStage[]).map((stage) => {
          const m = reached.get(stage);
          return (
            <li key={stage} className={m ? "done" : undefined}>
              <strong>{STAGE[stage].label}</strong>
              <span className="muted">{m ? `${date(m.created_at)} · ${m.user_name}` : "Not yet"}</span>
              {m?.reference && <span className="muted">{stage === "development_complete" ? "Code" : "Release"}: {m.reference}</span>}
              {m?.note && <span className="prose">{m.note}</span>}
            </li>
          );
        })}
      </ol>
      <dl>
        {address("Repositories", p.application_repos)}
        {address("Test URLs", p.application_test_urls)}
        {address("Production URLs", p.application_deployment_urls)}
      </dl>
    </section>
  );
}

function Submit({ proposal: p }: { proposal: Proposal }) {
  const submit = useAction(p.id, "submit");
  const request = p.status === "changes_requested" ? p.decisions[0] : undefined;
  return (
    <div className="step todo">
      <h2>{request ? `${request.user_name} asked for changes` : "Only you can see this draft"}</h2>
      {request && <blockquote>{request.comment}</blockquote>}
      <OpenNote proposal={p} />
      <ErrorNote error={submit.error} />
      {submit.isError && <p>Some details are missing. Edit the proposal to fill them in.</p>}
      <div className="buttons">
        <Link className="button" to={`/proposals/${p.id}/edit`}>Edit proposal</Link>
        <button className="primary" disabled={submit.isPending} onClick={() => submit.mutate({})}>
          {request ? "Resubmit" : "Submit proposal"}
        </button>
      </div>
    </div>
  );
}

function ConfirmTeam({ proposal: p }: { proposal: Proposal }) {
  const [rows, setRows] = useState(() => toRows(p.team));
  const [comment, setComment] = useState("");
  const [returning, setReturning] = useState(false);
  const confirm = useAction(p.id, "team", "PUT");
  const giveBack = useAction(p.id, "decision");
  return (
    <div className="step todo">
      <h2>Confirm the RACI team</h2>
      <p>{p.proposer_name} suggested this team. Change it if needed. Everyone on it is emailed when you confirm.</p>
      <TeamEditor rows={rows} onChange={setRows} proposer={p.proposer} error={fieldError(confirm.error, "team")} />
      <ErrorNote error={confirm.error ?? giveBack.error} />
      {returning && (
        <Field label={`What should ${p.proposer_name} change?`} error={fieldError(giveBack.error, "comment")}>
          <textarea rows={3} maxLength={5000} autoFocus value={comment} onChange={(e) => setComment(e.target.value)} />
        </Field>
      )}
      <div className="buttons">
        {returning ? (
          <>
            <button className="primary" disabled={giveBack.isPending}
              onClick={() => giveBack.mutate({ version: p.version, outcome: "changes_requested", comment })}>
              Send back
            </button>
            <button onClick={() => setReturning(false)}>Cancel</button>
          </>
        ) : (
          <>
            <button className="primary" disabled={confirm.isPending}
              onClick={() => confirm.mutate({ team: fromRows(rows), confirm: true })}>
              Confirm team
            </button>
            <button onClick={() => setReturning(true)}>Send back to proposer</button>
          </>
        )}
      </div>
    </div>
  );
}

function ReviewForm({ proposal: p }: { proposal: Proposal }) {
  const [recommendation, setRecommendation] = useState("");
  const [comment, setComment] = useState("");
  const review = useAction(p.id, "review");
  return (
    <form className="step todo" onSubmit={(e) => {
      e.preventDefault();
      review.mutate({ version: p.version, recommendation, comment });
    }}>
      <h2>Your review of version {p.version}</h2>
      <ErrorNote error={review.error} />
      <fieldset>
        <legend>Recommendation</legend>
        <label className="radio">
          <input type="radio" name="recommendation" required checked={recommendation === "support"}
            onChange={() => setRecommendation("support")} /> I support this proposal
        </label>
        <label className="radio">
          <input type="radio" name="recommendation" checked={recommendation === "concerns"}
            onChange={() => setRecommendation("concerns")} /> I have concerns
        </label>
      </fieldset>
      <Field label={recommendation === "concerns" ? "Your concerns" : "Comment (optional)"}
        error={fieldError(review.error, "comment")}>
        <textarea rows={3} maxLength={5000} required={recommendation === "concerns"} value={comment}
          onChange={(e) => setComment(e.target.value)} />
      </Field>
      <button className="primary" disabled={review.isPending}>Submit review</button>
    </form>
  );
}

function Decide({ proposal: p }: { proposal: Proposal }) {
  const [comment, setComment] = useState("");
  const [sources, setSources] = useState(() =>
    Object.fromEntries(p.data_sources.map((s) => [s.id, { approved: true, note: "" }])));
  const decision = useAction(p.id, "decision");
  const decide = (outcome: string) => decision.mutate({
    version: p.version, outcome, comment,
    ...(outcome === "approved" && {
      data_sources: p.data_sources.map((s) => ({ id: s.id, ...sources[s.id] })),
    }),
  });
  const current = p.reviews.filter((r) => r.version === p.version);
  const concerns = current.filter((r) => r.recommendation === "concerns").length;
  return (
    <div className="step todo">
      <h2>{p.can.approve ? "Your decision" : "You will make the decision"}</h2>
      <p>
        {p.waiting_for.length > 0 && `You can approve after reviews from ${p.waiting_for.join(", ")}. `}
        {current.length > 0 && `Reviews so far: ${current.length - concerns} in support, ${concerns} with concerns.`}
      </p>
      <ErrorNote error={decision.error} />
      <OpenNote proposal={p} />
      {p.model_problem && !decision.error && <p className="note">You can't approve this yet. {p.model_problem}</p>}
      {p.data_sources.length > 0 && (
        <fieldset className="source-decisions">
          <legend>Data sources the AI may use</legend>
          <p className="hint">Untick any that should not be used, and say why. This applies when you approve.</p>
          {p.data_sources.map((s) => (
            <div key={s.id}>
              <label className="radio">
                <input type="checkbox" checked={sources[s.id].approved}
                  onChange={(e) => setSources({ ...sources, [s.id]: { ...sources[s.id], approved: e.target.checked } })} />{" "}
                <strong>{s.name}</strong> <span className="muted">{SOURCE_KIND[s.kind]} · {s.location}</span>
              </label>
              {!sources[s.id].approved && (
                <Field label={`Why ${s.name} isn't approved`}>
                  <input required maxLength={2000} value={sources[s.id].note}
                    onChange={(e) => setSources({ ...sources, [s.id]: { ...sources[s.id], note: e.target.value } })} />
                </Field>
              )}
            </div>
          ))}
          {fieldError(decision.error, "data_sources") && <p className="error">{fieldError(decision.error, "data_sources")}</p>}
        </fieldset>
      )}
      <Field label="Comment" hint="Required unless you approve." error={fieldError(decision.error, "comment")}>
        <textarea rows={3} maxLength={5000} value={comment} onChange={(e) => setComment(e.target.value)} />
      </Field>
      <div className="buttons">
        <button className="primary" disabled={!p.can.approve || !!p.model_problem || decision.isPending} onClick={() => decide("approved")}>
          Approve
        </button>
        <button disabled={decision.isPending} onClick={() => decide("changes_requested")}>Request changes</button>
        <button className="danger" disabled={decision.isPending}
          onClick={() => window.confirm("Reject this proposal? This is final.") && decide("rejected")}>
          Reject
        </button>
      </div>
    </div>
  );
}

function Team({ proposal: p }: { proposal: Proposal }) {
  const [editing, setEditing] = useState(false);
  const [rows, setRows] = useState(() => toRows(p.team));
  const save = useAction(p.id, "team", "PUT");
  const reviewed = new Set(p.reviews.filter((r) => r.version === p.version).map((r) => r.user));
  return (
    <section className="team">
      <h2>RACI team</h2>
      {!p.team_confirmed_at && <p className="muted">Suggested, not yet confirmed</p>}
      {editing ? (
        <>
          <TeamEditor rows={rows} onChange={setRows} proposer={p.proposer} error={fieldError(save.error, "team")} />
          <ErrorNote error={save.error} />
          <div className="buttons">
            <button className="primary" disabled={save.isPending}
              onClick={() => save.mutate({ team: fromRows(rows) }, { onSuccess: () => setEditing(false) })}>
              Save team
            </button>
            <button onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </>
      ) : (
        <>
          {p.team.length === 0 && <p>Nobody chosen yet.</p>}
          <dl>
            <div>
              <dt>Contributor</dt>
              <dd>{p.proposer_name} <span className="muted">Proposer</span></dd>
            </div>
            {(Object.keys(ROLE) as Role[]).map((role) => {
              const members = p.team.filter((m) => m.role === role);
              return members.length > 0 && (
                <div key={role}>
                  <dt>{ROLE[role]}</dt>
                  {members.map((m) => (
                    <dd key={m.user}>
                      <a href={`mailto:${m.email}`}>{m.full_name}</a>
                      {!m.is_active && <span className="muted"> No longer active</span>}
                      {p.status === "in_review" && (role === "R" || role === "C") && (
                        <span className="muted"> {reviewed.has(m.user) ? "Reviewed" : "Review due"}</span>
                      )}
                    </dd>
                  ))}
                </div>
              );
            })}
          </dl>
          {p.can.edit_team && !p.can.confirm_team && (
            <button onClick={() => { setRows(toRows(p.team)); setEditing(true); }}>Change team</button>
          )}
        </>
      )}
    </section>
  );
}

function Content({ proposal: p, onComments }: { proposal: Proposal; onComments: (section: CommentSection) => void }) {
  const heading = (title: string, section: CommentSection) => {
    const open = openComments(p, section).length;
    return (
      <div className="section-heading">
        <h2>{title}</h2>
        {(open > 0 || p.can.comment) && (
          <button className={open ? "comment-count" : "link"} onClick={() => onComments(section)}
            aria-label={open ? `${plural(open, "open comment")} about ${title}` : `Comment on ${title}`}>
            {open ? plural(open, "open comment") : "Comment"}
          </button>
        )}
      </div>
    );
  };
  const block = (label: string, value: string) => (
    <div key={label}><dt>{label}</dt><dd className="prose">{value || "Not filled in"}</dd></div>
  );
  const figure = (label: string, value: string) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>;
  return (
    <>
      <section>
        {heading("What is being augmented", "purpose")}
        <dl className="blocks">
          {block("Application, system or service",
            p.application_name ? p.application_name + (p.application_verified ? "" : " (unverified entry)") : "")}
          {block("Use case", p.use_case)}
          {block("How AI would be used", p.ai_approach)}
        </dl>
      </section>
      <DataSources proposal={p} heading={heading("Data sources", "data_sources")} />
      <section>
        {heading("Benefits", "benefits")}
        {p.benefits.length === 0 ? <p>None added yet.</p> : (
          <table>
            <thead><tr><th>Type</th><th>Expected benefit</th><th className="num">Value per year</th></tr></thead>
            <tbody>
              {p.benefits.map((b, i) => (
                <tr key={i}>
                  <td>{BENEFIT[b.kind]}</td><td>{b.description}</td>
                  <td className="num">{b.annual_value == null ? "Not estimated" : money(b.annual_value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section>
        {heading("Budget", "budget")}
        <dl className="figures">
          {figure("Time to implement", p.implementation_weeks ? `${p.implementation_weeks} weeks` : "Not set")}
          {figure("Upfront cost", money(p.upfront_cost))}
          {figure("Ongoing AI cost", money(p.ai_cost) + (p.ai_cost != null ? ` ${PERIOD[p.ai_cost_period]}` : ""))}
          {figure("First-year cost", money(p.first_year_cost))}
          {figure("Benefit per year", money(p.annual_benefit))}
          {p.first_year_cost != null && figure("Payback", payback(p.payback_months))}
        </dl>
      </section>
      <section>
        {heading("Risk and security", "risk")}
        <dl className="figures">
          {figure("Overall risk", p.risk_level ? RISK[p.risk_level] : "Not set")}
          {figure("Most sensitive data", SENSITIVITY[p.data_sensitivity] ?? "Not set")}
          {figure("AI model", p.any_ai_model ? "Any approved model" : p.ai_model_name ?? "Not chosen")}
        </dl>
        {p.model_problem && <p className="note model-note">{p.model_problem}</p>}
        {p.suitable_models.length > 0 && (
          <p className="muted model-note">Models approved for these levels today: {p.suitable_models.join(", ")}.</p>
        )}
        <h3>Data the AI uses</h3>
        <dl className="figures">
          {(Object.keys(DATA_DECLARATIONS) as (keyof typeof DATA_DECLARATIONS)[]).map((key) =>
            figure(DATA_DECLARATIONS[key].label, p[key] == null ? "Not declared" : p[key] ? "Yes" : "No"))}
        </dl>
        <h3>Sensitivity to harmful content</h3>
        <dl className="figures">
          {(Object.keys(CONTENT_RISKS) as (keyof typeof CONTENT_RISKS)[]).map((key) => (
            <div key={key}>
              <dt>{CONTENT_RISKS[key]}</dt>
              <dd>{CONTENT_LEVEL[p[key]] ?? "Not set"}</dd>
              {p[key] && <dd className="muted">{CONTENT_LEVEL_HELP[p[key]]}</dd>}
            </div>
          ))}
        </dl>
        <dl className="blocks">
          {block("Security risks", p.security_risks)}
          {block("How the risks will be reduced", p.mitigations)}
          {block("Human oversight", p.human_oversight)}
          {block("Who is affected", p.people_affected)}
          {p.audience === "external" && block("How people will know they are dealing with AI", p.external_disclosure)}
          {p.audience === "external" && block("What happens to customers if the AI is wrong", p.external_failure_impact)}
        </dl>
      </section>
    </>
  );
}

function DataSources({ proposal: p, heading }: { proposal: Proposal; heading: ReactNode }) {
  const decided = APPROVED_STAGES.includes(p.status);
  return (
    <section>
      {heading}
      {p.no_data_sources && <p>The proposer says the AI won't use any company or external data.</p>}
      {!p.no_data_sources && p.data_sources.length === 0 && <p>None added yet.</p>}
      {p.data_sources.length > 0 && (
        <div className="table-wrap flat">
          <table className="top">
            <thead>
              <tr><th>Data source</th><th>Sensitivity</th><th>Used for</th>{decided && <th>Decision</th>}</tr>
            </thead>
            <tbody>
              {p.data_sources.map((s) => (
                <tr key={s.id}>
                  <td className="main">
                    {s.name}
                    <span className="muted">
                      {SOURCE_KIND[s.kind]} ·{" "}
                      {/^https?:\/\//.test(s.location)
                        ? <a href={s.location} target="_blank" rel="noreferrer noopener">{s.location}</a>
                        : s.location}
                    </span>
                  </td>
                  <td>{SENSITIVITY[s.data_sensitivity]}</td>
                  <td className="prose">{s.purpose}</td>
                  {decided && (
                    <td>
                      {s.approved ? <span className="tag approved">Approved</span> : <span className="tag rejected">Not approved</span>}
                      {s.decision_note && <div className="muted">{s.decision_note}</div>}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

const OUTCOME: Record<string, string> = {
  approved: "approved", rejected: "rejected", changes_requested: "requested changes to",
};

type ReplyTo = { kind: "review" | "decision" | "comment"; id: number };
type Entry = {
  target: ReplyTo; at: string; who: string; what: string; text: string; replies: Comment[]; point?: Comment;
};
/** What someone is writing under an entry: a reply, or a note that changes the comment's status. */
type Writing = { key: string; mode: "reply" | CommentAction };

const DID: Record<CommentAction, string> = {
  resolved: "resolved this comment", rejected: "rejected this comment", reopened: "reopened this comment",
};

function Discussion({ proposal: p, section, showAll }: {
  proposal: Proposal; section?: CommentSection; showAll: () => void;
}) {
  const [writing, setWriting] = useState<Writing | null>(null);
  // Coming from a section with open comments, start with those.
  const [openOnly, setOpenOnly] = useState(() => !!section && openComments(p, section).length > 0);
  const open = openComments(p, section).length;
  const all: Entry[] = [
    ...p.decisions.map((d) => ({
      target: { kind: "decision" as const, id: d.id }, at: d.created_at, who: d.user_name,
      what: `${OUTCOME[d.outcome]} version ${d.version}`, text: d.comment,
      replies: p.comments.filter((c) => c.decision === d.id),
    })),
    ...p.reviews.map((r) => ({
      target: { kind: "review" as const, id: r.id }, at: r.updated_at, who: r.user_name,
      what: `${r.recommendation === "support" ? "supports" : "has concerns about"} version ${r.version}` +
        (r.version < p.version ? " (an earlier version)" : ""),
      text: r.comment, replies: p.comments.filter((c) => c.review === r.id),
    })),
    ...p.comments.filter((c) => !c.review && !c.decision && !c.parent).map((c) => ({
      target: { kind: "comment" as const, id: c.id }, at: c.created_at, who: c.user_name, point: c,
      what: c.version ? `commented on version ${c.version}${c.version < p.version ? " (an earlier version)" : ""}` : "commented",
      text: c.body, replies: p.comments.filter((other) => other.parent === c.id),
    })),
  ].sort((x, y) => x.at.localeCompare(y.at));
  const entries = all.filter((e) =>
    (!section || e.point?.section === section) && (!openOnly || e.point?.status === "open"));
  const toggle = (key: string, mode: Writing["mode"]) => setWriting({ key, mode });

  return (
    <section>
      <div className="discussion-filter">
        {section && (
          <p>
            Comments about <strong>{COMMENT_SECTION[section]}</strong>{" "}
            <button className="link" onClick={showAll}>Show the whole discussion</button>
          </p>
        )}
        <label className="radio">
          <input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />{" "}
          Only open comments ({open})
        </label>
      </div>
      {entries.length === 0 && (
        <p>{openOnly ? "No open comments." : section ? "No comments about this section yet." : "No reviews or comments yet."}</p>
      )}
      <ol className="timeline">
        {entries.map((e) => {
          const key = `${e.target.kind}-${e.target.id}`;
          const c = e.point;
          const here = writing?.key === key ? writing.mode : null;
          return (
            <li key={key} className={c ? `point ${c.status}` : undefined}>
              <p>
                <strong>{e.who}</strong> {e.what}
                {c?.status && <> <span className={`tag ${c.status}`}>{COMMENT_STATUS[c.status]}</span></>}
              </p>
              <p className="muted">
                <time dateTime={e.at}>{dateTime(e.at)}</time>
                {c?.section && c.section !== "general" && <> · About {COMMENT_SECTION[c.section]}</>}
              </p>
              {e.text && <p className="prose">{e.text}</p>}
              {e.replies.length > 0 && (
                <ol className="replies">
                  {e.replies.map((r) => (
                    <li key={r.id} className={r.action ? `change ${r.action}` : undefined}>
                      <p>
                        <strong>{r.user_name}</strong>{r.user === p.proposer && " (proposer)"}{" "}
                        {r.action ? DID[r.action] : "replied"}
                      </p>
                      <time dateTime={r.created_at}>{dateTime(r.created_at)}</time>
                      {r.body && <p className="prose">{r.body}</p>}
                    </li>
                  ))}
                </ol>
              )}
              {here === "reply" && (
                <CommentForm id={p.id} replyTo={e.target} name={e.who} onDone={() => setWriting(null)} />
              )}
              {here && here !== "reply" && c && (
                <StatusForm proposal={p} comment={c} action={here} onDone={() => setWriting(null)} />
              )}
              {!here && (
                <div className="entry-actions">
                  {p.can.comment && (
                    <button className="link" aria-label={`Reply to ${e.who}`} onClick={() => toggle(key, "reply")}>Reply</button>
                  )}
                  {c?.can.resolve && <button className="link" onClick={() => toggle(key, "resolved")}>Resolve</button>}
                  {c?.can.reject && <button className="link" onClick={() => toggle(key, "rejected")}>Reject</button>}
                  {c?.can.reopen && <button className="link" onClick={() => toggle(key, "reopened")}>Reopen</button>}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {p.can.comment && <CommentForm id={p.id} section={section} />}
    </section>
  );
}

const STATUS_FORM: Record<CommentAction, { label: string; button: string }> = {
  resolved: { label: "How was it resolved? (optional)", button: "Mark resolved" },
  rejected: { label: "Why are you rejecting it?", button: "Reject comment" },
  reopened: { label: "Why are you reopening it? (optional)", button: "Reopen comment" },
};

function StatusForm({ proposal, comment, action, onDone }: {
  proposal: Proposal; comment: Comment; action: CommentAction; onDone: () => void;
}) {
  const [note, setNote] = useState("");
  const mark = useAction(proposal.id, "comment-status");
  const { label, button } = STATUS_FORM[action];
  return (
    <form className="reply" onSubmit={(e) => {
      e.preventDefault();
      mark.mutate({ comment: comment.id, action, note }, { onSuccess: onDone });
    }}>
      <ErrorNote error={mark.error} />
      <Field label={label} error={fieldError(mark.error, "note")}
        hint={action === "rejected" ? `${comment.user_name} will see your reason, and can reopen the comment.` : undefined}>
        <textarea rows={2} autoFocus required={action === "rejected"} maxLength={5000} value={note}
          onChange={(e) => setNote(e.target.value)} />
      </Field>
      <div className="buttons">
        <button className={action === "rejected" ? "danger" : "primary"} disabled={mark.isPending}>{button}</button>
        <button type="button" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

function CommentForm({ id, replyTo, name, onDone, section }: {
  id: number; replyTo?: ReplyTo; name?: string; onDone?: () => void; section?: CommentSection;
}) {
  const [body, setBody] = useState("");
  const [about, setAbout] = useState<CommentSection>(section ?? "general");
  const add = useAction(id, "comment");
  return (
    <form className={replyTo ? "reply" : "new-comment"} onSubmit={(e) => {
      e.preventDefault();
      add.mutate(replyTo ? { body, reply_to: replyTo } : { body, section: about },
        { onSuccess: () => { setBody(""); onDone?.(); } });
    }}>
      <ErrorNote error={add.error} />
      {!replyTo && (
        <Field label="About" hint="It stays open until the proposer or a Responsible member resolves or rejects it.">
          <select value={about} onChange={(e) => setAbout(e.target.value as CommentSection)}>
            {(Object.keys(COMMENT_SECTION) as CommentSection[]).map((key) => (
              <option key={key} value={key}>{COMMENT_SECTION[key]}</option>
            ))}
          </select>
        </Field>
      )}
      <Field label={replyTo ? `Reply to ${name}` : "Add a comment"}>
        <textarea rows={3} required autoFocus={!!replyTo} maxLength={5000} value={body}
          onChange={(e) => setBody(e.target.value)} />
      </Field>
      <div className="buttons">
        <button disabled={add.isPending}>{replyTo ? "Send reply" : "Add comment"}</button>
        {onDone && <button type="button" onClick={onDone}>Cancel</button>}
      </div>
    </form>
  );
}

function History({ id }: { id: number }) {
  const events = useQuery({ queryKey: ["history", id], queryFn: () => api<AuditEvent[]>(`proposals/${id}/history`) });
  if (events.isError) return <ErrorNote error={events.error} />;
  if (!events.data) return <Loading />;
  return <section><Timeline events={events.data} /></section>;
}
