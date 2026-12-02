// Outline icons for the sign-in page, drawn inline so they stay sharp at any zoom and need no icon font. All are decorative (aria-hidden):
// the text next to each one carries the meaning.

interface LoginIconProps { className?: string }

interface BaseIconProps extends LoginIconProps { children: React.ReactNode }

function BaseIcon({ className, children }: BaseIconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

export function MailIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <rect x="3" y="5" width="18" height="14" rx="2.5" />
      <path d="M3.5 7l8.5 6 8.5-6" />
    </BaseIcon>
  );
}

export function LockIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <rect x="4.5" y="10.5" width="15" height="10" rx="2.5" />
      <path d="M8 10.5V8a4 4 0 018 0v2.5" />
      <path d="M12 14.5v2.5" />
    </BaseIcon>
  );
}

export function ArrowRightIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M4 12h16M14 6l6 6-6 6" />
    </BaseIcon>
  );
}

export function HeadsetIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M4 14v-2a8 8 0 0116 0v2" />
      <rect x="3" y="13" width="4" height="6" rx="1.5" />
      <rect x="17" y="13" width="4" height="6" rx="1.5" />
      <path d="M19 19c0 1.5-1.5 2.5-4 2.5h-2" />
    </BaseIcon>
  );
}

export function PeopleIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <circle cx="12" cy="8" r="2.8" />
      <path d="M7 19v-1.5a5 5 0 0110 0V19" />
      <circle cx="5.5" cy="10" r="2" />
      <path d="M2 18.5V17.5a3.5 3.5 0 013.5-3.5" />
      <circle cx="18.5" cy="10" r="2" />
      <path d="M22 18.5V17.5a3.5 3.5 0 00-3.5-3.5" />
    </BaseIcon>
  );
}

export function GrowthIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <rect x="3.5" y="14" width="4" height="6" rx="0.8" />
      <rect x="10" y="10" width="4" height="10" rx="0.8" />
      <rect x="16.5" y="6" width="4" height="14" rx="0.8" />
      <path d="M4 9l5-4 3 2 5-4M14 3h3.5v3.5" />
    </BaseIcon>
  );
}

export function CalendarIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4M8 13h.01M12 13h.01M16 13h.01M8 16.5h.01M12 16.5h.01" />
    </BaseIcon>
  );
}

export function RupeeIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M6.5 4h11M6.5 8.5h11M9 4c3.5 0 5.5 1.8 5.5 4.5S12.5 13 9 13H6.5L15 20.5" />
    </BaseIcon>
  );
}

export function BookIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M12 6.5C10.3 5 7.8 4.5 4 4.5v13c3.8 0 6.3.5 8 2 1.7-1.5 4.2-2 8-2v-13c-3.8 0-6.3.5-8 2z" />
      <path d="M12 6.5v13" />
    </BaseIcon>
  );
}

export function HandshakeIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M2.5 11l3.5-4 3 1.5 3-1.5 3 1.5 3-1.5 3.5 4" />
      <path d="M6 7l-3.5 4 6 6.5c.7.8 1.8.8 2.5 0l1-1M18 7l3.5 4-5.5 6c-.7.8-1.8.8-2.5 0L8.5 12l2.5-2.5c.8-.8 2-.8 2.8 0l1.7 1.7" />
    </BaseIcon>
  );
}

export function UserGroupIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <circle cx="9" cy="8" r="3" />
      <path d="M3.5 19v-1a5.5 5.5 0 0111 0v1" />
      <circle cx="17" cy="9" r="2.3" />
      <path d="M16.5 14.2a4.5 4.5 0 015 4.3v.5" />
    </BaseIcon>
  );
}
