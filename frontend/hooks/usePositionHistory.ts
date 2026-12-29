"use client";

// The Position Change History of one employee, newest first, page by page. Closed requests only; they are never edited or removed.

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import type { PositionHistoryPage } from "@/types/positionChange";

export function usePositionHistory(employeeCode: string) {
  const [page, setPage] = useState(1);
  const history = useFetch<PositionHistoryPage>(employeeCode ? `${API.employees.positionHistory(employeeCode)}?page=${page}` : null);
  return { ...history, setPage };
}
