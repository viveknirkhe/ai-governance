import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, type ReactNode, useState } from "react";
import { api, fieldError } from "../api";
import { useMe } from "../auth";
import { date, DOMAIN, RISK_TIER, TIER_FROM, TIER_MEANING } from "../labels";
import type { Control, ControlContent, DraftControl, RiskTier, TrustBar as Bar, TrustBarVersion } from "../types";
import { Empty, ErrorNote, Field, Loading, Options } from "../ui";

const TIERS = Object.keys(RISK_TIER) as RiskTier[];
const DOMAINS = Object.keys(DOMAIN);
/** A control applies to its lowest tier and every higher one. */
const covers = (lowest: RiskTier | "", tier: RiskTier) => !!lowest && TIERS.indexOf(tier) >= TIERS.indexOf(lowest);

/** The controls an AI agent must meet to be trusted. The CIO edits a draft; everyone reads what is published. */
export function TrustBar() {
  const me = useMe();
  const bar = useQuery({ queryKey: ["trust-bar"], queryFn: () => api<Bar>("trust-bar") });
  const [tab, setTab] = useState<"published" | "draft">("published");

  return (
    <>
      <div className="heading">
        <div>
          <h1>Trust bar</h1>
          <p className="muted">
            The controls an AI agent must meet to be trusted with a given level of risk. Each published version is
            kept as it was.
          </p>
        </div>
      </div>
      {me.is_cio && (
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "published"} onClick={() => setTab("published")}>Published</button>
          <button role="tab" aria-selected={tab === "draft"} onClick={() => setTab("draft")}>Edit draft</button>
        </div>
      )}
      <ErrorNote error={bar.error} />
      {bar.isPending && <Loading />}
      {bar.data && (tab === "draft" && me.is_cio ? <Draft bar={bar.data} /> : <Published bar={bar.data} />)}
      <Rules />
    </>
  );
}

function Published({ bar }: { bar: Bar }) {
  const [number, setNumber] = useState<number | null>(null); // null follows the latest
  const [tier, setTier] = useState<RiskTier | "">("");
  const older = number !== null && number !== bar.published?.number;
  const chosen = useQuery({
    queryKey: ["trust-bar", number],
    queryFn: () => api<TrustBarVersion>(`trust-bar/versions/${number}`),
    enabled: older,
  });
  const version = older ? chosen.data : bar.published;

  if (!bar.published) {
    return <Empty title="Nothing has been published yet"><p>The CIO publishes the trust bar for the organization.</p></Empty>;
  }
  return (
    <>
      <div className="filters">
        <select aria-label="Version" value={number ?? bar.published.number} onChange={(e) => setNumber(Number(e.target.value))}>
          {bar.versions.map((v, i) => (
            <option key={v.number} value={v.number}>Version {v.number}{i === 0 ? " (current)" : ""}</option>
          ))}
        </select>
        <select aria-label="Risk tier" value={tier} onChange={(e) => setTier(e.target.value as RiskTier | "")}>
          <option value="">All risk tiers</option>
          {TIERS.map((t) => <option key={t} value={t}>{RISK_TIER[t]} risk</option>)}
        </select>
      </div>
      <ErrorNote error={chosen.error} />
      {!version && !chosen.error && <Loading />}
      {version && <>
        <p className="about muted">
          Published by {version.published_by} on {date(version.published_at)}. <span className="prose">{version.note}</span>
        </p>
        <Controls controls={version.controls.filter((c) => !tier || covers(c.lowest_tier, tier))} />
      </>}
    </>
  );
}

const COLUMNS = 5;

/**
 * One table for the whole bar, with a heading row for each domain. In the draft, `onAdd` shows every
 * domain, and `editor` puts a form in place of a row or under a domain's heading.
 */
