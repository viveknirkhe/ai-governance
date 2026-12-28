import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, fieldError } from "../api";
import type { Lookup } from "../types";
import { ErrorNote, Field, Loading } from "../ui";

export function Lists() {
  return (
    <>
      <div className="heading">
        <div>
          <h1>Lists</h1>
          <p className="muted">
            The choices people see on the proposal form. Retired entries stay on existing proposals.
          </p>
        </div>
      </div>
      <div className="columns">
        <LookupList path="departments" title="Departments" noun="department" />
        <LookupList path="categories" title="Categories" noun="category" />
      </div>
    </>
  );
}

function LookupList({ path, title, noun }: { path: string; title: string; noun: string }) {
  const client = useQueryClient();
  const items = useQuery({ queryKey: [path], queryFn: () => api<Lookup[]>(path) });
  const [name, setName] = useState("");
  const refresh = () => {
    for (const key of [path, "proposals", "proposal", "audit"]) client.invalidateQueries({ queryKey: [key] });
  };
  const add = useMutation({
    mutationFn: () => api(path, "POST", { name }),
    onSuccess: () => { setName(""); refresh(); },
  });
  const change = useMutation({
    mutationFn: ({ id, ...body }: Partial<Lookup> & { id: number }) => api(`${path}/${id}`, "PATCH", body),
    onSuccess: refresh,
  });
  const rename = (item: Lookup) => {
    const next = window.prompt(`Rename ${item.name}`, item.name)?.trim();
    if (next && next !== item.name) change.mutate({ id: item.id, name: next });
  };
  return (
    <section className="panel">
      <h2>{title}</h2>
      <ErrorNote error={items.error} />
      {change.isError && (
        <p className="note bad" role="alert">{fieldError(change.error, "name") ?? change.error.message}</p>
      )}
      {items.isPending && <Loading />}
      <table>
        <tbody>
          {items.data?.map((item) => (
            <tr key={item.id} className={item.is_active ? "" : "retired"}>
              <td>
                {item.name}
                {!item.is_active && <div className="muted">Retired</div>}
              </td>
              <td className="row-actions">
                <button className="link" onClick={() => rename(item)}>Rename</button>
                <button className="link" onClick={() => change.mutate({ id: item.id, is_active: !item.is_active })}>
                  {item.is_active ? "Retire" : "Restore"}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <form className="inline-add" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
        <Field label={`New ${noun}`} error={fieldError(add.error, "name") ?? add.error?.message}>
          <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <button disabled={add.isPending}>Add</button>
      </form>
    </section>
  );
}
