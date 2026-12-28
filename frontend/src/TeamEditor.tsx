import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { ROLE, ROLE_HELP } from "./labels";
import type { Person, Role, TeamMember } from "./types";
import { ErrorNote, Picker } from "./ui";

export interface TeamRow {
  user: number | null;
  role: Role;
}
export const toRows = (team: TeamMember[]): TeamRow[] =>
  team.length ? team.map(({ user, role }) => ({ user, role })) : [{ user: null, role: "R" }, { user: null, role: "A" }];
export const fromRows = (rows: TeamRow[]) => rows.filter((row) => row.user !== null);

interface Props {
  rows: TeamRow[];
  onChange: (rows: TeamRow[]) => void;
  proposer: number;
  error?: string;
}

export function TeamEditor({ rows, onChange, proposer, error }: Props) {
  const people = useQuery({ queryKey: ["people"], queryFn: () => api<Person[]>("people") });
  const update = (index: number, change: Partial<TeamRow>) =>
    onChange(rows.map((row, i) => (i === index ? { ...row, ...change } : row)));

  return (
    <div className="team-editor">
      <ErrorNote error={people.error} />
      {rows.map((row, index) => {
        const taken = new Set(rows.filter((_, i) => i !== index).map((r) => r.user));
        const options = (people.data ?? [])
          .filter((p) => p.id !== proposer && !taken.has(p.id))
          .map((p) => ({ id: p.id, label: `${p.full_name} (${p.email})` }));
        const gone = row.user !== null && people.data && !people.data.some((p) => p.id === row.user);
        return (
          <div className="team-row" key={index}>
            <select aria-label="Role" value={row.role} onChange={(e) => update(index, { role: e.target.value as Role })}>
              {(Object.keys(ROLE) as Role[]).map((r) => (
                <option key={r} value={r}>{ROLE[r]}: {ROLE_HELP[r].toLowerCase()}</option>
              ))}
            </select>
            <Picker aria-label="Person" options={options} value={row.user} onChange={(user) => update(index, { user })}
              placeholder={gone ? "No longer active, choose someone else" : "Search by name or email"} />
            <button type="button" className="link" onClick={() => onChange(rows.filter((_, i) => i !== index))}>Remove</button>
          </div>
        );
      })}
      {error && <p className="error">{error}</p>}
      <button type="button" onClick={() => onChange([...rows, { user: null, role: "C" }])}>Add person</button>
    </div>
  );
}
