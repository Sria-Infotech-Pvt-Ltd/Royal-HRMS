import { useEffect, useRef } from "react";

/**
 * Quick refetches for the first two minutes, slower ones after that: a branch's payslip emails go out one after another,
 * a couple of seconds each, so a large branch takes several minutes.
 */
export const BUSY_REFETCH_FAST_MS = 5_000;
export const BUSY_REFETCH_FAST_ROUNDS = 24;
export const BUSY_REFETCH_SLOW_MS = 20_000;

/**
 * Refetch while the server reports work still running in the background (payslip emails going out), so its outcome shows
 * without a reload: every 5 s at first, every 20 s after two minutes. Stops once `isBusy` turns false, and on unmount.
 */
export function useRefetchWhileBusy(isBusy: boolean, refetch: () => void): void {
  // The latest refetch, without restarting the schedule whenever its identity changes.
  const latestRefetch = useRef(refetch);
  useEffect(() => { latestRefetch.current = refetch; }, [refetch]);

  useEffect(() => {
    if (!isBusy) return;
    let rounds = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const scheduleNext = () => {
      const delay = rounds < BUSY_REFETCH_FAST_ROUNDS ? BUSY_REFETCH_FAST_MS : BUSY_REFETCH_SLOW_MS;
      timer = setTimeout(() => {
        rounds += 1;
        latestRefetch.current();
        scheduleNext();
      }, delay);
    };
    scheduleNext();
    return () => clearTimeout(timer);
  }, [isBusy]);
}
