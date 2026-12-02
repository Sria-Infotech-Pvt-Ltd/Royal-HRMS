"use client";

// The email + password form of the sign-in page. It owns the field values; validation, the request and the redirect stay in the page,
// which receives the values through onSubmit.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { ArrowRightIcon, LockIcon, MailIcon } from "@/components/auth/LoginIcons";

export interface LoginFormValues {
  email: string;
  password: string;
  rememberMe: boolean;
}

interface LoginFormProps {
  isLoading: boolean;
  onSubmit: (values: LoginFormValues) => void;
  onFieldFocus: () => void;
  onForgotPassword: () => void;
}

export default function LoginForm({ isLoading, onSubmit, onFieldFocus, onForgotPassword }: LoginFormProps) {
  const t = useT();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Off by default (as in the design): a shared or kiosk computer is signed out when the browser closes unless the person opts in.
  const [rememberMe, setRememberMe] = useState(false);
  const [isPasswordShown, setIsPasswordShown] = useState(false);

  function handleSubmit(event: React.SyntheticEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit({ email, password, rememberMe });
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <div className="login-field">
        {/* The design shows the placeholder only; the label stays for screen readers and autofill. */}
        <label htmlFor="login-email" className="login-label sr-only">{t("Work email address")}</label>
        <div className="login-input-icon-wrap">
          <MailIcon className="login-field-icon" />
          <input
            id="login-email"
            type="email"
            className="login-input login-input-lead"
            placeholder={t("Work email")}
            value={email}
            onChange={event => setEmail(event.target.value)}
            onFocus={onFieldFocus}
            required
            autoComplete="email"
            suppressHydrationWarning
          />
        </div>
      </div>

      <div className="login-field">
        <label htmlFor="login-password" className="login-label sr-only">{t("Password")}</label>
        <div className="login-input-icon-wrap login-pwd-wrap">
          <LockIcon className="login-field-icon" />
          <input
            id="login-password"
            type={isPasswordShown ? "text" : "password"}
            className="login-input login-input-lead login-input-pwd"
            placeholder={t("Password")}
            value={password}
            onChange={event => setPassword(event.target.value)}
            onFocus={onFieldFocus}
            required
            autoComplete="current-password"
            suppressHydrationWarning
          />
          <button
            type="button"
            aria-pressed={isPasswordShown}
            aria-label={isPasswordShown ? t("Hide password") : t("Show password")}
            className="login-pwd-toggle"
            onClick={() => setIsPasswordShown(shown => !shown)}
            suppressHydrationWarning
          >
            <i className={isPasswordShown ? "ti ti-eye-off" : "ti ti-eye"} aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="login-options-row">
        <label className="login-remember">
          <input type="checkbox" checked={rememberMe} onChange={event => setRememberMe(event.target.checked)} suppressHydrationWarning />
          {t("Remember me")}
        </label>
        <button type="button" className="login-forgot-btn" onClick={onForgotPassword} suppressHydrationWarning>
          {t("Forgot password?")}
        </button>
      </div>

      <button type="submit" className="login-submit-btn" disabled={isLoading} suppressHydrationWarning>
        {isLoading && <span className="login-spinner" />}
        {isLoading ? t("Signing in…") : t("Login")}
        {!isLoading && <ArrowRightIcon className="login-submit-arrow" />}
      </button>
    </form>
  );
}
