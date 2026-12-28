import {
  cloneElement, isValidElement, type ReactElement, type ReactNode, useEffect, useId, useState,
} from "react";
import { ApiError } from "./api";
import { dateTime, fieldName, STATUS } from "./labels";
import type { AuditEvent, Status } from "./types";

export const Loading = () => <p className="loading" role="status">Loading…</p>;

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p className="note bad" role="alert">
      {error instanceof ApiError ? error.message : "Something went wrong. Reload the page and try again."}
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><h2>{title}</h2>{children}</div>;
}

export const StatusTag = ({ status }: { status: Status }) => (
  <span className={`tag ${status}`}>{STATUS[status]}</span>
);

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  children: ReactElement;
}

/** Ties a label, hint and error message to the input inside it. */
export function Field({ label, hint, error, children }: FieldProps) {
  const id = useId();
  const describedBy = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined;
  const input = isValidElement<Record<string, unknown>>(children)
    ? cloneElement(children, { id, "aria-describedby": describedBy, "aria-invalid": error ? true : undefined })
    : children;
  return (
    <div className={error ? "field invalid" : "field"}>
      <label htmlFor={id}>{label}</label>
      {hint && <p className="hint" id={`${id}-hint`}>{hint}</p>}
      {input}
      {error && <p className="error" id={`${id}-error`}>{error}</p>}
    </div>
  );
}

interface PickerProps {
  options: { id: number; label: string }[];
  value: number | null;
  onChange: (id: number | null) => void;
  placeholder?: string;
  [attribute: string]: unknown;
}

/** A searchable choice from a list. Text that matches nothing is cleared on leaving the field. */
export function Picker({ options, value, onChange, placeholder, ...rest }: PickerProps) {
  const listId = useId();
  const chosen = options.find((o) => o.id === value)?.label ?? "";
  const [text, setText] = useState(chosen);
  useEffect(() => setText(chosen), [chosen]);
  return (
    <>
      <input
        {...rest}
        list={listId}
        autoComplete="off"
        placeholder={placeholder}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          const match = options.find((o) => o.label.toLowerCase() === e.target.value.trim().toLowerCase());
          if (match) onChange(match.id);
          else if (!e.target.value) onChange(null);
        }}
        onBlur={() => setText(chosen)}
      />
      <datalist id={listId}>{options.map((o) => <option key={o.id} value={o.label} />)}</datalist>
    </>
  );
}

export const Options = ({ labels }: { labels: Record<string | number, string> }) =>
  Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>);

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "empty";
  if (value === true) return "yes";
  if (value === false) return "no";
  if (Array.isArray(value)) return value.length ? value.join("\n") : "none";
  return String(value);
}

export function Changes({ changes }: { changes: AuditEvent["changes"] }) {
  const entries = Object.entries(changes);
  if (!entries.length) return null;
  return (
    <details>
      <summary>{entries.map(([key]) => fieldName(key)).join(", ")}</summary>
      <dl className="changes">
        {entries.map(([key, { from, to }]) => (
          <div key={key}>
            <dt>{fieldName(key)}</dt>
            {from !== null && <dd className="from"><span>Before</span>{show(from)}</dd>}
            <dd className="to"><span>{from !== null ? "After" : "Value"}</span>{show(to)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export const Timeline = ({ events }: { events: AuditEvent[] }) => (
  <ol className="timeline">
    {events.map((event) => (
      <li key={event.id}>
        <p><strong>{event.actor_label.replace(/ <.*>$/, "")}</strong> · {event.summary}</p>
        <time dateTime={event.created_at}>{dateTime(event.created_at)}</time>
        <Changes changes={event.changes} />
      </li>
    ))}
  </ol>
);
