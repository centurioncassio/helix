import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { useUser } from "../state";
import { makeApi, type Api } from "./client";

export function useApi(): Api {
  const { user } = useUser();
  return useMemo(() => makeApi(user.id), [user.id]);
}

const keys = {
  summary: ["summary"],
  exceptions: ["exceptions"],
  payables: ["payables"],
} as const;

// The reads do not depend on who is logged in, so a user switch keeps the cache.
const anonymous = makeApi("");

export const useSummary = () =>
  useQuery({ queryKey: keys.summary, queryFn: anonymous.summary });
export const useExceptions = () =>
  useQuery({ queryKey: keys.exceptions, queryFn: anonymous.exceptions });
export const usePayables = () =>
  useQuery({ queryKey: keys.payables, queryFn: () => anonymous.payables() });

/** A write refreshes every list it can touch; the screen keeps showing the old data meanwhile. */
export function useRefreshAll(): () => Promise<void> {
  const client = useQueryClient();
  return async () => {
    await Promise.all(Object.values(keys).map((queryKey) => client.invalidateQueries({ queryKey })));
  };
}
