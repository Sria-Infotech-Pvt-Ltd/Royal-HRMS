interface SeatState { holder: string | null; is_seat_kept?: boolean }

/** Nobody is shown in this seat and it can be given to somebody. A seat whose holder's account is disabled also looks vacant, but it is
 * kept for them: the server refuses to give it away (backend services_org_chart_holders.py). */
export const isSeatFree = (seat: SeatState): boolean => !seat.holder && !seat.is_seat_kept;
