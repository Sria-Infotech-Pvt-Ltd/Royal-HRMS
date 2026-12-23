import { useCallback, useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import type { NotificationCatalog, NotificationCatalogChange, NotificationGroup } from "@/types/notificationCatalog";

interface CatalogResponse { data: NotificationCatalog }

/** The Notifications settings, exactly as the server lists them. Saves one change at a time with an optimistic update. */
export function useNotificationCatalog() {
  const { data, loading, error, refetch } = useFetch<NotificationCatalog>(API.notifications.settingsCatalog);
  const [groups, setGroups] = useState<NotificationGroup[]>([]);
  const [savingKey, setSavingKey] = useState<string | null>(null);

  useEffect(() => { if (data) setGroups(data.groups); }, [data]);

  const save = useCallback(async (key: string, body: NotificationCatalogChange, optimistic?: () => NotificationGroup[]): Promise<string | null> => {
    const previous = groups;
    if (optimistic) setGroups(optimistic());
    setSavingKey(key);
    try {
      const response = await clientApi.patch<CatalogResponse>(API.notifications.settingsCatalog, body);
      if (response.data?.data) setGroups(response.data.data.groups);
      return null;
    } catch (err: unknown) {
      setGroups(previous);
      return (err as { message?: string }).message ?? "";
    } finally {
      setSavingKey(null);
    }
  }, [groups]);

  const setSwitch = useCallback((key: string, value: boolean) => save(key, { changes: [{ key, value }] }, () =>
    groups.map(group => ({ ...group, switches: group.switches.map(item => item.key === key ? { ...item, value } : item) }))), [groups, save]);

  const setOption = useCallback((switchKey: string, key: string, value: number | string) =>
    save(`${switchKey}.${key}`, { options: [{ switch: switchKey, key, value }] }), [save]);

  return { groups, loading, error, refetch, savingKey, setSwitch, setOption };
}
