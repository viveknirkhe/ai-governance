import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, fieldError } from "../api";
import { useMe } from "../auth";
import { date } from "../labels";
import type { Organization } from "../types";
import { ErrorNote, Field, Loading } from "../ui";

const BLANK = { name: "", admin_name: "", admin_email: "", admin_password: "" };

/** For platform operators. It creates and suspends organizations, and shows nothing inside them. */
export function Platform() {
  const client = useQueryClient();
  const me = useMe();
  const organizations = useQuery({
    queryKey: ["organizations"],
    queryFn: () => api<Organization[]>("platform/organizations"),
  });
  const [form, setForm] = useState(BLANK);
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["organizations"] });
    client.invalidateQueries({ queryKey: ["me"] }); // the operator may have made themselves its administrator
  };
  const create = useMutation({
    mutationFn: () => api<Organization>("platform/organizations", "POST", form),
    onSuccess: () => {
      setForm(BLANK);
      refresh();
    },
  });
  const change = useMutation({
    mutationFn: (o: Organization) =>
      api<Organization>(`platform/organizations/${o.id}`, "PATCH", { is_active: !o.is_active }),
    onSuccess: refresh,
  });
  const text = (key: keyof typeof BLANK) => ({
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }),
  });
  return (
    <>
      <div className="heading">
        <div><h1>Organizations</h1><p className="muted">Each organization's data is visible only to its own people.</p></div>
      </div>
      <form className="panel" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
        <h2>New organization</h2>
        <ErrorNote error={create.error} />
        <div className="columns">
          <Field label="Organization name" error={fieldError(create.error, "name")}>
            <input required maxLength={120} {...text("name")} />
          </Field>
          <Field label="Administrator's name" error={fieldError(create.error, "admin_name")}>
            <input required maxLength={150} {...text("admin_name")} />
          </Field>
          <Field label="Administrator's email" error={fieldError(create.error, "admin_email")}>
            <input type="email" required maxLength={191} {...text("admin_email")} />
          </Field>
          {me.can_set_passwords && (
            <Field label="Password (testing only)" error={fieldError(create.error, "admin_password")}
              hint="At least 12 characters. Leave empty to email an invitation instead.">
              <input type="password" autoComplete="new-password" maxLength={256} {...text("admin_password")} />
            </Field>
          )}
        </div>
        <div className="buttons">
          <button className="primary" disabled={create.isPending}>{form.admin_password ? "Create organization" : "Create and send invitation"}</button>
        </div>
      </form>
      <ErrorNote error={organizations.error ?? change.error} />
      {organizations.isPending && <Loading />}
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Name</th><th>Active people</th><th>Created</th><th>Status</th><th><span className="sr-only">Actions</span></th></tr>
          </thead>
          <tbody>
            {organizations.data?.map((o) => (
              <tr key={o.id}>
                <td className="main">{o.name}</td>
                <td>{o.member_count}</td>
                <td>{date(o.created_at)}</td>
                <td>{o.is_active ? "Active" : "Suspended"}</td>
                <td className="row-actions">
                  {/* A full page load, so nothing cached carries over between organizations. */}
                  <a href={`/o/${o.id}/people`}>Manage people</a>
                  <button className="link" disabled={change.isPending}
                    onClick={() => {
                      if (!o.is_active || window.confirm(`Suspend ${o.name}? Nobody will be able to use it until you reactivate it.`)) {
                        change.mutate(o);
                      }
                    }}>
                    {o.is_active ? "Suspend" : "Reactivate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
