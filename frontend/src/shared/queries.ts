import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Role } from "./api";
export type PageData<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};
export function usePrivateData<T>(
  role: Role,
  path: string,
  enabled = true,
  allPages = false,
) {
  const qc = useQueryClient();
  const [denied, setDenied] = useState<Error | null>(null);
  const query = useQuery({
    queryKey: [role, path, allPages ? "all" : "single"],
    enabled: enabled && !denied,
    refetchInterval: 30000,
    queryFn: async ({ signal }) => {
      const data = await api<T>(path, { signal });
      if (!allPages) return data;
      if (Array.isArray(data)) return data;
      const first = data as PageData<unknown>;
      if (!Array.isArray(first.results))
        throw new Error("Не удалось загрузить список.");
      const rows = [...first.results];
      let next = first.next;
      const seen = new Set<string>();
      const original = new URL("/api/v1/" + path, window.location.origin);
      while (next) {
        const url = new URL(next, window.location.origin);
        if (
          url.origin !== original.origin ||
          url.pathname !== original.pathname ||
          seen.has(url.href)
        )
          throw new Error("Не удалось загрузить список. Повторите попытку.");
        seen.add(url.href);
        const page = await api<PageData<unknown>>(
          url.pathname.slice("/api/v1/".length) + url.search,
          { signal },
        );
        if (!Array.isArray(page.results))
          throw new Error("Не удалось загрузить список.");
        rows.push(...page.results);
        next = page.next;
      }
      return rows as T;
    },
  });
  useEffect(() => {
    if (
      query.error instanceof ApiError &&
      [401, 403, 404].includes(query.error.status)
    ) {
      setDenied(query.error);
      void qc.cancelQueries();
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      void qc.invalidateQueries({ queryKey: ["session"] });
    }
  }, [query.error, qc]);
  useEffect(() => setDenied(null), [path]);
  useEffect(() => {
    if (!enabled)
      qc.removeQueries({
        queryKey: [role, path, allPages ? "all" : "single"],
        exact: true,
      });
  }, [enabled, role, path, allPages, qc]);
  return {
    ...query,
    error: denied ?? query.error,
    isPending: denied ? false : query.isPending,
    data: !enabled || denied ? undefined : query.data,
    refetch: () => {
      setDenied(null);
      return query.refetch();
    },
  };
}
