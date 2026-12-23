"use client";

// A short message to a colleague whose birthday is coming up. Sent as an in-app notification (blank = a friendly default).

import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import type { BirthdayWishTarget } from "@/lib/workforceDashboard";

const MAX_LENGTH = 300;

interface Props {
  target: BirthdayWishTarget;
  isSending: boolean;
  onSend: (message: string) => void;
  onClose: () => void;
}

export default function BirthdayWishModal({ target, isSending, onSend, onClose }: Props) {
  const t = useT();
  const [message, setMessage] = useState("");

  return (
    <Modal
      title={t("Send your wishes")}
      onClose={onClose}
      closeDisabled={isSending}
      maxWidth={440}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={isSending}>{t("Cancel")}</button>
          <button type="button" className="btn btn-primary" onClick={() => onSend(message)} disabled={isSending}>
            {isSending ? t("Sending…") : t("Send")}
          </button>
        </>
      }
    >
      <p style={{ margin: "0 0 12px", fontWeight: 600 }}>{t("{name}'s birthday", { name: target.name })}</p>
      <label htmlFor="birthday-wish-message" className="sr-only">{t("Message")}</label>
      <textarea
        id="birthday-wish-message" className="field-input" rows={4} maxLength={MAX_LENGTH} value={message}
        placeholder={`🎂 ${t("Message")}`} onChange={event => setMessage(event.target.value)}
      />
      <div style={{ marginTop: 4, fontSize: 11, color: "var(--on-variant)", textAlign: "right" }}>{message.length}/{MAX_LENGTH}</div>
    </Modal>
  );
}
