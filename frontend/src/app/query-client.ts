import { QueryClient } from "@tanstack/react-query";
export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        refetchOnWindowFocus: true,
        gcTime: 0,
        staleTime: 0,
      },
      mutations: { retry: false, networkMode: "always" },
    },
  });
}
