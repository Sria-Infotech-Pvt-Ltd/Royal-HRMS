"use client";

// One employee's administrator password changes, newest first (Organization > Admin Changed Employee Passwords > View History).

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { PASSWORDS_PAGE_SIZE } from "@/hooks/usePasswordManagement";
import type { PasswordHistoryPage } from "@/types/passwordManagement";

export function usePasswordHistory(employeeUuid: string) {
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ page: String(page), page_size: String(PASSWORDS_PAGE_SIZE) });
  const history = useFetch<PasswordHistoryPage>(`${API.employees.passwordHistory(employeeUuid)}?${query.toString()}`);
  return { history, page, setPage };
}
