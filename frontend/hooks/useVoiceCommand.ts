"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { captureAndTranscribeViaSarvam } from "@/lib/voiceSttFallback";
import type { TtsLanguage } from "@/lib/voiceTts";
import { openSpeechSource } from "@/lib/voiceStream/speechSource";
import { createAutoListenScheduler, shouldAutoListenAfterSpeaking } from "@/lib/voiceAutoListen";
import { shouldAttemptHindiRecovery, shouldDeferForLowConfidence } from "@/lib/voiceHindiRecovery";
import { activeLockoutSeconds } from "@/lib/voiceLockout";
import { useVoiceLockout } from "./useVoiceLockout";
import type { VoiceCommandStatus } from "@/types/voice";
import {
  SILENCE_TIMEOUT_MS, CONVERSATION_AUTO_CLOSE_MS, IMMEDIATE_RESULT_AUTO_CLOSE_MS, AUTO_LISTEN_DELAY_MS,
  HISTORY_IDLE_CLEAR_MS, TTS_END_BUFFER_MS, VOICE_LANG, VOICE_LOCALE, CLOCK_INTENTS,
  GEOFENCE_REQUIRED_MESSAGE, TTS_CANCEL_SETTLE_MS, BARGE_IN_ENABLED, BARGE_IN_SAMPLE_INTERVAL_MS,
  BARGE_IN_ENERGY_THRESHOLD, BARGE_IN_CONSECUTIVE_SAMPLES,
} from "./useVoiceCommand.constants";
import {
  estimateReadingTimeMs, isAwaitingFaceProof, postVoiceParse, captureLocationOrErrorMessage,
  getSpeechRecognitionConstructor, applyFaceLockoutGuard,
} from "./useVoiceCommand.helpers";
import type {
  NormalisedError, VoiceResultStatus, VoiceHistoryEntry, VoiceConversationState,
} from "./useVoiceCommand.types";

export type { VoicePanelPhase, VoiceResultStatus, VoiceHistoryEntry, VoiceConversationState } from "./useVoiceCommand.types";

