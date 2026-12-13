import { HttpsError, type FunctionsErrorCode } from 'firebase-functions/v2/https';

/**
 * A failure whose message is safe to show to the caller. Anything that is not
 * an AppError is mapped to a generic `internal` error (details are never
 * forwarded because SDK messages can contain user data).
 */
export class AppError extends Error {
  constructor(
    readonly code: FunctionsErrorCode,
    readonly reason: string,
    message: string,
    readonly fields?: Record<string, string>,
  ) {
    super(message);
    this.name = 'AppError';
  }
}

export function toHttpsError(error: unknown): HttpsError {
  if (error instanceof HttpsError) return error;
  if (error instanceof AppError) {
    return new HttpsError(error.code, error.message, {
      reason: error.reason,
      ...(error.fields ? { fields: error.fields } : {}),
    });
  }
  return new HttpsError('internal', 'Something went wrong. Please try again.', {
    reason: 'internal',
  });
}

/** Non-secret classification of an arbitrary error for logging. */
export function describeForLog(error: unknown): string {
  if (error instanceof AppError) return `${error.code}/${error.reason}`;
  if (error instanceof HttpsError) return `${error.code}`;
  const code = (error as { code?: unknown } | null)?.code;
  if (typeof code === 'number') return `grpc/${code}`; // Firestore errors carry numeric gRPC codes
  return typeof code === 'string' ? code : (error as Error | null)?.name ?? 'unknown';
}
