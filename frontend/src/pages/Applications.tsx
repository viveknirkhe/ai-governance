import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, fieldError } from "../api";
import { useMe } from "../auth";
import { KIND, money } from "../labels";
import type { Application } from "../types";
import { Empty, ErrorNote, Field, Loading, Options } from "../ui";
import { ProposalList } from "./ProposalList";

const state = (a: Application) =>
  [KIND[a.kind], !a.is_verified && "Unverified", !a.is_active && "Retired"].filter(Boolean).join(" · ");

/** The starting point: every application, system and service, with its AI use cases. */
export function Applications() {
  const me = useMe();
  const navigate = useNavigate();
  const applications = useQuery({ queryKey: ["applications"], queryFn: () => api<Application[]>("applications") });
  const [search, setSearch] = useState("");
  const [show, setShow] = useState("active");
  const [adding, setAdding] = useState(false);
  const text = search.trim().toLowerCase();
  const all = applications.data ?? [];
  const shown = all.filter((a) =>
    (show === "retired" ? !a.is_active : a.is_active)
    && (show !== "unverified" || !a.is_verified)
    && (show !== "used" || a.proposal_count > 0)
    && `${a.name} ${a.description}`.toLowerCase().includes(text));

  return (
    <>
      <div className="heading">
        <div>
          <h1>Applications</h1>
          <p className="muted">
            Choose an application, system or service to see its AI use cases or propose a new one. Each use case is
            its own proposal, with its own review and approval.
          </p>
        </div>
        {!adding && <button onClick={() => setAdding(true)}>Add application</button>}
      </div>
      {adding && (
        <ApplicationForm onCancel={() => setAdding(false)} onSaved={(a) => navigate(`/applications/${a.id}`)} />
      )}
      <div className="filters" role="search">
        <input type="search" aria-label="Search applications" placeholder="Search by name or description"
          value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Show" value={show} onChange={(e) => setShow(e.target.value)}>
          <option value="active">All active</option>
          <option value="used">With use cases</option>
          <option value="unverified">Unverified</option>
          <option value="retired">Retired</option>
        </select>
      </div>
      <ErrorNote error={applications.error} />
      {applications.isPending && <Loading />}
      {applications.data && shown.length === 0 && (
        <Empty title={all.length ? "No applications match" : "No applications yet"}>
          <p>If yours isn't listed, add it and then propose a use case for it.</p>
        </Empty>
      )}
      {shown.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Application</th><th className="num">Use cases</th><th className="num">In progress</th>
                <th className="num">Approved</th><th className="num">Approved first-year cost</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((a) => (
                <tr key={a.id}>
                  <td className="main">
                    <Link to={`/applications/${a.id}`}>{a.name}</Link>
                    <span className="muted">{state(a)}</span>
                  </td>
                  <td className="num">{a.proposal_count}</td>
                  <td className="num">{a.in_progress_count}</td>
                  <td className="num">{a.approved_count}</td>
                  <td className="num">{money(a.approved_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {shown.length > 0 && !me.is_admin && !me.is_manager && (
        <p className="muted below">Numbers count only the use cases you proposed or whose RACI team you are on.</p>
      )}
    </>
  );
}

export function ApplicationPage() {
  const { id } = useParams();
  const me = useMe();
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const query = useQuery({ queryKey: ["applications", id], queryFn: () => api<Application>(`applications/${id}`) });
  const change = useMutation({
    mutationFn: (body: Partial<Application>) => api<Application>(`applications/${id}`, "PATCH", body),
    onSuccess: () => {
      for (const key of ["applications", "audit"]) client.invalidateQueries({ queryKey: [key] });
    },
  });
  if (query.error instanceof ApiError && query.error.status === 404) {
    return <Empty title="Application not found"><Link to="/applications">See all applications</Link></Empty>;
  }
  if (query.isError) return <ErrorNote error={query.error} />;
  if (!query.data) return <Loading />;
  const a = query.data;
  const figure = (label: string, value: string | number) => <div><dt>{label}</dt><dd>{value}</dd></div>;

  return (
    <>
      <p className="crumbs"><Link to="/applications">Applications</Link></p>
      <div className="heading">
        <div>
          <h1>{a.name}</h1>
          <p className="muted">
            {state(a)}{!a.is_verified && a.created_by_name && `, added by ${a.created_by_name}`}
          </p>
        </div>
        <div className="buttons">
          {me.is_manager && !editing && (
            <>
              {!a.is_verified && (
                <button disabled={change.isPending} onClick={() => change.mutate({ is_verified: true })}>Verify</button>
              )}
              <button onClick={() => setEditing(true)}>Edit</button>
              <button disabled={change.isPending} onClick={() => change.mutate({ is_active: !a.is_active })}>
                {a.is_active ? "Retire" : "Restore"}
              </button>
            </>
          )}
          {a.is_active && <Link className="button primary" to={`/applications/${a.id}/new`}>Propose a use case</Link>}
        </div>
      </div>
      <ErrorNote error={change.error} />
      {!a.is_active && <p className="note">This application is retired, so no new use cases can be proposed for it.</p>}
      {editing
        ? <ApplicationForm application={a} onCancel={() => setEditing(false)} onSaved={() => setEditing(false)} />
        : (
          <section>
            {a.description && <p className="prose about">{a.description}</p>}
            <dl className="addresses">
              {address("Source repository", a.source_repo_url)}
              {a.local_repo_path && address("Local clone", a.local_repo_path)}
              {address("Test deployment URL", a.test_deployment_url)}
              {address("Production deployment URL", a.deployment_url)}
            </dl>
            <dl className="figures">
              {figure("Use cases", a.proposal_count)}
              {figure("In progress", a.in_progress_count)}
              {figure("Approved", a.approved_count)}
              {figure("Approved first-year cost", money(a.approved_cost))}
            </dl>
          </section>
        )}
      <ProposalList key={a.id} application={a} />
    </>
  );
}

function address(label: string, value: string) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        {!value ? <span className="muted">Not given yet</span>
          : /^https?:\/\//.test(value) ? <a href={value} target="_blank" rel="noreferrer noopener">{value}</a> : value}
      </dd>
    </div>
  );
}

function ApplicationForm({ application, onSaved, onCancel }: {
  application?: Application; onSaved: (saved: Application) => void; onCancel: () => void;
}) {
  const client = useQueryClient();
  const [name, setName] = useState(application?.name ?? "");
  const [kind, setKind] = useState<string>(application?.kind ?? "application");
  const [description, setDescription] = useState(application?.description ?? "");
  const [repo, setRepo] = useState(application?.source_repo_url ?? "");
  const [clone, setClone] = useState(application?.local_repo_path ?? "");
  const me = useMe();
  const [testUrl, setTestUrl] = useState(application?.test_deployment_url ?? "");
  const [url, setUrl] = useState(application?.deployment_url ?? "");
  const save = useMutation({
    mutationFn: () => {
      const body = { name, kind, description, source_repo_url: repo.trim(), test_deployment_url: testUrl.trim(),
        deployment_url: url.trim(), ...(me.is_manager && { local_repo_path: clone.trim() }) };
      return application
        ? api<Application>(`applications/${application.id}`, "PATCH", body)
        : api<Application>("applications", "POST", body);
    },
    onSuccess: (saved) => {
      for (const key of ["applications", "proposals", "proposal", "audit"]) client.invalidateQueries({ queryKey: [key] });
      onSaved(saved);
    },
  });
  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2>{application ? `Edit ${application.name}` : "Add an application, system or service"}</h2>
      <ErrorNote error={save.error} />
      <div className="columns">
        <Field label="Name" error={fieldError(save.error, "name")}>
          <input required autoFocus maxLength={180} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Type">
          <select value={kind} onChange={(e) => setKind(e.target.value)}><Options labels={KIND} /></select>
        </Field>
      </div>
      <Field label="Description" hint="What it does and who uses it." error={fieldError(save.error, "description")}>
        <textarea rows={3} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <p className="muted">
        Compliance tools use these. After approval, they check the code uses only the approved model, and then
        check and monitor the deployments. Add them now if you know them; they can be given later.
      </p>
      <Field label="Source repository" hint="For example https://github.com/company/app or git@github.com:company/app.git"
        error={fieldError(save.error, "source_repo_url")}>
        <input maxLength={500} value={repo} onChange={(e) => setRepo(e.target.value)} />
      </Field>
      {me.is_manager && (
        <Field label="Local clone" hint="A folder on the server holding a clone, used when the address above is missing or can't be reached."
          error={fieldError(save.error, "local_repo_path")}>
          <input maxLength={500} value={clone} onChange={(e) => setClone(e.target.value)} />
        </Field>
      )}
      {!me.is_manager && (
        <p className="hint">If the repository can't be reached, a manager can give a local clone folder instead.</p>
      )}
      <div className="columns">
        <Field label="Test deployment URL" hint="For example https://app-test.company.com"
          error={fieldError(save.error, "test_deployment_url")}>
          <input type="url" maxLength={500} value={testUrl} onChange={(e) => setTestUrl(e.target.value)} />
        </Field>
        <Field label="Production deployment URL" hint="Where people use it, for example https://app.company.com"
          error={fieldError(save.error, "deployment_url")}>
          <input type="url" maxLength={500} value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
      </div>
      <div className="buttons">
        <button className="primary" disabled={save.isPending}>{application ? "Save" : "Add application"}</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
