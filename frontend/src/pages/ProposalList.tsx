import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useMe } from "../auth";
import { AUDIENCE, date, money, RISK, STATUS } from "../labels";
import type { Application, Lookup, Page, ProposalRow } from "../types";
import { Empty, ErrorNote, Loading, Options, StatusTag } from "../ui";

const COLUMNS: [label: string, sortKey: string, className?: string][] = [
  ["Proposal", "title"],
  ["Application", "application__name"],
  ["Status", "status"],
  ["Department", "department__name"],
  ["Category", "category__name"],
  ["Use", "audience"],
  ["Risk", "risk_level"],
  ["First-year cost", "first_year_cost", "num"],
  ["Updated", "updated_at"],
];
const PAGE_SIZE = 25;

/** All proposals, or only those for one application. */
export function ProposalList({ application }: { application?: Application }) {
  // Filters live in the address, so a filtered list can be bookmarked or shared.
  const [params, setParams] = useSearchParams();
  const me = useMe();
  const ordering = params.get("ordering") ?? "-updated_at";
  const page = Number(params.get("page") ?? 1);
  const set = (key: string, value: string) =>
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      if (value) next.set(key, value);
      else next.delete(key);
      if (key !== "page") next.delete("page");
      return next;
    }, { replace: true });

  const [search, setSearch] = useState(params.get("search") ?? "");
  useEffect(() => {
    if (search === (params.get("search") ?? "")) return;
    const timer = setTimeout(() => set("search", search), 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const query = new URLSearchParams(params);
  query.set("ordering", `${ordering},-id`);
  if (application) query.set("application", String(application.id));
  const list = useQuery({
    queryKey: ["proposals", query.toString()],
    queryFn: () => api<Page<ProposalRow>>(`proposals?${query}`),
    placeholderData: keepPreviousData,
  });
  const departments = useQuery({ queryKey: ["departments"], queryFn: () => api<Lookup[]>("departments") });
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api<Lookup[]>("categories") });
  const byId = (items?: Lookup[]) => items?.map((i) => <option key={i.id} value={i.id}>{i.name}</option>);
  const filtered = [...params.keys()].some((k) => k !== "ordering" && k !== "page");

  const columns = COLUMNS.filter(([label]) => !application || label !== "Application");
  const limited = !me.is_system_admin && !me.is_governance_admin;
  const showFilters = !application || filtered || (list.data?.count ?? 0) > 5;

  const filter = (key: string, label: string, options: React.ReactNode) => (
    <select aria-label={label} value={params.get(key) ?? ""} onChange={(e) => set(key, e.target.value)}>
      <option value="">{label}: any</option>
      {options}
    </select>
  );

  return (
    <>
      <div className="heading">
        <div>
          {application ? <h2>AI use cases</h2> : <h1>All proposals</h1>}
          {!application && limited && (
            <p className="muted">Proposals you made, and those whose RACI team you are on.</p>
          )}
          {application && limited && (
            <p className="muted">
              You see the ones you proposed or whose RACI team you are on. This application may have others.
            </p>
          )}
        </div>
        {!application && <Link className="button primary" to="/applications">Propose a use case</Link>}
      </div>
      {showFilters && <div className="filters" role="search">
        <input type="search" aria-label="Search proposals" value={search} onChange={(e) => setSearch(e.target.value)}
          placeholder="Search title, use case, application, person or AI-0001" />
        {filter("status", "Status", <Options labels={STATUS} />)}
        {filter("department", "Department", byId(departments.data))}
        {filter("category", "Category", byId(categories.data))}
        {filter("audience", "Use", <Options labels={AUDIENCE} />)}
        {filter("risk_level", "Risk", <Options labels={RISK} />)}
        {filter("involvement", "My part", <Options labels={{ proposer: "I proposed it", team: "I'm on the team" }} />)}
        {filtered && (
          <button className="link" onClick={() => { setSearch(""); setParams({}); }}>Clear</button>
        )}
      </div>}
      <ErrorNote error={list.error} />
      {list.isPending && <Loading />}
      {list.data?.count === 0 && (
        <Empty title={filtered ? "No proposals match" : application ? "No use cases to show" : "No proposals yet"}>
          <p>{filtered ? "Try removing a filter." : "Propose one to get started."}</p>
        </Empty>
      )}
      {!!list.data?.count && (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {columns.map(([label, key, className]) => {
                    const direction = ordering === key ? "ascending" : ordering === `-${key}` ? "descending" : undefined;
                    return (
                      <th key={key} className={className} aria-sort={direction}>
                        <button onClick={() => set("ordering", ordering === key ? `-${key}` : key)}>
                          {label}<span aria-hidden>{direction === "ascending" ? " ↑" : direction ? " ↓" : ""}</span>
                        </button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {list.data.results.map((p) => (
                  <tr key={p.id}>
                    <td className="main">
                      <Link to={`/proposals/${p.id}`}>{p.title}</Link>
                      <span className="muted">
                        {[p.reference, p.proposer_name].filter(Boolean).join(" · ")}
                        {!!p.open_comments && <> · <span className="open-count">{p.open_comments} open comment{p.open_comments === 1 ? "" : "s"}</span></>}
                      </span>
                    </td>
                    {!application && (
                      <td>{p.application ? <Link to={`/applications/${p.application}`}>{p.application_name}</Link> : "Not set"}</td>
                    )}
                    <td><StatusTag status={p.status} /></td>
                    <td>{p.department_name ?? "Not set"}</td>
                    <td>{p.category_name ?? "Not set"}</td>
                    <td>{AUDIENCE[p.audience]}</td>
                    <td>{p.risk_level ? <span className={`risk r${p.risk_level}`}>{RISK[p.risk_level]}</span> : "Not set"}</td>
                    <td className="num">{money(p.first_year_cost)}</td>
                    <td className="nowrap">{date(p.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={page} count={list.data.count} onPage={(n) => set("page", String(n))} />
        </>
      )}
    </>
  );
}

export function Pager({ page, count, onPage }: { page: number; count: number; onPage: (page: number) => void }) {
  const last = Math.ceil(count / PAGE_SIZE);
  return (
    <div className="pager">
      <span className="muted">
        {(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, count)} of {count}
      </span>
      {last > 1 && (
        <>
          <button disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
          <button disabled={page >= last} onClick={() => onPage(page + 1)}>Next</button>
        </>
      )}
    </div>
  );
}
