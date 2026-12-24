export interface NotificationOption {
  key: string;
  label: string;
  kind: "int" | "text";
  value: number | string;
  default: number | string | null;
  min: number | null;
  max: number | null;
  unit?: string;
  canEdit: boolean;
}

export interface NotificationSwitchStatus {
  kind: string;
  configured: boolean;
  message: string | null;
}

export interface NotificationSwitch {
  key: string;
  label: string;
  description: string;
  icon: string;
  value: boolean;
  canEdit: boolean;
  confirmOn?: string;
  status?: NotificationSwitchStatus;
  options?: NotificationOption[];
}

export interface NotificationGroup {
  name: string;
  switches: NotificationSwitch[];
}

export interface NotificationCatalog {
  groups: NotificationGroup[];
}

export interface NotificationCatalogChange {
  changes?: { key: string; value: boolean }[];
  options?: { switch: string; key: string; value: number | string }[];
}
