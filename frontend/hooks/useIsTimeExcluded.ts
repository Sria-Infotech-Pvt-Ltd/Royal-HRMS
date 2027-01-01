import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";

/** Whether the person whose workspace is open is excluded from Time Management: no punches, leave or work from home for them.
 *  Presentation only; the server refuses those requests by itself. */
export function useIsTimeExcluded(): boolean {
  const { data } = useFetch<{ is_time_excluded?: boolean }>(API.employees.me);
  return data?.is_time_excluded === true;
}
