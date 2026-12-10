"use client";

// My Profile → Skills & Certificates: the signed-in employee's skills, added one by one (a name and an optional certificate)
// and removed again. The server only ever reads or changes the person's own skills.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { parseApiError } from "@/lib/apiError";
import type { EmployeeSkill } from "@/types/employeeSkill";

interface PagedResponse<T> { results: T[]; count: number }

export interface NewSkillInput {
  skillName: string;
  certificate: File | null;
}

export function useMySkills() {
  const { data, loading, error, refetch } = useFetch<PagedResponse<EmployeeSkill>>(`${API.employees.mySkills}?page_size=100`);
  const [isAdding, setIsAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);

  async function add({ skillName, certificate }: NewSkillInput): Promise<boolean> {
    setAddError(null);
    setIsAdding(true);
    try {
      const formData = new FormData();
      formData.append("skill_name", skillName.trim());
      if (certificate) formData.append("certificate", certificate);
      await clientApi.post(API.employees.mySkills, formData);
      refetch();
      return true;
    } catch (err: unknown) {
      setAddError(parseApiError(err, "Could not add the skill. Please try again.").message);
      return false;
    } finally {
      setIsAdding(false);
    }
  }

  async function remove(id: string): Promise<boolean> {
    setRemoveError(null);
    setRemovingId(id);
    try {
      await clientApi.delete(API.employees.mySkill(id));
      refetch();
      return true;
    } catch (err: unknown) {
      setRemoveError(parseApiError(err, "Could not remove the skill. Please try again.").message);
      return false;
    } finally {
      setRemovingId(null);
    }
  }

  return { skills: data?.results ?? [], loading, error, isAdding, addError, add, removingId, removeError, remove };
}
