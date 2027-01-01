"use client";

// The skills a position needs: reads the list and saves a new one. A failed save is thrown to the caller.

import { useCallback, useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import type { NeededSkill, PositionSkills } from "@/types/employeeSkill";

export function usePositionSkills(positionId: string) {
  const { data, loading, error, refetchQuietly } = useFetch<PositionSkills>(API.orgStructure.positions.skills(positionId));
  const [isSaving, setIsSaving] = useState(false);

  const save = useCallback(async (skills: NeededSkill[]) => {
    setIsSaving(true);
    try {
      await clientApi.put(API.orgStructure.positions.skills(positionId), { skills });
      refetchQuietly();
    } finally {
      setIsSaving(false);
    }
  }, [positionId, refetchQuietly]);

  return { data, loading, error, isSaving, save };
}
