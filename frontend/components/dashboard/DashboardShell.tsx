"use client";

import { useEffect } from "react";
import { useT } from "@/hooks/useI18n";
import { useRouter, usePathname } from "next/navigation";
import type { SessionPayload } from "@/lib/session";
import { clearAuth } from "@/lib/auth";
import clientApi, { markIntentionalLogout } from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import {
  buildNav, groupNav, HR_DASHBOARD_NAV_ITEM, isSection, profileMenuItems, TEAM_DASHBOARD_NAV_ITEM,
  withHomeLinks, withTeamLink, workspaceNav, type NavItem,
} from "@/lib/navConfig";
import { NotificationBell } from "@/components/NotificationBell";
import BrandMark from "@/components/BrandMark";
import GlobalSearch from "@/components/dashboard/GlobalSearch";
import ThemePicker from "@/components/dashboard/ThemePicker";
import LanguagePicker from "@/components/dashboard/LanguagePicker";
import DashboardFooter from "@/components/dashboard/DashboardFooter";
import { useFetch } from "@/hooks/useFetch";
import TopNavLinks from "@/components/dashboard/TopNavLinks";
import NavRail from "@/components/dashboard/NavRail";
import { isOrdinaryEmployee, railGroups, railItemsWithRoleHomes, railLogoPath, workspaceRailItems } from "@/lib/navRail";
import ProfileMenu from "@/components/dashboard/ProfileMenu";
import { useOpenMenu } from "@/hooks/useOpenMenu";
import { useViewedAccess } from "@/hooks/useViewedAccess";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { canOpenTeamDashboard, hasHrDashboardAccess, resolveDashboard } from "@/lib/dashboardHome";
import { PROFILE_PHOTO_UPDATED_EVENT } from "@/hooks/useProfilePhotoUpload";
import FaceModelPreloader from "@/components/FaceModelPreloader";
import FaceRegistrationBanner from "@/components/FaceRegistrationBanner";
import PageBackButton from "@/components/dashboard/PageBackButton";
import MasterDataReturnBar from "@/components/masterData/MasterDataReturnBar";

