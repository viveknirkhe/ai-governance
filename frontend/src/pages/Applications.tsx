import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, fieldError } from "../api";
import { useMe } from "../auth";
import { KIND, money } from "../labels";
import type { Application, Deployment, Environment, Repository } from "../types";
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
              {address("Repositories", a.repositories.flatMap((r) => [r.url, r.local_path && `Local clone: ${r.local_path}`]))}
              {ENVIRONMENTS.map(([environment, label]) => (
                <Fragment key={environment}>
                  {address(`${label} URLs`, a.deployments.filter((d) => d.environment === environment).map((d) => d.url))}
                </Fragment>
              ))}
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

const ENVIRONMENTS: [Environment, string][] = [
  ["development", "Development"], ["test", "Test"], ["production", "Production"],
];

function address(label: string, values: string[]) {
  const given = values.filter(Boolean);
  return (
    <div>
      <dt>{label}</dt>
      {given.length === 0 && <dd className="muted">Not given yet</dd>}
      {given.map((value) => (
        <dd key={value}>
          {/^https?:\/\//.test(value) ? <a href={value} target="_blank" rel="noreferrer noopener">{value}</a> : value}
        </dd>
      ))}
    </div>
  );
}

/** A row being edited. New rows have no id; key keeps React's inputs with their row. */
type Row<T> = Omit<T, "id"> & { id?: number; key: number };
let lastKey = 0;

function ApplicationForm({ application, onSaved, onCancel }: {
  application?: Application; onSaved: (saved: Application) => void; onCancel: () => void;
}) {
  const client = useQueryClient();
  const [name, setName] = useState(application?.name ?? "");
  const [kind, setKind] = useState<string>(application?.kind ?? "application");
  const [description, setDescription] = useState(application?.description ?? "");
  const me = useMe();
  const [repos, setRepos] = useState<Row<Repository>[]>(() =>
    application?.repositories.length
      ? application.repositories.map((r) => ({ ...r, key: ++lastKey }))
      : [{ url: "", local_path: "", key: ++lastKey }]);
  const [deployments, setDeployments] = useState<Row<Deployment>[]>(() =>
    application?.deployments.length
      ? application.deployments.map((d) => ({ ...d, key: ++lastKey }))
      : (["test", "production"] as const).map((environment) => ({ environment, url: "", key: ++lastKey })));
  const changeRepo = (key: number, change: Partial<Repository>) =>
    setRepos(repos.map((r) => (r.key === key ? { ...r, ...change } : r)));
  const changeDeployment = (key: number, change: Partial<Deployment>) =>
    setDeployments(deployments.map((d) => (d.key === key ? { ...d, ...change } : d)));
  const save = useMutation({
    mutationFn: () => {
      // Blank rows are left out, which removes an entry whose boxes were cleared.
      const body = {
        name, kind, description,
        repositories: repos.filter((r) => r.url.trim() || r.local_path.trim()).map((r) => ({
          id: r.id, url: r.url.trim(), ...(me.is_manager && { local_path: r.local_path.trim() }),
        })),
        deployments: deployments.filter((d) => d.url.trim()).map((d) => ({
          id: d.id, environment: d.environment, url: d.url.trim(),
        })),
      };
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
      <fieldset>
        <legend>Repositories</legend>
        <p className="hint">
          Every repository that holds this application's code, for example https://github.com/company/app or
          git@github.com:company/app.git.
          {me.is_manager
            ? " A local clone is a folder on the server, used when the address is missing or can't be reached."
            : " If a repository can't be reached, a manager can give a local clone folder instead."}
        </p>
        {repos.map((r, i) => (
          <div className="address-row" key={r.key}>
            <input aria-label={`Repository ${i + 1} address`} placeholder="Repository address" maxLength={500}
              value={r.url} onChange={(e) => changeRepo(r.key, { url: e.target.value })} />
            {me.is_manager
              ? <input aria-label={`Repository ${i + 1} local clone`} placeholder="Local clone (optional)" maxLength={500}
                  value={r.local_path} onChange={(e) => changeRepo(r.key, { local_path: e.target.value })} />
              : r.local_path && <span className="muted">Local clone: {r.local_path}</span>}
            <button type="button" className="link" onClick={() => setRepos(repos.filter((x) => x.key !== r.key))}>
              Remove
            </button>
          </div>
        ))}
        {fieldError(save.error, "repositories") && <p className="error">{fieldError(save.error, "repositories")}</p>}
        <button type="button" className="link"
          onClick={() => setRepos([...repos, { url: "", local_path: "", key: ++lastKey }])}>
          Add repository
        </button>
      </fieldset>
      <fieldset>
        <legend>Deployments</legend>
        <p className="hint">Where the application runs, for example https://app-test.company.com.</p>
        {deployments.map((d, i) => (
          <div className="address-row deployment" key={d.key}>
            <select aria-label={`Deployment ${i + 1} environment`} value={d.environment}
              onChange={(e) => changeDeployment(d.key, { environment: e.target.value as Environment })}>
              {ENVIRONMENTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <input type="url" aria-label={`Deployment ${i + 1} URL`} placeholder="https://" maxLength={500}
              value={d.url} onChange={(e) => changeDeployment(d.key, { url: e.target.value })} />
            <button type="button" className="link"
              onClick={() => setDeployments(deployments.filter((x) => x.key !== d.key))}>
              Remove
            </button>
          </div>
        ))}
        {fieldError(save.error, "deployments") && <p className="error">{fieldError(save.error, "deployments")}</p>}
        <button type="button" className="link"
          onClick={() => setDeployments([...deployments, { environment: "test", url: "", key: ++lastKey }])}>
          Add URL
        </button>
      </fieldset>
      <div className="buttons">
        <button className="primary" disabled={save.isPending}>{application ? "Save" : "Add application"}</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
