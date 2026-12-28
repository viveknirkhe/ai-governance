import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import { AUDIENCE, date } from "../labels";
import type { ActionItem } from "../types";
import { Empty, ErrorNote, Loading } from "../ui";

const TASK: Record<ActionItem["kind"], string> = {
  confirm_team: "Confirm the RACI team",
  review: "Submit your review",
  decide: "Make the decision",
  revise: "Make the requested changes",
  answer_comments: "Answer open comments",
  finish_draft: "Finish your draft",
};

export function MyActions() {
  const actions = useQuery({ queryKey: ["my-actions"], queryFn: () => api<ActionItem[]>("my-actions") });
  return (
    <>
      <div className="heading">
        <h1>My actions</h1>
        <Link className="button primary" to="/applications">Propose a use case</Link>
      </div>
      <ErrorNote error={actions.error} />
      {actions.isPending && <Loading />}
      {actions.data?.length === 0 && (
        <Empty title="Nothing needs your attention">
          <p>We'll email you when it does. To propose a use of AI, <Link to="/applications">choose an application</Link>.</p>
        </Empty>
      )}
      <ul className="actions">
        {actions.data?.map(({ kind, proposal: p }) => (
          <li key={`${kind}-${p.id}`}>
            <Link to={`/proposals/${p.id}${kind === "finish_draft" ? "/edit" : kind === "answer_comments" ? "?tab=discussion" : ""}`}>
              <strong>{TASK[kind]}</strong>
              <span className="what">{p.title}</span>
              <span className="muted">
                {[p.reference, kind === "answer_comments" && `${p.open_comments} open`, p.application_name, p.department_name, AUDIENCE[p.audience], `updated ${date(p.updated_at)}`]
                  .filter(Boolean).join(" · ")}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