export default function DashboardShell({
  session,
  children,
}: {
  session: SessionPayload;
  children: React.ReactNode;
}) {
  const t = useT();
  const router = useRouter();
  const pathname = usePathname();
  const isFitPage = pathname === "/dashboard/employees";

  // Fetched independently of the server-rendered session cookie (name/role
  // only) so a photo change shows up immediately, without needing to log in
  // again for the cookie to refresh. Cached (5 min TTL): DashboardShell wraps
  // every /dashboard page, so without `cache: true` this re-hit MyProfileView
  // (a serializer with several SerializerMethodFields, each its own query —
  // current placement, reporting manager, position title) on EVERY page
  // navigation, which is both slow and showed the initials fallback flash
  // back in on each nav while the photo re-fetched. The explicit
  // PROFILE_PHOTO_UPDATED_EVENT listener below still calls refetch(), which
  // always bypasses the cache — so an actual photo change still shows up
  // immediately, this just stops the redundant refetch on ordinary navigation.
  const { data: myProfile, refetch: refetchMyProfile } = useFetch<{ profile_photo_url: string | null }>(API.employees.me, { cache: true, asSignedInUser: true });

  useEffect(() => {
    function onPhotoUpdated() { refetchMyProfile(); }
    window.addEventListener(PROFILE_PHOTO_UPDATED_EVENT, onPhotoUpdated);
    return () => window.removeEventListener(PROFILE_PHOTO_UPDATED_EVENT, onPhotoUpdated);
  }, [refetchMyProfile]);

  // While looking at an employee's workspace ("View as employee"), the bar and the search offer what THAT employee has, never the
  // viewer's own pages; until the employee's access has loaded nothing is offered.
  const { isViewing, access: viewedAccess } = useViewedAccess();
  const navSession: SessionPayload = isViewing
    ? {
      ...session, permissions: viewedAccess?.permissions ?? [], is_superuser: viewedAccess?.is_superuser ?? false,
      can_manage_team: viewedAccess?.can_manage_team ?? false,
    }
    : session;
  const visibleNav = buildNav(navSession.permissions ?? []);
  // The bar groups the pages into dropdowns by section (groupNav); the flat list still feeds global search and
  // the active-page lookup below.
  const navGroups = groupNav(visibleNav);
  const navItems = visibleNav.filter((entry): entry is NavItem => !isSection(entry));
  const canSearchEmployees = (navSession.permissions ?? []).includes("employees.view");

  // Nested paths (e.g. "/dashboard/settings/audit") match more than one nav
  // item's path prefix (both "audit" and its parent "settings"). Only the
  // item with the longest — i.e. most specific — matching path should light up.
  // The role-specific home links are not in the permission-built list above, so they take part in the lookup here.
  const isSuperuser = navSession.is_superuser === true;
  const hasHrDashboard = hasHrDashboardAccess(navSession);
  const isTeamManager = canOpenTeamDashboard(navSession);
  const activeCandidates = [
    ...(hasHrDashboard && !isSuperuser ? [HR_DASHBOARD_NAV_ITEM] : []),
    ...(isTeamManager ? [TEAM_DASHBOARD_NAV_ITEM] : []),
    ...navItems,
  ];
  const activeNavId = activeCandidates
    .filter(item => !item.comingSoon && (pathname === item.path || (item.path !== "/dashboard" && pathname.startsWith(item.path + "/"))))
    .sort((a, b) => b.path.length - a.path.length)[0]?.id;

  async function handleLogout() {
    markIntentionalLogout(); // suppress session:expired overlay for in-flight 401s
    try {
      // The httpOnly refresh token cookie is sent automatically via withCredentials.
      await clientApi.post(API.auth.logout, {});
    } catch { /* proceed */ }
    clearAuth();
    router.push("/login");
    router.refresh();
  }

  function navigate(path: string) {
    router.push(path);
  }

  const isEssPage = pathname.startsWith("/dashboard/ess");
  const menu = useOpenMenu(pathname);
  const currentUser = useCurrentUser();
  // Team managers land on their workspace like everyone else; their team dashboard is one click away here.
  const profileItems: NavItem[] = profileMenuItems(navGroups.profile, {
    homeIsWorkspace: resolveDashboard(navSession) === "employee",
    isTeamManager,
    hasHrDashboard,
  });
  // The workspace has its own tab bar, so its top bar carries only the modules a person's extra permissions add
  // (empty for an ordinary employee). Everywhere else the bar is the full permission-filtered navigation.
  const baseBar = isEssPage ? workspaceNav(navSession.permissions ?? []).bar : navGroups.bar;
  const topBar = withTeamLink(withHomeLinks(baseBar, { hasHrDashboard, isSuperuser }), isTeamManager, { keepDashboard: isSuperuser });
  // On the workspace the search offers exactly the pages the top bar does: the self-service modules (Leave, Documents ...) live in the
  // workspace's own tabs there, so listing them in the search would bring back what the bar leaves out.
  const searchItems = isEssPage ? topBar.flatMap(entry => (entry.kind === "link" ? [entry.item] : entry.items)) : navItems;
  // The left rail (tablet width and up) lists the pages this person may open, grouped into icon sections. On the workspace it
  // leaves out what the workspace's own tabs offer (as the old top bar did). Only a superuser gets a Home section: for HR the
  // logo opens their own dashboard (and a manager's profile menu links it).
  // A single pass over a few dozen pages: cheap enough to recompute each render (navItems itself is rebuilt every render).
  const railItems = railItemsWithRoleHomes(navItems, { isSuperuser });
  const canDecideExits = isSuperuser || (navSession.permissions ?? []).includes("separation.approve");
  // An ordinary employee gets the short workspace rail on every page (Me), not Org / Time / Pay only when they leave the workspace.
  const usesShortRail = isEssPage || isOrdinaryEmployee(navSession.permissions ?? [], { isSuperuser, isTeamManager, hasHrDashboard });
  const rail = railGroups(usesShortRail ? workspaceRailItems(railItems) : railItems, { canDecideExits });

  return (
    <div className="flex h-screen overflow-hidden">
      <NavRail groups={rail} activeNavId={activeNavId} menu={menu} onNavigate={navigate} logoPath={railLogoPath({ hasHrDashboard, isSuperuser })} />
      <div className="flex min-w-0 flex-1 flex-col">

      {/* ══════════════════ TOP NAV ══════════════════ */}
      <header className="topnav flex-wrap md:flex-nowrap">
        {/* Brand */}
        <BrandMark />

        {/* From tablet width up the pages are in the left rail; on a phone the bar keeps its links, collapsing into "Menu".
            On the workspace (ESS) only the modules extra permissions add are shown there. */}
        <div className="topnav-spacer" />
        <div className="topnav-links">
          {topBar.length > 0
            ? <TopNavLinks bar={topBar} activeNavId={activeNavId} menu={menu} onNavigate={navigate} />
            : <div className="flex-1" />}
        </div>

        {/* Right-side utilities */}
        <div className="navright order-2 md:order-none">
          {/* Shown on every page, the employee workspace included: it finds the pages the person may open, and employees only for
              people who hold employees.view. */}
          <GlobalSearch navItems={searchItems} canSearchEmployees={canSearchEmployees} />
          <LanguagePicker />
          <ThemePicker />
          <NotificationBell />
          <ProfileMenu
            name={session.name}
            subtitle={currentUser?.is_superuser ? t("All permissions") : (session.designation || session.email)}
            photoUrl={myProfile?.profile_photo_url}
            items={profileItems}
            activeNavId={activeNavId}
            menu={menu}
            onNavigate={navigate}
            onLogout={handleLogout}
          />
        </div>
      </header>

      {/* ══════════════════ CONTENT ══════════════════ */}
      <main className={`min-h-0 flex-1 overflow-y-auto bg-[var(--bg)]${isFitPage ? " flex flex-col" : ""}`}>
        {/* The ESS shell uses the reference's .module-page spacing
            (16px 24px 40px) instead of the standard page gutter.
            The Employee Directory is a "fit" page (as in the reference): the wrapper fills <main>
            so the page header, KPIs and banner stay put and only the table body scrolls. It uses the
            same full width and side gutters as the other pages (it used to be capped at 1400px and
            centred, which left empty space at the sides on a wide screen). */}
        <div className={`${pathname.startsWith("/dashboard/ess") ? "px-4 sm:px-6 pt-4 pb-16 sm:pb-10" : isFitPage ? "px-6 py-3 md:px-10 md:pt-4 md:pb-3" : "px-6 py-4 md:px-10 md:py-6"}${isFitPage ? " flex-1 min-h-0 flex flex-col w-full" : ""}`}>
          {/* Face ID: warm the models in the background, and nudge anyone who still needs to register. */}
          <FaceModelPreloader />
          <FaceRegistrationBanner />
          <PageBackButton />
          <MasterDataReturnBar />
          {children}
        </div>
      </main>

      {/* Footer is a sibling of <main>, not a child inside its scroll area —
          it stays put at the bottom of the viewport (like the header stays
          put at the top) instead of scrolling away with page content. */}
      <DashboardFooter />
      </div>
    </div>
  );
}
