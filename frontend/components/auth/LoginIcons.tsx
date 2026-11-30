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

export function ShieldCheckIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M12 3l7.5 3v5.5c0 4.5-3 8-7.5 9.5-4.5-1.5-7.5-5-7.5-9.5V6L12 3z" />
      <path d="M8.5 12l2.5 2.5 4.5-5" />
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

export function BulbIcon({ className }: LoginIconProps) {
  return (
    <BaseIcon className={className}>
      <path d="M9 17.5v-1.2c0-.8-.4-1.4-1-2A6 6 0 1116 14.3c-.6.6-1 1.2-1 2v1.2" />
      <path d="M9.5 20.5h5M10.5 22.5h3" />
      <path d="M12 2V1M4 9H3M21 9h-1M5.6 3.6l-.7-.7M19.1 3.6l.7-.7" />
    </BaseIcon>
  );
}
