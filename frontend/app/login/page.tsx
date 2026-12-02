"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import clientApi, { resetSessionExpired } from "@/lib/clientApi";
import { saveAuth } from "@/lib/auth";
import type { UserInfo } from "@/lib/auth";
import ForgotPasswordForm from "@/components/auth/ForgotPasswordForm";
import LoginLanguageSwitch from "@/components/auth/LoginLanguageSwitch";
import LoginHero from "@/components/auth/LoginHero";
import LoginBrandLockup from "@/components/auth/LoginBrandLockup";
import LoginForm from "@/components/auth/LoginForm";
import type { LoginFormValues } from "@/components/auth/LoginForm";
import LoginHelpLine from "@/components/auth/LoginHelpLine";
import LoginAppBadges from "@/components/auth/LoginAppBadges";
import LoginLegalNote from "@/components/auth/LoginLegalNote";
import { API } from "@/lib/api/endpoints";
import { useT } from "@/hooks/useI18n";
import { useLoginBranding } from "@/hooks/useLoginBranding";

interface LoginApiResponse {
  status: string;
  message: string;
  data: {
    user: {
      id: string;
      email: string;
      full_name: string;
      designation: string;
      branch: string;
      permissions: string[];
      must_change_password: boolean;
      onboarding_status: string;
      requires_self_service_onboarding: boolean;
      assessment_status: string;
      can_manage_team: boolean;
      can_manage_branch: boolean;
      is_superuser: boolean;
    };
  };
}

export default function LoginPage() {
  const t = useT();
  const router = useRouter();
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [showForgot, setShowForgot] = useState(false);
  const [forgotSent, setForgotSent] = useState(false);
  const { brandName, portalName, brandLogo, supportEmail, itSupportEmail } = useLoginBranding();

  async function handleSubmit({ email, password, rememberMe }: LoginFormValues) {
    if (!email.trim()) { setError(t("Please enter your email address.")); return; }
    if (!password) { setError(t("Please enter your password.")); return; }
    setIsLoading(true);
    setError("");
    try {
      const { data } = await clientApi.post<LoginApiResponse>(API.auth.login, {
        email, password, remember_me: rememberMe,
      });
      const d = data.data;
      const user: UserInfo = {
        userId: d.user.id,
        email: d.user.email,
        name: d.user.full_name,
        designation: d.user.designation ?? "",
        branch: d.user.branch ?? "",
        permissions: d.user.permissions ?? [],
        onboarding_status: d.user.onboarding_status ?? "complete",
        requires_self_service_onboarding: d.user.requires_self_service_onboarding ?? false,
        assessment_status: d.user.assessment_status ?? "complete",
        can_manage_team:   d.user.can_manage_team ?? false,
        can_manage_branch: d.user.can_manage_branch ?? false,
        is_superuser:      d.user.is_superuser ?? false,
      };
      saveAuth(user, rememberMe);
      resetSessionExpired();
      let dest = "/dashboard";
      // A temporary or admin-reset password must be replaced before anything
      // else — checked first, ahead of onboarding/assessments, matching the
      // same priority order enforced server-side in proxy.ts.
      if (d.user.must_change_password) dest = "/change-password";
      // Superusers are platform/IT-provisioned admin accounts, never a real
      // hire that came through the candidate pipeline — the onboarding wizard
      // (personal details, bank info, documents) doesn't apply to them, so
      // they always land on the dashboard regardless of onboarding_status.
      // Branch Admin is the same kind of administrative account (assigned at
      // branch-creation time, not hired through the candidate pipeline), so
      // it gets the same exemption.
      else if (user.requires_self_service_onboarding && user.onboarding_status !== "complete" && !user.is_superuser && !user.can_manage_branch) dest = "/onboarding";
      // Managers get auto-assigned default assessments the same as any new
      // employee (no role distinction on the backend), but the pre-onboarding
      // assessment portal isn't meant for them — skip it here too, matching
      // the same exemption in proxy.ts. Superusers and Branch Admin are
      // exempt for the same reason as the onboarding check above.
      else if (user.assessment_status === "pending" && !user.can_manage_team && !user.can_manage_branch && !user.is_superuser) dest = "/onboarding/assessments";
      router.push(dest);
    } catch (err) {
      const { message } = err as { message: string };
      setError(message || t("Login failed. Please check your credentials."));
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <div className="login-page-root">
      <div className="login-layout">

        {/* Left: logo, portal promise, team photo, what the portal covers, mission. Hidden on phones. */}
        <LoginHero brandName={brandName} portalName={portalName} brandLogo={brandLogo} />

        {/* Right: the sign-in card */}
        <div className="login-form-panel">
          <div className="login-form-main">
            <div className="login-card">

              <LoginBrandLockup brandName={brandName} brandLogo={brandLogo} />

              <h1 className="login-title">
                {t("Welcome to")}<br />
                <span>{portalName ? `${portalName} ` : ""}{t("Employee Portal")}</span>
              </h1>
              <p className="login-subtitle">{t("Sign in to access your work, people and growth space.")}</p>

              {error && (
                <div className="login-error-banner" role="alert">
                  <span aria-hidden="true">⚠</span> {error}
                </div>
              )}

              {showForgot ? (
                <ForgotPasswordForm
                  onBack={() => { setShowForgot(false); setForgotSent(false); }}
                  sent={forgotSent}
                  onSend={() => setForgotSent(true)}
                />
              ) : (
                <LoginForm
                  isLoading={isLoading}
                  onSubmit={handleSubmit}
                  onFieldFocus={() => setError("")}
                  onForgotPassword={() => setShowForgot(true)}
                />
              )}

              <LoginHelpLine supportEmail={supportEmail} itSupportEmail={itSupportEmail} />
            </div>

            <div className="login-below-card">
              <LoginAppBadges />
              <LoginLegalNote />
              <div className="login-form-footer-lang"><LoginLanguageSwitch /></div>
            </div>
          </div>
        </div>

      </div>
    </div>
  );
}
