import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, fieldError } from "../api";
import { date } from "../labels";
import type { Lookup, User } from "../types";
import { ErrorNote, Field, Loading } from "../ui";

const BLANK = {
  email: "", full_name: "", job_title: "", department: null as number | null,
  is_active: true, is_system_admin: false, is_governance_admin: false, is_cio_team: false,
};

export function People() {
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<User[]>("users") });
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const [search, setSearch] = useState("");
  const invite = useMutation({ mutationFn: (id: number) => api<{ detail: string }>(`users/${id}/invite`, "POST") });
  const shown = users.data?.filter((u) =>
    `${u.full_name} ${u.email} ${u.department_name ?? ""}`.toLowerCase().includes(search.toLowerCase()));
  return (
    <>
      <div className="heading">
        <div><h1>People</h1><p className="muted">Only active people on this list can sign in.</p></div>
        <button className="primary" onClick={() => setEditing("new")}>Add person</button>
      </div>
      {editing && (
        <PersonForm key={editing === "new" ? "new" : editing.id} user={editing === "new" ? undefined : editing}
          onDone={() => setEditing(null)} />
      )}
      <div className="filters">
        <input type="search" aria-label="Search people" placeholder="Search name, email or department" value={search}
          onChange={(e) => setSearch(e.target.value)} />
      </div>
      <ErrorNote error={users.error ?? invite.error} />
      {invite.isSuccess && <p className="note" role="status">{invite.data.detail}</p>}
      {users.isPending && <Loading />}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Name</th><th>Department</th><th>Roles</th><th>Access</th><th>Last sign-in</th>
              <th><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {shown?.map((u) => (
              <tr key={u.id}>
                <td className="main">
                  {u.full_name}<span className="muted">{[u.email, u.job_title].filter(Boolean).join(" · ")}</span>
                </td>
                <td>{u.department_name ?? "Not set"}</td>
                <td>
                  {[u.is_system_admin && "System", u.is_governance_admin && "Governance", u.is_cio_team && "CIO team"]
                    .filter(Boolean).join(", ") || "No"}
                </td>
                <td>{!u.is_active ? "Deactivated" : u.has_password ? "Active" : "Invited"}</td>
                <td>{date(u.last_login)}</td>
                <td className="row-actions">
                  <button className="link" onClick={() => { setEditing(u); window.scrollTo(0, 0); }}>Edit</button>
                  {u.is_active && (
                    <button className="link" disabled={invite.isPending} onClick={() => invite.mutate(u.id)}>
                      {u.has_password ? "Send password reset" : "Resend invitation"}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function PersonForm({ user, onDone }: { user?: User; onDone: () => void }) {
  const client = useQueryClient();
  const [form, setForm] = useState(() => user
    ? {
        email: user.email, full_name: user.full_name, job_title: user.job_title, department: user.department,
        is_active: user.is_active, is_system_admin: user.is_system_admin,
        is_governance_admin: user.is_governance_admin, is_cio_team: user.is_cio_team,
      }
    : BLANK);
  const departments = useQuery({ queryKey: ["departments"], queryFn: () => api<Lookup[]>("departments") });
  const save = useMutation({
    mutationFn: () => (user ? api<User>(`users/${user.id}`, "PATCH", form) : api<User>("users", "POST", form)),
    onSuccess: () => {
      for (const key of ["users", "people", "me", "audit"]) client.invalidateQueries({ queryKey: [key] });
      onDone();
    },
  });
  const text = (key: "email" | "full_name" | "job_title") => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }),
  });
  const check = (key: "is_active" | "is_system_admin" | "is_governance_admin" | "is_cio_team", label: string) => (
    <label className="radio">
      <input type="checkbox" checked={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.checked })} />{" "}
      {label}
    </label>
  );
  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2>{user ? `Edit ${user.full_name}` : "Add person"}</h2>
      <ErrorNote error={save.error} />
      <div className="columns">
        <Field label="Full name" error={fieldError(save.error, "full_name")}>
          <input required autoFocus maxLength={150} {...text("full_name")} />
        </Field>
        <Field label="Work email" error={fieldError(save.error, "email")}>
          <input type="email" required maxLength={191} {...text("email")} />
        </Field>
        <Field label="Job title"><input maxLength={150} {...text("job_title")} /></Field>
        <Field label="Department">
          <select value={form.department ?? ""}
            onChange={(e) => setForm({ ...form, department: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Not set</option>
            {departments.data?.filter((d) => d.is_active || d.id === form.department)
              .map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </Field>
      </div>
      {check("is_governance_admin", "Governance administrator: confirms RACI teams and manages lists")}
      {check("is_system_admin", "System administrator: manages who can sign in")}
      {check("is_cio_team", "CIO team: approves the AI vendors and models proposals can use")}
      {user && check("is_active", "Active: can sign in")}
      <div className="buttons">
        <button className="primary" disabled={save.isPending}>{user ? "Save" : "Add and send invitation"}</button>
        <button type="button" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}
