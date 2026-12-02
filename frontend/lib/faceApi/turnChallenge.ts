// Asks the server which way this capture session's head turn must go (backend services_face_challenge). If the server
// cannot be reached, a locally random direction is used so the person can still try; a server that enforces
// challenges will then refuse that punch, and the employee simply tries again.
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import type { TurnDirection } from "@/lib/faceApi/liveness";

export interface TurnChallenge {
  direction: TurnDirection;
  fromServer: boolean;
}

export function randomDirection(random: () => number = secureRandom): TurnDirection {
  return random() < 0.5 ? "left" : "right";
}

function secureRandom(): number {
  if (typeof crypto !== "undefined" && "getRandomValues" in crypto) {
    const value = new Uint32Array(1);
    crypto.getRandomValues(value);
    return value[0] / 2 ** 32;
  }
  return Math.random();
}

function isDirection(value: unknown): value is TurnDirection {
  return value === "left" || value === "right";
}

export async function requestTurnChallenge(captureSessionId: string): Promise<TurnChallenge> {
  try {
    const res = await clientApi.post(API.attendance.faceChallenge, { capture_session_id: captureSessionId });
    const direction = (res.data as { data?: { direction?: unknown } })?.data?.direction;
    if (isDirection(direction)) return { direction, fromServer: true };
  } catch {
    // fall through to a local direction - see the header comment
  }
  return { direction: randomDirection(), fromServer: false };
}

/** The on-screen instruction for a directed turn. */
export function turnInstruction(direction: TurnDirection): string {
  return direction === "left"
    ? "Slowly turn your head to your LEFT, then back"
    : "Slowly turn your head to your RIGHT, then back";
}

export function wrongWayHint(direction: TurnDirection): string {
  return direction === "left" ? "Other way - turn to your LEFT" : "Other way - turn to your RIGHT";
}
