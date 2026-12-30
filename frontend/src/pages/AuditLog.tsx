import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { dateTime } from "../labels";
import type { AuditEvent, Page } from "../types";
import { Changes, Empty, ErrorNote, Loading } from "../ui";
import { Pager } from "./ProposalList";

const AREAS = {
  "proposal.": "Proposals", "team.": "RACI teams", "review.": "Reviews", "decision.": "Decisions",
  "comment.": "Comments", "auth.": "Sign-in", "user.": "People", "application.": "Applications",
  "department.": "Departments", "category.": "Categories", "ai_vendor.": "AI vendors", "ai_model.": "AI models",
  "organization.": "Organization",
};

export function AuditLog() {
  const [filters, setFilters] = useState({ search: "", action: "", since: "", until: "" });
  const [page, setPage] = useState(1);
  const search = useDeferredValue(filters.search);
  const query = new URLSearchParams(
    Object.entries({ ...filters, search, page: String(page) }).filter(([, value]) => value),
  ).toString();
  const events = useQuery({
    queryKey: ["audit", query],
    queryFn: () => api<Page<AuditEvent>>(`audit?${query}`),
    placeholderData: keepPreviousData,
  });
  const on = (key: keyof typeof filters) => ({
    value: filters[key],
    onChange: (e: { target: { value: string } }) => {
      setFilters({ ...filters, [key]: e.target.value });
      setPage(1);
    },
  });
  return (
    <>
      <div className="heading"><h1>Audit log</h1></div>
      <div className="filters">
        <input type="search" aria-label="Search the audit log" placeholder="Search person or action" {...on("search")} />
        <select aria-label="Area" {...on("action")}>
          <option value="">Area: any</option>
          {Object.entries(AREAS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <label>From <input type="date" {...on("since")} /></label>
        <label>To <input type="date" {...on("until")} /></label>
      </div>
      <ErrorNote error={events.error} />
      {events.isPending && <Loading />}
      {events.data?.count === 0 && <Empty title="Nothing matches"><p>Try a wider search.</p></Empty>}
      {!!events.data?.count && (
        <>
          <div className="table-wrap">
            <table className="top">
              <thead><tr><th>When</th><th>Who</th><th>What</th><th>Proposal</th><th>IP address</th></tr></thead>
              <tbody>
                {events.data.results.map((e) => (
                  <tr key={e.id}>
                    <td className="nowrap">{dateTime(e.created_at)}</td>
                    <td>{e.actor_label}</td>
                    <td>{e.summary}<Changes changes={e.changes} /></td>
                    <td className="nowrap">
                      {e.proposal && <Link to={`/proposals/${e.proposal}`}>{e.proposal_reference}</Link>}
                    </td>
                    <td className="muted">{e.ip_address}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={page} count={events.data.count} onPage={setPage} />
        </>
      )}
    </>
  );
}