function Controls<T extends Control>({ controls, actions, onAdd, editor }: {
  controls: T[];
  actions?: (control: T) => ReactNode;
  onAdd?: (domain: string) => void;
  editor?: { id?: number; domain?: string; form: ReactNode };
}) {
  const form = <tr className="editing"><td colSpan={COLUMNS}>{editor?.form}</td></tr>;
  return (
    <div className="table-wrap">
      <table className="top controls">
        <thead>
          <tr><th>Short name</th><th>Control</th><th>Tiers</th><th>Evidence</th><th /></tr>
        </thead>
        {DOMAINS.map((domain) => {
          const own = controls.filter((c) => c.domain === domain);
          if (!own.length && !onAdd) return null;
          return (
            <tbody key={domain}>
              <tr className="domain">
                <th colSpan={COLUMNS - 1} scope="rowgroup">{DOMAIN[domain]}</th>
                <th className="row-actions">
                  {onAdd && <button className="link" aria-label={`Add a control to ${DOMAIN[domain]}`} onClick={() => onAdd(domain)}>Add</button>}
                </th>
              </tr>
              {editor?.domain === domain && form}
              {own.map((c) => editor?.id === c.id ? <Fragment key={c.id}>{form}</Fragment> : (
                <tr key={c.id} className={"is_active" in c && !c.is_active ? "retired" : ""}>
                  <td className="nowrap"><strong>{c.short_name}</strong></td>
                  <td className="statement">
                    {c.statement}
                    {"is_active" in c && !c.is_active && <span className="muted"> · Retired</span>}
                  </td>
                  <td className="nowrap"><Tiers lowest={c.lowest_tier} /></td>
                  <td className="evidence">{c.evidence}</td>
                  <td className="row-actions">{actions?.(c)}</td>
                </tr>
              ))}
            </tbody>
          );
        })}
      </table>
    </div>
  );
}

/** Shown as L M H. */
function Tiers({ lowest }: { lowest: RiskTier | "" }) {
  if (!lowest) return <span className="open-count">Not set</span>;
  const applies = TIERS.filter((t) => covers(lowest, t));
  return (
    <span title={applies.map((t) => RISK_TIER[t]).join(", ")}>
      {applies.map((t) => RISK_TIER[t][0]).join(" ")}
    </span>
  );
}

function useRefresh() {
  const client = useQueryClient();
  return () => {
    for (const key of ["trust-bar", "trust-controls", "audit"]) client.invalidateQueries({ queryKey: [key] });
  };
}

function Draft({ bar }: { bar: Bar }) {
  const refresh = useRefresh();
  const controls = useQuery({ queryKey: ["trust-controls"], queryFn: () => api<DraftControl[]>("trust-bar/controls") });
  const [editing, setEditing] = useState<{ control: DraftControl } | { domain: string } | null>(null);
  const retire = useMutation({
    mutationFn: (c: DraftControl) => api(`trust-bar/controls/${c.id}`, "PATCH", { is_active: !c.is_active }),
    onSuccess: refresh,
  });
  const defaults = useMutation({ mutationFn: () => api("trust-bar/defaults", "POST"), onSuccess: refresh });

  if (controls.isPending) return <Loading />;
  if (controls.isError) return <ErrorNote error={controls.error} />;

  const control = editing && "control" in editing ? editing.control : null;
  const domain = editing && "domain" in editing ? editing.domain : undefined;
  const editor = editing ? {
    id: control?.id,
    domain,
    form: (
      <ControlForm key={control?.id ?? domain} control={control} domain={control?.domain ?? domain!}
        all={controls.data} onDone={() => setEditing(null)} />
    ),
  } : undefined;

  return (
    <>
      <Publish bar={bar} />
      <ErrorNote error={retire.error ?? defaults.error} />
      {!!bar.missing_defaults?.length && (
        <div className="filters">
          <button disabled={defaults.isPending} onClick={() => defaults.mutate()}>
            Add default controls ({bar.missing_defaults.join(", ")})
          </button>
        </div>
      )}
      <Controls controls={controls.data} editor={editor} onAdd={(d) => setEditing({ domain: d })}
        actions={(c) => (
          <>
            <button className="link" onClick={() => setEditing({ control: c })}>Edit</button>
            <button className="link" disabled={retire.isPending} onClick={() => retire.mutate(c)}>
              {c.is_active ? "Retire" : "Restore"}
            </button>
          </>
        )} />
    </>
  );
}

function Publish({ bar }: { bar: Bar }) {
  const refresh = useRefresh();
  const [note, setNote] = useState("");
  const publish = useMutation({
    mutationFn: () => api("trust-bar/publish", "POST", { note, base: bar.published?.number ?? 0 }),
    onSuccess: () => { setNote(""); refresh(); },
    onError: refresh,
  });
  const pending = bar.pending;
  const changes = pending
    ? ([["Added", pending.added], ["Changed", pending.changed], ["Removed", pending.removed]] as const)
        .filter(([, codes]) => codes.length)
    : [];
  const next = (bar.published?.number ?? 0) + 1;

  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); publish.mutate(); }}>
      <h2>{changes.length ? "Unpublished changes" : "The draft matches the published version"}</h2>
      {changes.map(([label, codes]) => <p key={label}>{label}: {codes.join(", ")}</p>)}
      {changes.length > 0 && <>
        <Field label="What changed, and any exceptions" error={fieldError(publish.error, "note")}>
          <textarea required rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <button className="primary" disabled={publish.isPending}>Publish version {next}</button>
      </>}
      <ErrorNote error={publish.error} />
    </form>
  );
}

