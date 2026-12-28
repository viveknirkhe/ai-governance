import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import type { Me } from "./types";

export function useSession() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => (await api<{ user: Me | null }>("auth/me")).user,
    staleTime: Infinity,
  });
}

/** For pages that are only shown when signed in. */
export function useMe(): Me {
  return useSession().data!;
}

export function useSetMe() {
  const client = useQueryClient();
  return (me: Me | null) => {
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" }); // nothing carries over between people
    client.setQueryData(["me"], me);
  };
}
