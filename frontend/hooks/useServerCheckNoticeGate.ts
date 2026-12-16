"use client";

// Opens and closes the punch camera with the face verification window, and - only when the server face check is on
// and this person has not yet agreed to the updated (v3) notice - shows that notice FIRST (lib/faceApi/
// serverCheckNotice.ts). Agree or "Not now", the punch then carries on at once: no request is waited for. With the
// server check off this is exactly "open the camera when the window opens, release it when it closes".
import { useCallback, useEffect, useState } from "react";
import { agreeToServerCheckNotice, needsServerCheckNotice } from "@/lib/faceApi/serverCheckNotice";

interface ServerCheckNoticeGate {
  isNoticeShown: boolean;
  agree: () => void;
  notNow: () => void;
}

export function useServerCheckNoticeGate(isOpen: boolean, start: () => void, stop: () => void): ServerCheckNoticeGate {
  const [isNoticeShown, setIsNoticeShown] = useState(false);

  useEffect(() => {
    // Closed from OUTSIDE too (e.g. the geofence check running alongside the camera refused the punch): release the
    // camera and void any start() still waiting for the permission prompt or the models - stop() is idempotent.
    if (isOpen && needsServerCheckNotice()) {
      setIsNoticeShown(true);
      return;
    }
    setIsNoticeShown(false);
    if (isOpen) start();
    else stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- start()/stop() are stable; only isOpen should re-trigger this
  }, [isOpen]);

  const continueToCamera = useCallback((isAgreed: boolean) => {
    if (isAgreed) agreeToServerCheckNotice();   // the face picture is sent from this punch on
    setIsNoticeShown(false);
    start();
  }, [start]);

  const agree = useCallback(() => continueToCamera(true), [continueToCamera]);
  const notNow = useCallback(() => continueToCamera(false), [continueToCamera]);
  return { isNoticeShown, agree, notNow };
}
