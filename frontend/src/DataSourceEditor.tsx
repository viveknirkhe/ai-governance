import { SENSITIVITY, SOURCE_KIND } from "./labels";
import type { DataSource } from "./types";
import { Field, Options } from "./ui";

export type SourceRow = Pick<DataSource, "kind" | "name" | "location" | "purpose" | "data_sensitivity">;
export const BLANK_SOURCE: SourceRow = {
  kind: "sharepoint_site", name: "", location: "", purpose: "", data_sensitivity: "",
};
const WEB = new Set(["sharepoint_site", "sharepoint_folder", "external_url"]);
const LOCATION_HINT: Record<string, string> = {
  sharepoint_site: "The site's address, for example https://company.sharepoint.com/sites/finance",
  sharepoint_folder: "The folder's address, copied from the browser",
  database: "Server, database and tables, for example sql-prod-01 / Sales / Orders. Never a password.",
  external_url: "The full web address",
  other: "Where the data is. Never a password.",
};

export const filledSources = (rows: SourceRow[]) =>
  rows.filter((row) => row.name.trim() || row.location.trim() || row.purpose.trim());

interface Props {
  rows: SourceRow[];
  onChange: (rows: SourceRow[]) => void;
  none: boolean;
  onNone: (none: boolean) => void;
  error?: string;
}

export function DataSourceEditor({ rows, onChange, none, onNone, error }: Props) {
  const update = (index: number, change: Partial<SourceRow>) =>
    onChange(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));
  return (
    <>
      {!none && rows.map((row, index) => (
        <div className="source-row" key={index}>
          <div className="columns">
            <Field label="Type">
              <select value={row.kind} onChange={(e) => update(index, { kind: e.target.value })}>
                <Options labels={SOURCE_KIND} />
              </select>
            </Field>
            <Field label="Name">
              <input maxLength={200} value={row.name} onChange={(e) => update(index, { name: e.target.value })} />
            </Field>
            <Field label="Most sensitive data in it">
              <select value={row.data_sensitivity} onChange={(e) => update(index, { data_sensitivity: e.target.value })}>
                <option value="">Choose…</option>
                <Options labels={SENSITIVITY} />
              </select>
            </Field>
          </div>
          <Field label="Location" hint={LOCATION_HINT[row.kind]}>
            <input maxLength={1000} type={WEB.has(row.kind) ? "url" : "text"} value={row.location}
              onChange={(e) => update(index, { location: e.target.value })} />
          </Field>
          <Field label="What the AI will use it for">
            <input maxLength={2000} value={row.purpose} onChange={(e) => update(index, { purpose: e.target.value })} />
          </Field>
          <button type="button" className="link" onClick={() => onChange(rows.filter((_, i) => i !== index))}>
            Remove this data source
          </button>
        </div>
      ))}
      {error && <p className="error">{error}</p>}
      {!none && <button type="button" onClick={() => onChange([...rows, BLANK_SOURCE])}>Add data source</button>}
      <label className="radio none">
        <input type="checkbox" checked={none} onChange={(e) => onNone(e.target.checked)} /> The AI won't use any
        company or external data
      </label>
    </>
  );
}
