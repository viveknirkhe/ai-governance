import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { dateTime } from "../labels";
import type { AIUse, RegisterRepository, RegisterRow } from "../types";
import { Empty, ErrorNote, Loading } from "../ui";

const busy = (row: RegisterRow) => row.repositories.some((r) => r.scan?.requested_at || r.scan?.status === "running");
const usesOf = (row: RegisterRow) => row.repositories.flatMap((r) => r.uses);

/** The AI register: every application, and the AI found in its code. */
export function Register() {
  const register = useQuery({
    queryKey: ["register"],
    queryFn: () => api<RegisterRow[]>("register"),
    refetchInterval: (query) => (query.state.data?.some(busy) ? 5000 : false),
  });
  const [onlyUnapproved, setOnlyUnapproved] = useState(false);
  const rows = register.data ?? [];
  const uses = rows.flatMap(usesOf);
  const unapproved = uses.filter((u) => !u.proposal).length;
  const listed = rows.filter((r) => r.repositories.length > 0 && (!onlyUnapproved || usesOf(r).some((u) => !u.proposal)));
  const without = rows.filter((r) => r.repositories.length === 0);

  return (
    <>
      <div className="heading">
        <div>
          <h1>AI register</h1>
          <p className="muted">
            The AI each application implements, found by an agent that reads its repositories. Matches to approved use
            cases are the agent's judgement, so check them.
          </p>
        </div>
      </div>
      <ErrorNote error={register.error} />
      {register.isPending && <Loading />}
      {register.data && (
        <div className="filters">
          <span>
            {uses.length} {uses.length === 1 ? "use" : "uses"} of AI,{" "}
            <span className={unapproved ? "open-count" : ""}>{unapproved} shadow AI</span>
          </span>
          <label><input type="checkbox" checked={onlyUnapproved} onChange={(e) => setOnlyUnapproved(e.target.checked)} /> Only shadow AI</label>
        </div>
      )}
      {register.data && rows.every((r) => r.repositories.length === 0) && (
        <Empty title="No repositories yet">
          <p>Add a repository address or local clone to an application to have it scanned.</p>
        </Empty>
      )}
      {listed.map((row) => <Application key={row.id} row={row} onlyUnapproved={onlyUnapproved} />)}
      {without.length > 0 && !onlyUnapproved && (
        <p className="muted">
          Not scanned, with no repository:{" "}
          {without.map((r, i) => <span key={r.id}>{i > 0 && ", "}<Link to={`/applications/${r.id}`}>{r.name}</Link></span>)}
        </p>
      )}
    </>
  );
}

function Application({ row, onlyUnapproved }: { row: RegisterRow; onlyUnapproved: boolean }) {
  const client = useQueryClient();
  const scanNow = useMutation({
    mutationFn: () => api(`register/${row.id}/scan`, "POST"),
    onSuccess: () => client.invalidateQueries({ queryKey: ["register"] }),
  });
  const count = row.repositories.length;
  const repositories = onlyUnapproved
    ? row.repositories.filter((r) => r.uses.some((u) => !u.proposal))
    : row.repositories;

  return (
    <section>
      <div className="heading">
        <div>
          <h2><Link to={`/applications/${row.id}`}>{row.name}</Link></h2>
          <p className="muted">
            {row.is_verified
              ? `${count} ${count === 1 ? "repository" : "repositories"}`
              : "Not scanned until a manager verifies the application."}
          </p>
        </div>
        {row.is_verified && <button disabled={busy(row) || scanNow.isPending} onClick={() => scanNow.mutate()}>Scan now</button>}
      </div>
      <ErrorNote error={scanNow.error} />
      {repositories.map((r) => (
        <Repository key={r.id} repository={r} verified={row.is_verified} onlyUnapproved={onlyUnapproved} />
      ))}
    </section>
  );
}

function Repository({ repository, verified, onlyUnapproved }: {
  repository: RegisterRepository; verified: boolean; onlyUnapproved: boolean;
}) {
  const scan = repository.scan;
  const uses = onlyUnapproved ? repository.uses.filter((u) => !u.proposal) : repository.uses;
  const state = scan?.status === "running" ? "Scanning now…"
    : scan?.requested_at ? "Scan queued…"
    : scan?.scanned_at ? `Code read ${dateTime(scan.scanned_at)} from the ${scan.source === "local" ? "local clone" : "repository"}, commit ${scan.commit.slice(0, 8)}.`
    : "Not scanned yet.";

  return (
    <div className="repository">
      <h3 title={repository.location}>{repository.name}</h3>
      {verified && <p className="muted">{state}</p>}
      {scan?.status === "failed" && <p className="note bad">The last scan failed. {scan.error}</p>}
      {scan?.status === "ok" && scan.error && <p className="note">{scan.error}</p>}
      {scan?.scanned_at && !scan.complete && <p className="note">The agent couldn't look at everything, so there may be more.</p>}
      {scan?.scanned_at && repository.uses.length === 0 && <p>No use of AI was found.</p>}
      {uses.length > 0 && (
        <div className="table-wrap flat">
          <table className="top register">
            <thead><tr><th>AI use</th><th>Vendor and model</th><th>Approval</th></tr></thead>
            <tbody>{uses.map((u) => <Use key={u.id} use={u} />)}</tbody>
          </table>
        </div>
      )}
      {scan?.notes && <details><summary>Agent's notes and files set aside</summary><p className="prose">{scan.notes}</p></details>}
    </div>
  );
}

function Use({ use }: { use: AIUse }) {
  return (
    <tr>
      <td className="main">
        <strong>{use.name}</strong>
        <div>{use.purpose}</div>
        {use.files.length > 0 && <div className="muted">{use.files.join(", ")}</div>}
        {use.prompt && <details><summary>Prompt</summary><pre>{use.prompt}</pre></details>}
      </td>
      <td>
        {use.vendor || <span className="muted">Vendor unknown</span>}
        <div>{use.model || <span className="muted">Model unknown</span>}</div>
      </td>
      <td>
        {use.proposal
          ? <><span className="tag approved">Approved</span> <Link to={`/proposals/${use.proposal}`}>{use.proposal_reference}</Link></>
          : <span className="tag unapproved">Shadow AI</span>}
        {use.proposal && use.model_check === "different" && <div className="open-count">Not the approved model</div>}
        <div className="muted">{use.match_reason}</div>
      </td>
    </tr>
  );
}
