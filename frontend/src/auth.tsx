import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, organizationId } from "./api";
import type { Account, Me } from "./types";

export function useSession() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => (await api<{ user: Account | null }>("auth/me")).user,
    staleTime: Infinity,
  });
}

/** For pages that are only shown when signed in: the person, with their roles in the current organization. */
export function useMe(): Me {
  const account = useSession().data!;
  const current = account.organizations.find((o) => o.id === organizationId);
  return {
    ...account,
    department: current?.department ?? null,
    is_admin: current?.is_admin ?? false,
    is_manager: current?.is_manager ?? false,
    is_cio: current?.is_cio ?? false,
  };
}

export function useSetMe() {
  const client = useQueryClient();
  return (me: Account | null) => {
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" }); // nothing carries over between people
    client.setQueryData(["me"], me);
  };
}
