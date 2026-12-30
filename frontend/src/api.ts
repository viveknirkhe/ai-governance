export class ApiError extends Error {
  status: number;
  fields: Record<string, unknown>;

  constructor(status: number, message: string, fields: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.fields = fields;
  }
}

/** The first readable message for a field, however deeply it is nested. */
export function fieldError(error: unknown, field: string): string | undefined {
  if (!(error instanceof ApiError)) return undefined;
  const dig = (value: unknown): string | undefined => {
    if (typeof value === "string") return value;
    if (value && typeof value === "object") {
      for (const inner of Object.values(value)) {
        const found = dig(inner);
        if (found) return found;
      }
    }
    return undefined;
  };
  return dig(error.fields[field]);
}

const cookie = (name: string) =>
  document.cookie
    .split("; ")
    .find((c) => c.startsWith(`${name}=`))
    ?.slice(name.length + 1) ?? "";

/**
 * The organization being worked in, from the address: /o/3/proposals. Changing it reloads the page,
 * so nothing cached for one organization is ever shown in another, and each tab keeps its own.
 */
export const organizationId = Number(window.location.pathname.match(/^\/o\/(\d+)(\/|$)/)?.[1]) || null;

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method,
      headers: {
        Accept: "application/json",
        ...(organizationId !== null && { "X-Organization": String(organizationId) }),
        ...(method !== "GET" && { "Content-Type": "application/json", "X-CSRFToken": cookie("csrftoken") }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      response.status,
      data?.detail ?? "Something went wrong on the server. Try again in a moment.",
      data?.fields,
    );
  }
  return data as T;
}