export function useVoiceCommand(isMuted: boolean, isAuthenticated: boolean) {
  const { showToast } = useToast();
  // Shared face lockout (same storage as the manual Punch In/Out button) - see useVoiceLockout.ts.
  const { lockoutSecondsRemaining, recordLockout } = useVoiceLockout();
  const [status, setStatus] = useState<VoiceCommandStatus>("idle");
  const [interimTranscript, setInterimTranscript] = useState("");
  const [conversation, setConversation] = useState<VoiceConversationState | null>(null);
  // Session-only log of completed exchanges, oldest first — kept across the
  // panel closing/reopening since this hook lives in the root layout and
  // never unmounts on navigation, but reset to a clean slate (not literally
  // forever) if the assistant hasn't been used in a while — see
  // HISTORY_IDLE_CLEAR_MS below.
  const [history, setHistory] = useState<VoiceHistoryEntry[]>([]);
  const historyIdRef = useRef(0);
  const lastActivityAtRef = useRef(0);

  const appendHistory = useCallback((transcript: string, message: string, resultStatus: VoiceResultStatus) => {
    const now = Date.now();
    historyIdRef.current += 1;
    const entry: VoiceHistoryEntry = { id: historyIdRef.current, transcript, message, resultStatus };
    setHistory(prev => {
      const isStale = prev.length > 0 && now - lastActivityAtRef.current > HISTORY_IDLE_CLEAR_MS;
      return isStale ? [entry] : [...prev, entry];
    });
    lastActivityAtRef.current = now;
  }, []);

  const clearHistory = useCallback(() => setHistory([]), []);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const transcriptRef = useRef({ final: "", interim: "" });
  // Lowest browser confidence seen across every FINAL recognition chunk of the current listening session. Undefined
  // until a chunk reports one (Chromium does not always) - undefined means "no signal", never "low confidence".
  // Reset at the start of each session; read in onend by shouldDeferForLowConfidence.
  const minConfidenceRef = useRef<number | undefined>(undefined);
  const silenceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const autoCloseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingStartTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Identifies the most recently spoken utterance — bumped by cancelSpeech()
  // (called at the top of every speak(), and directly whenever something
  // needs to stop TTS with no new utterance following, e.g. the mic being
  // opened). Every async step of a spoken reply (the /voice/speak/ fetch,
  // then playback) re-checks this before acting, so an utterance superseded
  // (or outright cancelled) while its network call was still in flight is
  // silently dropped instead of starting to play — and its dismissal-timing
  // onEnd callback fires at most once, for whichever utterance is actually
  // current when it settles.
  const utteranceTokenRef = useRef(0);
  // The <audio> element currently playing a spoken reply, if any — the one
  // thing cancelSpeech() needs to actually stop audible output. Replaces
  // this hook's old reliance on window.speechSynthesis.cancel() implicitly
  // stopping "whatever's playing"; there's no such single global for
  // network-fetched audio, so this hook has to track it itself.
  const currentAudioRef = useRef<HTMLAudioElement | null>(null);
  // See VoiceConversationState.faceProofTurn's own docstring.
  const faceProofTurnRef = useRef(0);

  // Engine-agnostic "is TTS currently speaking" — deliberately NOT read live
  // from the playback engine itself (window.speechSynthesis.speaking,
  // startListening's gate used to read that directly; now the network-
  // fetched <audio> element's own .paused/.ended, which this ref replaces
  // for the same reason) so the exact same gate/settle-delay logic survives
  // a future engine swap unchanged. Set true right as speak() starts
  // fetching the reply's audio (not once playback literally begins — the
  // network round trip is itself something startListening's gate needs to
  // interrupt), false the moment it ends, errors, or is explicitly
  // cancelled (see cancelSpeech below).
  const isTtsPlayingRef = useRef(false);
  // Barge-in VAD tap's own resources — separate from isTtsPlayingRef itself
  // (see stopVadTap/cancelSpeech: tearing down THIS tap must not always
  // imply TTS was cancelled, e.g. on a normal utterance end there's nothing
  // left to interrupt, but nothing needs cancelling either).
  const vadStreamRef = useRef<MediaStream | null>(null);
  const vadAudioCtxRef = useRef<AudioContext | null>(null);
  const vadIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const vadAboveThresholdCountRef = useRef(0);
  // TEMP DIAGNOSTIC (uncommitted) — every reading from the MOST RECENT VAD
  // tap, reset when a new tap starts (startVadTap), NOT cleared when a tap
  // stops (stopVadTap) — so the trace survives long enough to reach
  // submitTranscript below and get attached to the /voice/parse/ call that
  // follows a barge-in, letting calibration be read from the backend log
  // directly instead of depending on DevTools console access.
  const bargeInTraceRef = useRef<Array<{ rms: number; aboveThreshold: boolean }>>([]);
  // Ref indirection so handleBargeIn (needed early, by speak()/startVadTap)
  // can call startListening (declared much later in this component, after
  // submitTranscript/attemptSilentSpeechFallback) without a declaration-
  // order cycle — kept current via a plain assignment during render right
  // after startListening is defined below.
  const startListeningRef = useRef<(() => void) | null>(null);
  const [isListeningForInterruption, setIsListeningForInterruption] = useState(false);

  const isSupported = getSpeechRecognitionConstructor() !== null;
  // Same condition VoiceCommandButton used to compute locally — centralized
  // here because submitTranscript needs it too, to know whether the panel
  // will actually render or whether the toast fallback is the only thing
  // that'll be visible (see submitTranscript below).
  const isDisabled = !isAuthenticated || !isSupported;

  const clearSilenceTimer = useCallback(() => {
    if (silenceTimerRef.current) {
      clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
  }, []);

  // Restarts the 5s countdown — called once when listening starts and again
  // on every onresult update, so it only ever fires after genuine silence.
  const resetSilenceTimer = useCallback(() => {
    clearSilenceTimer();
    silenceTimerRef.current = setTimeout(() => {
      recognitionRef.current?.stop();
    }, SILENCE_TIMEOUT_MS);
  }, [clearSilenceTimer]);

  const clearAutoCloseTimer = useCallback(() => {
    if (autoCloseTimerRef.current) {
      clearTimeout(autoCloseTimerRef.current);
      autoCloseTimerRef.current = null;
    }
  }, []);

  const closeConversation = useCallback(() => {
    clearAutoCloseTimer();
    setConversation(null);
  }, [clearAutoCloseTimer]);

  const scheduleConversationAutoClose = useCallback(
    (delayMs: number) => {
      clearAutoCloseTimer();
      autoCloseTimerRef.current = setTimeout(() => {
        setConversation(null);
      }, delayMs);
    },
    [clearAutoCloseTimer]
  );

  // VC-3: the pending "reopen the mic" delay armed after a mid-conversation
  // question finishes playing — see AUTO_LISTEN_DELAY_MS and
  // shouldAutoListenAfterSpeaking's own call sites below. The race-prone
  // scheduling/staleness logic itself lives in lib/voiceAutoListen.ts (pure,
  // independently unit-tested); this hook only supplies what it alone
  // knows — the current utterance token, and how to actually start
  // listening. Built in an effect (below), not during render or inside a
  // useState/useMemo initializer — react-hooks/refs flags ANY closure that
  // reads a ref's .current constructed synchronously during render, even
  // one-time lazy-init patterns, so an effect (which by definition runs
  // after render/commit, never during it) is the correct place for this,
  // not a lint-rule workaround. Every call site below reads it via optional
  // chaining, so the one render before this effect runs is a harmless no-op
  // rather than a crash.
  const autoListenSchedulerRef = useRef<ReturnType<typeof createAutoListenScheduler> | null>(null);
  useEffect(() => {
    autoListenSchedulerRef.current = createAutoListenScheduler(
      () => utteranceTokenRef.current,
      () => startListeningRef.current?.(),
      AUTO_LISTEN_DELAY_MS,
    );
  }, []);

  // Tears down the VAD tap's OWN resources only — deliberately does not
  // touch isTtsPlayingRef. Called both when TTS ends normally (nothing left
  // to interrupt) and as part of cancelSpeech (something else is stopping
  // TTS anyway) — idempotent so either caller can call it freely.
  const stopVadTap = useCallback(() => {
    if (vadIntervalRef.current) {
      clearInterval(vadIntervalRef.current);
      vadIntervalRef.current = null;
    }
    if (vadAudioCtxRef.current) {
      void vadAudioCtxRef.current.close().catch(() => undefined);
      vadAudioCtxRef.current = null;
    }
    if (vadStreamRef.current) {
      vadStreamRef.current.getTracks().forEach((track) => track.stop());
      vadStreamRef.current = null;
    }
    vadAboveThresholdCountRef.current = 0;
    setIsListeningForInterruption(false);
  }, []);

  // Fired once VAD sees BARGE_IN_CONSECUTIVE_SAMPLES in a row above
  // threshold. Deliberately does NOT itself cancel TTS or apply a settle
  // delay — it tears down only this tap's own resources, then calls
  // startListening(), whose existing gate (below) is what actually checks
  // isTtsPlayingRef, cancels speech, and waits out TTS_CANCEL_SETTLE_MS
  // before opening the real capture mic. Reusing that gate verbatim is the
  // whole point: it's the exact same handoff-timing protection already
  // proven for a manual mic press during TTS playback, not a new, separately-
  // risked code path.
  const handleBargeIn = useCallback((token: number) => {
    // Stale tap — a newer utterance already superseded this one, or TTS
    // already ended normally before this fired. Nothing to interrupt.
    if (utteranceTokenRef.current !== token || !isTtsPlayingRef.current) return;
    stopVadTap();
    startListeningRef.current?.();
  }, [stopVadTap]);

  // Opens a mic stream purely to watch for barge-in while `token`'s
  // utterance plays — never used to capture the actual interrupting
  // command itself (that's startListening's job, via handleBargeIn above).
  // Fire-and-forget: speak() is synchronous and must not await mic
  // permission before starting TTS, so failure here (no permission, no
  // input device) just means barge-in isn't available for this utterance —
  // TTS still plays normally, same as before this feature existed.
  const startVadTap = useCallback((token: number) => {
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) return;
    const AudioContextCtor =
      typeof window !== "undefined"
        ? window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
        : undefined;
    if (!AudioContextCtor) return;

    navigator.mediaDevices
      .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      .then((stream) => {
        // The utterance this tap was opened for may already have ended (or
        // been superseded by a newer one) by the time permission resolves —
        // don't attach a tap to a response that's no longer playing.
        if (utteranceTokenRef.current !== token || !isTtsPlayingRef.current) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }

        const audioCtx = new AudioContextCtor();
        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 2048;
        source.connect(analyser); // tap only — never connect(audioCtx.destination)

        vadStreamRef.current = stream;
        vadAudioCtxRef.current = audioCtx;
        vadAboveThresholdCountRef.current = 0;
        bargeInTraceRef.current = []; // fresh trace for this tap — see its own declaration
        setIsListeningForInterruption(true);

        const buffer = new Float32Array(analyser.fftSize);
        vadIntervalRef.current = setInterval(() => {
          analyser.getFloatTimeDomainData(buffer);
          let sumSquares = 0;
          for (let i = 0; i < buffer.length; i++) sumSquares += buffer[i] * buffer[i];
          const rms = Math.sqrt(sumSquares / buffer.length);
          const aboveThreshold = rms >= BARGE_IN_ENERGY_THRESHOLD;

          // TEMP DIAGNOSTIC (uncommitted) — every reading while TTS plays,
          // to calibrate BARGE_IN_ENERGY_THRESHOLD/BARGE_IN_CONSECUTIVE_SAMPLES
          // against real speak-over-TTS attempts. Recorded here (read from
          // the backend log via submitTranscript's barge_in_debug attach
          // below) rather than relying only on the console.warn line, which
          // needs DevTools open on the tester's own machine to see.
          bargeInTraceRef.current.push({ rms, aboveThreshold });
          console.warn(
            "[barge-in-diag] rms=%s consecutive=%d threshold=%s",
            rms.toFixed(4), vadAboveThresholdCountRef.current, BARGE_IN_ENERGY_THRESHOLD
          );

          if (aboveThreshold) {
            vadAboveThresholdCountRef.current += 1;
          } else {
            vadAboveThresholdCountRef.current = 0;
          }

          if (vadAboveThresholdCountRef.current >= BARGE_IN_CONSECUTIVE_SAMPLES) {
            handleBargeIn(token);
          }
        }, BARGE_IN_SAMPLE_INTERVAL_MS);
      })
      .catch(() => {
        // No mic permission / no input device — barge-in unavailable for
        // this utterance; TTS just plays normally, same as always.
      });
  }, [handleBargeIn]);

  // Single, engine-swappable "stop whatever is speaking" entry point — every
  // TTS-cancel call site in this hook goes through this rather than reaching
  // into the playback engine directly, so a future TTS engine swap only
  // needs to change this one function's body. Bumps utteranceTokenRef so
  // ANY earlier utterance's still-in-flight /voice/speak/ fetch or scheduled
  // playback is recognized as stale and dropped when it resolves (see
  // speak() below) — network-fetched audio has no single global "cancel
  // whatever's playing" the way window.speechSynthesis.cancel() was, so this
  // hook has to track and stop it explicitly. Always tears down the VAD tap
  // too: if speech is being cancelled for any reason, there's nothing left
  // to guard against barging in on.
  const cancelSpeech = useCallback(() => {
    utteranceTokenRef.current += 1;
    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      URL.revokeObjectURL(currentAudioRef.current.src);
      currentAudioRef.current = null;
    }
    isTtsPlayingRef.current = false;
    stopVadTap();
    // VC-3: whatever this utterance was building toward (including a
    // scheduled auto-listen for its OWN onEnd, already fired or not) is
    // moot the instant something else cancels it — the token bump above
    // already makes the scheduler's own re-check a no-op if it fires
    // later, but cancelling outright here means a genuinely new response
    // that arrives WHILE the 1s wait is running (e.g. a typed command)
    // doesn't have to wait out a dead timer doing nothing.
    autoListenSchedulerRef.current?.cancel();
  }, [stopVadTap]);

  // Muting while a reply is still playing must stop it now, not just suppress the next one. useVoiceMutePreference
  // only knows the preference (not the <audio> element cancelSpeech() owns), so the interruption lives here.
  // Un-muting has nothing playing to resume.
  useEffect(() => {
    if (isMuted) cancelSpeech();
  }, [isMuted, cancelSpeech]);

  // Speaks the same message text shown in the panel/toast, via POST
  // /api/voice/speak/ (Sarvam Bulbul TTS, always voiced as "shubh"
  // server-side) in `language` — the response's own detected language
  // ("en"/"hi"), NOT VOICE_LOCALE (that constant only drives STT's
  // recognition.lang now — see its own comment). Cancels any utterance
  // already in progress first — a new response should always replace what's
  // currently playing, never queue behind it.
  //
  // onEnd, when given, fires once this utterance actually finishes playing,
  // fails to play, or the /voice/speak/ call itself fails — callers use it
  // to tie panel dismissal to real speech duration instead of a fixed timer,
  // and rely on it always eventually firing (never left hanging) so long as
  // this returns true. Returns whether playback was actually attempted;
  // false (muted or empty text — the only synchronous no-op cases) means
  // onEnd will never fire and the caller must fall back to its own
  // fixed-delay dismissal.
  const speak = useCallback(
    (text: string, language: TtsLanguage, onEnd?: () => void) => {
      if (isMuted || !text) return false;

      cancelSpeech(); // stop whatever was playing (and its VAD tap) first, bumping the token
      const token = utteranceTokenRef.current;
      isTtsPlayingRef.current = true;

      // Unconditional now (not gated on `onEnd` being passed) — every
      // utterance needs isTtsPlayingRef/the VAD tap cleared when it ends,
      // regardless of whether the caller also wanted an onEnd callback.
      const settle = () => {
        if (utteranceTokenRef.current === token) {
          isTtsPlayingRef.current = false;
          stopVadTap();
          onEnd?.();
        }
      };

      // openSpeechSource: the existing POST /voice/speak/ blob, or - with NEXT_PUBLIC_VOICE_STREAMING=1 - live chunks
      // that start playing at the first one (plan Phase 2D), falling back to the blob on any streaming failure.
      void openSpeechSource(text, language).then((source) => {
        // Superseded (or outright cancelled) while the network call was in
        // flight — cancelSpeech() already bumped the token for whatever
        // superseded this. Never start playing stale audio, and never call
        // settle() for it either: the utterance that superseded this one
        // owns dismissal timing now.
        if (utteranceTokenRef.current !== token) return;
        if (!source) {
          // fetchSpeechAudio already logged the distinguishing 422/429/503/
          // 504/502/network reason — settle() here is the "fall back to the
          // existing dismiss-timer behavior so nothing hangs" half of that
          // failure handling (see speakThenDismiss's own onEnd, which sizes
          // its delay off the DISPLAYED text's reading time, not a guess).
          // The text is already on screen; tell the user why nothing was spoken instead of failing silently.
          showToast("Voice response unavailable, showing text only", "error");
          settle();
          return;
        }

        try {
          const audio = new Audio(source.url);
          currentAudioRef.current = audio;
          const finish = () => {
            source.release();
            if (currentAudioRef.current === audio) currentAudioRef.current = null;
            settle();
          };
          audio.onended = finish;
          audio.onerror = finish;

          if (BARGE_IN_ENABLED) startVadTap(token);
          audio.play().catch((err) => {
            console.error("Voice speak: playback failed —", err);
            finish();
          });
        } catch (err) {
          // Belt-and-suspenders — Audio()/createObjectURL essentially never
          // throw, but this is a nice-to-have layered on top of the
          // panel/toast text that's already visible, same reasoning this
          // hook's old speechSynthesis try/catch gave: a synthesis/playback
          // failure must never propagate out as if the voice COMMAND itself
          // had failed, and must never leave the caller hanging without
          // settle() ever firing.
          console.error("Voice speak: could not start playback —", err);
          settle();
        }
      });

      return true;
    },
    [isMuted, cancelSpeech, stopVadTap, startVadTap, showToast]
  );

  // Speaks spokenText in `language`, then dismisses the panel — timed to the
  // utterance's real end (plus a floor sized to how long displayedText
  // actually takes to READ, not just how long spokenText takes to SAY) when
  // TTS actually plays (successfully or not — see speak()'s own settle()),
  // falling back to fixedDelayMs (with the same reading floor applied) only
  // when there's no audio attempt to wait for at all (muted or empty text).
  //
  // spokenText and displayedText are the same string for most intents, but
  // deliberately diverge for confidentiality-redacted ones (see
  // TTS_END_BUFFER_MS's own comment) — displayedText is always what the
  // panel actually shows, so it's always what dismiss timing must respect.
  const speakThenDismiss = useCallback(
    (spokenText: string, fixedDelayMs: number, displayedText: string, language: TtsLanguage) => {
      const readingFloorMs = estimateReadingTimeMs(displayedText);
      const isSpeaking = speak(
        spokenText, language, () => scheduleConversationAutoClose(Math.max(TTS_END_BUFFER_MS, readingFloorMs))
      );
      if (!isSpeaking) {
        scheduleConversationAutoClose(Math.max(fixedDelayMs, readingFloorMs));
      }
    },
    [speak, scheduleConversationAutoClose]
  );

  const submitTranscript = useCallback(
    async (
      transcript: string, sourceIsVoice: boolean = false,
      sttLanguageProbability?: number | null, sttUsedLanguageHint: boolean = false,
      sttDetectedLanguage?: "en" | "hi" | null
    ) => {
      setStatus("processing");
      clearAutoCloseTimer();

      // Stop any question still being read aloud before replacing what's on
      // screen. The voice-answer path (startListening's beginRecognition)
      // already cancels playback before it ever opens the mic, so by the
      // time recognition hands a transcript to this function nothing is
      // speaking. But this function is also called directly by the typed-
      // answer input, which has no such guard — without this, submitting an
      // answer while a long question is still playing blanks the panel's
      // text immediately while the old utterance keeps talking, audibly out
      // of sync with what's on screen.
      cancelSpeech();

      // Open the panel immediately with what was recognized, before the
      // response even comes back — same panel for every intent now, not
      // just conversational ones. Skipped only when the panel wouldn't
      // render anyway (see the isDisabled branches below, mirroring
      // VoiceCommandButton's `conversation && !isDisabled` render guard).
      if (!isDisabled) {
        setConversation({
          transcript, message: "", phase: "transcript",
          conversational: false, awaitingInput: false, resultStatus: null, awaitingFaceProof: false,
          faceProofTurn: faceProofTurnRef.current,
        });
      }

      // TEMP DIAGNOSTIC (uncommitted) — attach the just-completed VAD tap's
      // energy trace (see bargeInTraceRef) to this submission only when it
      // came from the mic (sourceIsVoice) and a trace actually exists (TTS
      // was genuinely playing beforehand) — read back from the backend log
      // apps/voice_commands/views.py logs it to, for calibration without
      // needing DevTools console access on the tester's machine. Cleared
      // immediately after building the payload so it can't leak onto a
      // later, unrelated submission.
      const bargeInDebugExtra =
        sourceIsVoice && bargeInTraceRef.current.length > 0
          ? { barge_in_debug: JSON.stringify(bargeInTraceRef.current) }
          : undefined;
      bargeInTraceRef.current = [];

      // Only set when this transcript came from captureAndTranscribeViaSarvam
      // (attemptSilentSpeechFallback's retry) — see VoiceParseExtra's own
      // comment on stt_language_probability.
      const firstCallExtra = {
        ...bargeInDebugExtra,
        ...(sttLanguageProbability != null ? { stt_language_probability: sttLanguageProbability } : {}),
        ...(sttUsedLanguageHint ? { stt_used_language_hint: true } : {}),
        ...(sttDetectedLanguage ? { stt_detected_language: sttDetectedLanguage } : {}),
      };

      try {
        let outcome = await postVoiceParse(
          transcript, VOICE_LANG,
          Object.keys(firstCallExtra).length > 0 ? firstCallExtra : undefined,
        );
        // What the result panel actually shows/acts on — starts as the raw
        // browser transcript, replaced below only if the Sarvam-STT retry
        // fires and comes back with something usable.
        let displayTranscript = transcript;

        // Voice never collects GPS up front (unlike the manual ClockWidget,
        // which only asks when mode is office) — so an office-mode clock_in/
        // clock_out with no coordinates yet hits this exact rejection on the
        // first attempt whenever the employee's branch requires geofencing.
        // Rather than making the user repeat the whole command, fetch the
        // location now and silently resubmit the identical transcript once.
        if (!outcome.success && CLOCK_INTENTS.has(outcome.intent) && outcome.message === GEOFENCE_REQUIRED_MESSAGE) {
          const located = await captureLocationOrErrorMessage();
          if ("errorMessage" in located) {
            outcome = { ...outcome, message: located.errorMessage };
          } else {
            outcome = await postVoiceParse(transcript, VOICE_LANG, located);
          }
        }

        // Hindi-STT retry: only for a transcript that actually came from the
        // mic (a typed answer is already exactly what the user meant — a
        // surprise mic capture "retrying" it would help nothing) and only on
        // a genuine, final no-match, meaning both the rule engine and the
        // sarvam-105b classification tier already declined it server-side
        // (see backend conversation.py's handle_transcript). The browser's
        // Web Speech API is unreliable for Hindi; this is the one silent
        // recovery attempt for "that transcript might have been garbled
        // Hindi, not just an unmatched English phrase" before showing the
        // normal failure. Exactly one retry — if Sarvam can't help either,
        // or the resubmitted transcript still no-matches, everything below
        // behaves exactly as if this retry had never been attempted.
        // One retry at most: the resubmission below is sent with no sourceIsVoice, so it can never trigger another.
        // shouldAttemptHindiRecovery covers a final no-match AND a mic-sourced "did you mean X?" question
        // (is_clarification) - nothing has executed in either case, so discarding the transcript is safe.
        if (shouldAttemptHindiRecovery(sourceIsVoice, outcome)) {
          const sarvamResult = await captureAndTranscribeViaSarvam();
          if (sarvamResult) {
            displayTranscript = sarvamResult.transcript;
            outcome = await postVoiceParse(sarvamResult.transcript, VOICE_LANG, {
              stt_language_probability: sarvamResult.languageProbability ?? undefined,
              ...(sarvamResult.wasLanguageHinted ? { stt_used_language_hint: true } : {}),
              ...(sarvamResult.detectedLanguage ? { stt_detected_language: sarvamResult.detectedLanguage } : {}),
            });
          }
        }

        // Decision A: remember a face lockout the server just reported (shared with the web punch button) and, if one is
        // active, never open the camera for a face-proof turn - answer with the countdown instead.
        recordLockout(outcome.result);
        outcome = applyFaceLockoutGuard(outcome, activeLockoutSeconds());

        const { message, speechMessage, conversational, awaitingInput, success: isSuccess } = outcome;
        // TTS confidentiality: sensitive intents (payslip figures, leave
        // balances/dates, another employee's leave type) supply a redacted
        // speechMessage — spoken instead of `message` regardless of the mute
        // toggle's state, so this is conservative by default rather than
        // only when the user already muted everything. The panel/toast below
        // always renders the full `message`, never spokenText.
        const spokenText = speechMessage ?? message;

        // Notify ClockWidget and dashboard consoles immediately on success —
        // don't wait for the WebSocket path which requires Daphne to be up.
        if (isSuccess && CLOCK_INTENTS.has(outcome.intent)) {
          window.dispatchEvent(new CustomEvent("attendance:updated"));
        }
        // Leave approvals: no direct dispatch — the backend pushes fresh counts
        // through the WebSocket (overview.py:push_leave_update) with the full
        // action_queue payload, so components update state directly from the WS
        // frame without an HTTP refetch.

        if (isDisabled) {
          // Panel can't render (e.g. the session expired mid-request) —
          // toast is the guaranteed-visible fallback for this edge case only.
          showToast(message, isSuccess ? "success" : "error");
          speak(spokenText, outcome.language);
        } else {
          const awaitingFaceProof = awaitingInput && isAwaitingFaceProof(outcome.result);
          if (awaitingFaceProof) faceProofTurnRef.current += 1;
          setConversation({
            transcript: displayTranscript, message, phase: "result", conversational, awaitingInput,
            resultStatus: isSuccess ? "success" : "error",
            awaitingFaceProof, faceProofTurn: faceProofTurnRef.current,
            proposal: outcome.proposal ?? null,
          });
          appendHistory(displayTranscript, message, isSuccess ? "success" : "error");
          if (awaitingInput) {
            // Still mid-dialogue — the question is spoken, but the panel
            // stays open waiting for the user's answer, no dismissal to time.
            // VC-3: a genuine voice-answer turn reopens the mic on its own
            // ~AUTO_LISTEN_DELAY_MS after the question actually finishes
            // playing — see shouldAutoListenAfterSpeaking (excludes the
            // face-proof camera turn) and lib/voiceAutoListen.ts. Token
            // captured fresh inside onEnd (not before speak() runs) since
            // that's the value settle() already validated as still current
            // the instant this callback fires.
            if (shouldAutoListenAfterSpeaking(awaitingInput, awaitingFaceProof)) {
              speak(spokenText, outcome.language, () => autoListenSchedulerRef.current?.schedule(utteranceTokenRef.current));
            } else {
              speak(spokenText, outcome.language);
            }
          } else {
            // Conversational flows get the slower fixed-delay fallback (used
            // only when muted or /voice/speak/ failed); a one-shot result's
            // fallback is faster. Either way, real speech takes priority over both.
            speakThenDismiss(
              spokenText, conversational ? CONVERSATION_AUTO_CLOSE_MS : IMMEDIATE_RESULT_AUTO_CLOSE_MS, message,
              outcome.language
            );
          }
        }
      } catch (err: unknown) {
        const e = err as NormalisedError;
        const message = e?.message ?? "Could not process the voice command. Please try again.";

        // A locally-constructed English string (the /voice/parse/ call itself
        // failed, so there's no backend `language` field to read) — spoken in
        // English, same as before this response ever had a language of its own.
        if (isDisabled) {
          showToast(message, "error");
          speak(message, "en");
        } else {
          setConversation({
            transcript, message, phase: "result",
            conversational: false, awaitingInput: false, resultStatus: "error", awaitingFaceProof: false,
            faceProofTurn: faceProofTurnRef.current,
          });
          appendHistory(transcript, message, "error");
          speakThenDismiss(message, IMMEDIATE_RESULT_AUTO_CLOSE_MS, message, "en");
        }
      } finally {
        setStatus("idle");
        setInterimTranscript("");
      }
    },
    [showToast, clearAutoCloseTimer, speak, speakThenDismiss, isDisabled, cancelSpeech, appendHistory, recordLockout]
  );

  // Browser SpeechRecognition is locked to VOICE_LOCALE ("en-US") — genuine
  // non-English speech (Hindi included) often isn't garbled-transcribed into
  // SOME (wrong) English text the way a near-miss English phrase would be;
  // Chrome commonly recognizes it as no speech at all and fires a "no-speech"
  // error, or ends with an empty final transcript, before submitTranscript is
  // ever called. submitTranscript's own Sarvam-STT retry (the NO_MATCH_INTENT
  // branch above) can only fire on a transcript that actually round-tripped
  // through /voice/parse/ — it never gets a chance if nothing was ever
  // submitted. This is the fallback for THAT case: browser recognition came
  // back with literally nothing usable, so try Sarvam Saaras directly rather
  // than silently giving up. sourceIsVoice=false on the resubmit — this
  // already used the one Sarvam attempt; a no_match on its result shouldn't
  // chain into opening the mic a third time.
  const attemptSilentSpeechFallback = useCallback(async () => {
    setStatus("processing");
    showToast("Didn't catch that — trying once more…", "success");
    const sarvamResult = await captureAndTranscribeViaSarvam();
    if (sarvamResult) {
      await submitTranscript(
        sarvamResult.transcript, false, sarvamResult.languageProbability, sarvamResult.wasLanguageHinted,
        sarvamResult.detectedLanguage
      );
    } else {
      showToast("Voice recognition error. Please try again.", "error");
      setStatus("idle");
      setInterimTranscript("");
    }
  }, [showToast, submitTranscript]);

  // Low browser confidence on a mic transcript: ask Sarvam Hindi STT BEFORE the first parse, so a confident-looking but
  // wrong transcript cannot dispatch a stateful action (punch in/out, a leave cancellation) first. Runs once per
  // listening session. A usable Sarvam transcript is submitted as typed-like input (no further recovery); if Sarvam
  // returns nothing, the ORIGINAL transcript is submitted - also without recovery, since the Sarvam attempt was
  // already spent - so this can never loop or reopen the mic a second time.
  const attemptHindiRecoveryThenSubmit = useCallback(async (originalTranscript: string) => {
    setStatus("processing");
    const sarvamResult = await captureAndTranscribeViaSarvam();
    if (sarvamResult) {
      await submitTranscript(
        sarvamResult.transcript, false, sarvamResult.languageProbability, sarvamResult.wasLanguageHinted,
        sarvamResult.detectedLanguage
      );
    } else {
      await submitTranscript(originalTranscript, false);
    }
  }, [submitTranscript]);

  // Second+ turn of the clock_in/clock_out facial-proof dialogue —
  // VoiceCommandButton calls this once FaceVerificationModal produces a
  // captured descriptor, resubmitting the SAME original transcript
  // (conversation.transcript) with it attached, exactly like the geofence
  // retry above resubmits it with coordinates. Never called unless
  // conversation.awaitingFaceProof is already true, so `conversation` is
  // always non-null in practice; the guard is defensive only.
  const submitFaceProof = useCallback(
    async (embedding: number[], livenessScore: number, captureSessionId: string) => {
      if (!conversation) return;
      const transcript = conversation.transcript;
      setStatus("processing");
      clearAutoCloseTimer();

      try {
        const rawOutcome = await postVoiceParse(transcript, VOICE_LANG, {
          face_embedding: embedding, liveness_passed: true,
          liveness_score: livenessScore, capture_session_id: captureSessionId,
        });
        // A blocked answer (attempt cap) carries { blocked, retry_after_seconds }: record it so the countdown shows and
        // the next face-proof turn skips the camera until it expires. Same guard as submitTranscript.
        recordLockout(rawOutcome.result);
        const outcome = applyFaceLockoutGuard(rawOutcome, activeLockoutSeconds());
        const { message, speechMessage, conversational, awaitingInput, success: isSuccess } = outcome;
        const spokenText = speechMessage ?? message;

        if (isSuccess && CLOCK_INTENTS.has(outcome.intent)) {
          window.dispatchEvent(new CustomEvent("attendance:updated"));
        }

        const awaitingFaceProof = awaitingInput && isAwaitingFaceProof(outcome.result);
        if (awaitingFaceProof) faceProofTurnRef.current += 1;
        setConversation({
          transcript, message, phase: "result", conversational, awaitingInput,
          resultStatus: isSuccess ? "success" : "error",
          awaitingFaceProof, faceProofTurn: faceProofTurnRef.current,
        });
        appendHistory(transcript, message, isSuccess ? "success" : "error");
        if (awaitingInput) {
          // VC-3: same rule as submitTranscript's own awaitingInput branch —
          // a face-proof retry turn still expects a captured descriptor, not
          // speech, so it never auto-listens; any other voice-answer turn does.
          if (shouldAutoListenAfterSpeaking(awaitingInput, awaitingFaceProof)) {
            speak(spokenText, outcome.language, () => autoListenSchedulerRef.current?.schedule(utteranceTokenRef.current));
          } else {
            speak(spokenText, outcome.language);
          }
        } else {
          speakThenDismiss(
            spokenText, conversational ? CONVERSATION_AUTO_CLOSE_MS : IMMEDIATE_RESULT_AUTO_CLOSE_MS, message,
            outcome.language
          );
        }
      } catch (err: unknown) {
        const e = err as NormalisedError;
        const message = e?.message ?? "Could not verify your face. Please try again.";
        setConversation({
          transcript, message, phase: "result",
          conversational: false, awaitingInput: false, resultStatus: "error", awaitingFaceProof: false,
          faceProofTurn: faceProofTurnRef.current,
        });
        appendHistory(transcript, message, "error");
        // Locally-constructed English string (the /voice/parse/ call itself
        // failed) — same reasoning as submitTranscript's own catch block.
        speakThenDismiss(message, IMMEDIATE_RESULT_AUTO_CLOSE_MS, message, "en");
      } finally {
        setStatus("idle");
      }
    },
    [conversation, clearAutoCloseTimer, speak, speakThenDismiss, appendHistory, recordLockout]
  );

  const clearPendingStartTimer = useCallback(() => {
    if (pendingStartTimerRef.current) {
      clearTimeout(pendingStartTimerRef.current);
      pendingStartTimerRef.current = null;
    }
  }, []);

  const startListening = useCallback(() => {
    if (recognitionRef.current || pendingStartTimerRef.current) return; // already listening / about to

    // VC-3: whatever called this — a manual click, or this hook's own
    // auto-listen scheduler — is the thing acting on "start listening now",
    // so any OTHER still-pending auto-listen intent is superseded. Without
    // this, a manual click here wouldn't double-start (the guard above
    // already prevents that), but the earlier scheduled auto-listen would
    // still be sitting there and could fire LATER, after this manual
    // session has already run its own course — spuriously reopening the
    // mic a second time for a turn the user already answered.
    autoListenSchedulerRef.current?.cancel();

    const Recognition = getSpeechRecognitionConstructor();
    if (!Recognition) {
      showToast("Voice commands aren't supported in this browser. Try Chrome or Edge.", "error");
      return;
    }

    const beginRecognition = () => {
      pendingStartTimerRef.current = null;

      const recognition = new Recognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = VOICE_LOCALE;

      transcriptRef.current = { final: "", interim: "" };
      minConfidenceRef.current = undefined;
      setInterimTranscript("");

      recognition.onresult = (event) => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const alternative = event.results[i][0];
          const piece = alternative.transcript;
          if (event.results[i].isFinal) {
            transcriptRef.current.final += piece;
            if (typeof alternative.confidence === "number") {
              minConfidenceRef.current =
                minConfidenceRef.current === undefined
                  ? alternative.confidence
                  : Math.min(minConfidenceRef.current, alternative.confidence);
            }
          } else {
            interim += piece;
          }
        }
        transcriptRef.current.interim = interim;
        setInterimTranscript((transcriptRef.current.final + interim).trim());
        resetSilenceTimer(); // new speech detected — push the auto-stop back out
      };

      recognition.onerror = (event) => {
        clearSilenceTimer();
        recognitionRef.current = null;
        if (event.error === "no-speech") {
          // Browser detected literally no en-US-recognizable speech — the
          // common case for genuine non-English audio (see
          // attemptSilentSpeechFallback's own comment). "aborted" (below)
          // stays a silent no-op: that's the user's own deliberate stop, not
          // a failed recognition worth retrying.
          void attemptSilentSpeechFallback();
          return;
        }
        if (event.error === "aborted") {
          setStatus("idle");
          setInterimTranscript("");
          return;
        }
        showToast("Voice recognition error. Please try again.", "error");
        setStatus("idle");
        setInterimTranscript("");
      };

      recognition.onend = () => {
        clearSilenceTimer();
        recognitionRef.current = null;
        const transcript = (transcriptRef.current.final || transcriptRef.current.interim).trim();
        if (transcript) {
          // Checked BEFORE the first dispatch - see shouldDeferForLowConfidence's docstring.
          if (shouldDeferForLowConfidence(minConfidenceRef.current)) {
            void attemptHindiRecoveryThenSubmit(transcript);
          } else {
            // sourceIsVoice=true - this transcript came from the mic, so a final no-match or a "did you mean" question
            // is eligible for the single Sarvam-STT retry (see submitTranscript's own comment on that branch).
            submitTranscript(transcript, true);
          }
        } else {
          // Recognition ended (e.g. the silence timeout fired) with nothing
          // usable ever recognized — same non-English-speech case onerror's
          // "no-speech" branch handles, just surfacing through onend instead
          // of onerror depending on the browser.
          void attemptSilentSpeechFallback();
        }
      };

      recognitionRef.current = recognition;
      recognition.start();
      setStatus("listening");
      resetSilenceTimer(); // start the countdown even if the user says nothing at all
    };

    // Stop any confirmation still playing before opening the mic — otherwise
    // recognition would pick up the assistant's own voice as input. Only
    // defer the actual recognition.start() when something was genuinely
    // speaking: canceling an in-progress utterance and starting
    // SpeechRecognition in the exact same tick can leave the recognition
    // session reporting "started" (this hook's status flips to "listening",
    // same as a real start) while never actually capturing audio, because
    // the interrupted TTS output hasn't released the input pipeline yet.
    // Nothing to defer in the common case (user waits for the question to
    // finish before answering), so this stays a same-tick start then.
    //
    // Checked via isTtsPlayingRef, not window.speechSynthesis directly, so
    // this exact gate also protects the barge-in handoff (handleBargeIn
    // calls startListening() while isTtsPlayingRef is still true) — same
    // settle-delay protection, same code path, not a second one to keep in
    // sync.
    if (isTtsPlayingRef.current) {
      cancelSpeech();
      pendingStartTimerRef.current = setTimeout(beginRecognition, TTS_CANCEL_SETTLE_MS);
    } else {
      beginRecognition();
    }
  }, [
    showToast, submitTranscript, attemptSilentSpeechFallback, attemptHindiRecoveryThenSubmit,
    resetSilenceTimer, clearSilenceTimer, cancelSpeech,
  ]);

  // Breaks the declaration-order cycle noted at startListeningRef's own
  // declaration above. A ref write belongs in an effect, not render body
  // (React: refs must not be read/written during render) — the one-render
  // lag this implies is harmless here, since handleBargeIn only ever reads
  // this ref later, from an async interval callback, never synchronously
  // during the render that just defined startListening.
  useEffect(() => {
    startListeningRef.current = startListening;
  }, [startListening]);

  const stopListening = useCallback(() => {
    // Cancels a still-pending deferred start (see startListening) as well as
    // an already-active recognition — either way, the user asked to stop.
    clearPendingStartTimer();
    recognitionRef.current?.stop();
  }, [clearPendingStartTimer]);

  // Abort any in-flight recognition, pending timers, and playing confirmation
  // on unmount (e.g. navigating away mid-listen).
  useEffect(() => {
    return () => {
      recognitionRef.current?.abort();
      clearSilenceTimer();
      clearAutoCloseTimer();
      clearPendingStartTimer();
      cancelSpeech();
    };
  }, [clearSilenceTimer, clearAutoCloseTimer, clearPendingStartTimer, cancelSpeech]);

  return {
    status,
    interimTranscript,
    isSupported,
    isDisabled,
    startListening,
    stopListening,
    submitTranscript,
    submitFaceProof,
    conversation,
    closeConversation,
    // Visible "listening for interruption" indicator — true only while a
    // VAD tap is actually open (i.e. TTS is speaking AND mic permission for
    // the tap succeeded). Per plan: the mic being live during every spoken
    // response must be visible to the user, not silent.
    isListeningForInterruption,
    // Session-only chat transcript — see VoiceHistoryEntry.
    history,
    clearHistory,
    // Whole seconds left on the shared face lockout (0 = none) - the panel shows the countdown while > 0.
    lockoutSecondsRemaining,
  };
}
