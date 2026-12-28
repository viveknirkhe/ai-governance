import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, fieldError } from "../api";
import { CONTENT_LEVEL, CONTENT_RISKS } from "../labels";
import type { AIModel, Lookup } from "../types";
import { Empty, ErrorNote, Field, Loading, Options } from "../ui";

const RISKS = Object.keys(CONTENT_RISKS) as (keyof typeof CONTENT_RISKS)[];

/** The CIO team's list of approved AI vendors and models. Proposals choose from it. */
export function AIModels() {
  const client = useQueryClient();
  const vendors = useQuery({ queryKey: ["ai-vendors"], queryFn: () => api<Lookup[]>("ai-vendors") });
  const models = useQuery({ queryKey: ["ai-models"], queryFn: () => api<AIModel[]>("ai-models") });
  const refresh = () => {
    for (const key of ["ai-vendors", "ai-models", "audit", "proposal"]) client.invalidateQueries({ queryKey: [key] });
  };
  const change = useMutation({
    mutationFn: ({ path, body }: { path: string; body: unknown }) => api(path, "PATCH", body),
    onSuccess: refresh,
  });
  const rename = (path: string, current: string) => {
    const next = window.prompt(`Rename ${current}`, current)?.trim();
    if (next && next !== current) change.mutate({ path, body: { name: next } });
  };

  return (
    <>
      <div className="heading">
        <div>
          <h1>AI vendors and models</h1>
          <p className="muted">
            Proposals can only choose models on this list. Retiring one stops new proposals choosing it; proposals
            that already chose it keep it.
          </p>
          <p className="muted">
            For each risk, set the strictest level the model has passed in internal testing. A proposal can use a
            model only if it is approved at the proposal's level or a stricter one for every risk. A model that
            hasn't been tested can't be used.
          </p>
        </div>
      </div>
      <ErrorNote error={vendors.error ?? models.error} />
      {change.isError && (
        <p className="note bad" role="alert">{fieldError(change.error, "name") ?? change.error.message}</p>
      )}
      {(vendors.isPending || models.isPending) && <Loading />}
      {vendors.data?.length === 0 && <Empty title="No vendors yet"><p>Add the first approved vendor below.</p></Empty>}
      {vendors.data?.map((vendor) => (
        <section key={vendor.id} className={vendor.is_active ? "" : "retired"}>
          <div className="heading">
            <h2>{vendor.name}{!vendor.is_active && <span className="muted"> Retired, with all its models</span>}</h2>
            <div className="row-actions">
              <button className="link" onClick={() => rename(`ai-vendors/${vendor.id}`, vendor.name)}>Rename</button>
              <button className="link"
                onClick={() => change.mutate({ path: `ai-vendors/${vendor.id}`, body: { is_active: !vendor.is_active } })}>
                {vendor.is_active ? "Retire vendor" : "Restore vendor"}
              </button>
            </div>
          </div>
          {models.data?.some((m) => m.vendor === vendor.id) && (
          <div className="table-wrap flat">
          <table className="levels">
            <thead>
              <tr><th>Model</th>{RISKS.map((key) => <th key={key}>{CONTENT_RISKS[key]}</th>)}<th /></tr>
            </thead>
            <tbody>
              {models.data?.filter((m) => m.vendor === vendor.id).map((model) => (
                <tr key={model.id} className={model.is_active ? "" : "retired"}>
                  <td>
                    {model.name}
                    {model.description && <div className="muted">{model.description}</div>}
                    {!model.is_active && <div className="muted">Retired</div>}
                  </td>
                  {RISKS.map((key) => (
                    <td key={key}>
                      <select aria-label={`${CONTENT_RISKS[key]} level for ${model.name}`} value={model[key]}
                        disabled={change.isPending}
                        onChange={(e) => change.mutate({ path: `ai-models/${model.id}`, body: { [key]: e.target.value } })}>
                        <option value="">Not tested</option><Options labels={CONTENT_LEVEL} />
                      </select>
                    </td>
                  ))}
                  <td className="row-actions">
                    <button className="link" onClick={() => rename(`ai-models/${model.id}`, model.name)}>Rename</button>
                    <button className="link"
                      onClick={() => change.mutate({ path: `ai-models/${model.id}`, body: { is_active: !model.is_active } })}>
                      {model.is_active ? "Retire" : "Restore"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          )}
          <AddModel vendor={vendor.id} onAdded={refresh} />
        </section>
      ))}
      <AddVendor onAdded={refresh} />
    </>
  );
}

function AddModel({ vendor, onAdded }: { vendor: number; onAdded: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const add = useMutation({
    mutationFn: () => api("ai-models", "POST", { vendor, name, description }),
    onSuccess: () => { setName(""); setDescription(""); onAdded(); },
  });
  return (
    <form className="inline-add" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <Field label="New model" error={fieldError(add.error, "name") ?? add.error?.message}>
        <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <Field label="Notes (optional)">
        <input maxLength={500} placeholder="For example where it is hosted" value={description} onChange={(e) => setDescription(e.target.value)} />
      </Field>
      <button disabled={add.isPending}>Add model</button>
    </form>
  );
}

function AddVendor({ onAdded }: { onAdded: () => void }) {
  const [name, setName] = useState("");
  const add = useMutation({
    mutationFn: () => api("ai-vendors", "POST", { name }),
    onSuccess: () => { setName(""); onAdded(); },
  });
  return (
    <form className="panel inline-add" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
      <Field label="New vendor" error={fieldError(add.error, "name") ?? add.error?.message}>
        <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
      </Field>
      <button disabled={add.isPending}>Add vendor</button>
    </form>
  );
}