function ControlForm({ control, domain, all, onDone }: {
  control: DraftControl | null;
  domain: string;
  all: DraftControl[];
  onDone: () => void;
}) {
  const refresh = useRefresh();
  const [form, setForm] = useState<ControlContent>({
    domain,
    short_name: control?.short_name ?? "",
    statement: control?.statement ?? "",
    lowest_tier: control?.lowest_tier ?? "",
    evidence: control?.evidence ?? "",
  });
  const save = useMutation({
    mutationFn: () => control
      ? api(`trust-bar/controls/${control.id}`, "PATCH", form)
      : api("trust-bar/controls", "POST", form),
    onSuccess: () => { refresh(); onDone(); },
  });
  const set = (key: keyof ControlContent) => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value });
  const error = (key: string) => fieldError(save.error, key);
  // What the server will choose if the short name is left empty.
  const numbers = all
    .filter((c) => c.short_name.startsWith(form.domain))
    .map((c) => Number(c.short_name.slice(1)) || 0);

  return (
    <form className="control-form" aria-label={control ? `Edit ${control.short_name}` : "Add a control"}
      onSubmit={(e) => { e.preventDefault(); save.mutate(); }}
      onKeyDown={(e) => { if (e.key === "Escape") onDone(); }}>
      <ErrorNote error={save.error} />
      <Field label="Short name" error={error("short_name")}>
        <input maxLength={10} disabled={control?.was_published} required={!!control}
          placeholder={`${form.domain}${Math.max(0, ...numbers) + 1}`}
          value={form.short_name} onChange={set("short_name")} />
      </Field>
      <Field label="Domain" error={error("domain")}>
        <select value={form.domain} onChange={set("domain")}><Options labels={DOMAIN} /></select>
      </Field>
      <Field label="Lowest risk tier" error={error("lowest_tier") ?? error("critical_from")}>
        <select value={form.lowest_tier} onChange={set("lowest_tier")}>
          <option value="">Not set</option>
          {TIERS.map((t) => <option key={t} value={t}>{TIER_FROM[t]}</option>)}
        </select>
      </Field>
      <div className="full">
        <Field label="Control" error={error("statement")}>
          <textarea autoFocus required rows={2} maxLength={500} placeholder="What must be true, in one sentence"
            value={form.statement} onChange={set("statement")} />
        </Field>
      </div>
      <div className="full">
        <Field label="Evidence" error={error("evidence")}>
          <input maxLength={2000} placeholder="What must exist for a pass" value={form.evidence} onChange={set("evidence")} />
        </Field>
      </div>
      <div className="buttons full">
        <button className="primary" disabled={save.isPending}>{control ? "Save to draft" : "Add to draft"}</button>
        <button type="button" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

/** How the bar is applied. Fixed for now. */
function Rules() {
  return (
    <section>
      <h2>How the bar is applied</h2>
      <h3>Risk tiers</h3>
      <ul>{TIERS.map((t) => <li key={t}><strong>{RISK_TIER[t]}:</strong> {TIER_MEANING[t]}</li>)}</ul>
      <h3>Verdicts</h3>
      <p>Each check gives a control one verdict, with the reason: met, partly met, not met, or not tested.</p>
      <p>An AI system or agent with no approved use case or register entry (shadow AI) is a finding in itself.</p>
      <h3>Gate rule</h3>
      <ul>
        <li><strong>Not yet:</strong> a critical control for the agent’s tier is not met or not tested.</li>
        <li><strong>Pass with conditions:</strong> every critical control is met or partly met, and each shortfall has an owner and a due date.</li>
        <li><strong>Pass:</strong> every control in scope is met.</li>
      </ul>
      <p className="muted">A named reviewer signs the result. Controls can’t be marked critical for now, and the system doesn’t record verdicts or gate results yet.</p>
    </section>
  );
}
