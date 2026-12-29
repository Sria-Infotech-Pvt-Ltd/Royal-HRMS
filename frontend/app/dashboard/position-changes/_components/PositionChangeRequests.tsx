"use client";

// One list of requests with its filters, and the dialogs opened from it. Above what somebody raised themselves: the team they can raise
// a request for. The open request is named in the address, so a notification, a refresh and a copied link all open the same one.

import { useState } from "react";
import PositionChangeDetailModal from "@/components/positionChange/PositionChangeDetailModal";
import PositionChangeFormModal from "@/components/positionChange/PositionChangeFormModal";
import Pagination from "@/components/shared/Pagination";
import { useT } from "@/hooks/useI18n";
import { usePositionChangeList } from "@/hooks/usePositionChangeList";
import { usePositionChangeTeam } from "@/hooks/usePositionChangeTeam";
import { POSITION_CHANGES_PAGE_SIZE } from "@/lib/positionChange";
import type { PositionChangeScope } from "@/types/positionChange";
import PositionChangeTable from "./PositionChangeTable";
import PositionChangeTeamPanel from "./PositionChangeTeamPanel";
import PositionChangeToolbar from "./PositionChangeToolbar";

interface Props {
  scope: PositionChangeScope;
  openRequestId: string | null;
  onOpenRequest: (requestId: string | null) => void;
}

export default function PositionChangeRequests({ scope, openRequestId, onOpenRequest }: Props) {
  const t = useT();
  const requests = usePositionChangeList(scope);
  const team = usePositionChangeTeam(scope === "mine");
  const [formOf, setFormOf] = useState<string | null>(null);   // code of the employee whose request form is open
  const { list } = requests;
  const page = list.data;

  function refresh() {
    list.refetchQuietly();
    team.list.refetchQuietly();
  }

  return (
    <>
      {scope === "mine" && <PositionChangeTeamPanel team={team} onChangePosition={setFormOf} onOpenRequest={onOpenRequest} />}
      <section className="panel" aria-label={scope === "mine" ? t("Raised by me") : t("To review")}>
        {scope === "mine" && <div className="panel-h"><h2>{t("Raised by me")}</h2></div>}
        <PositionChangeToolbar scope={scope} requests={requests} />
        <PositionChangeTable scope={scope} requests={requests} onOpen={onOpenRequest} />
        {page && (
          <Pagination page={page.page} totalPages={page.total_pages} totalCount={page.count} pageSize={POSITION_CHANGES_PAGE_SIZE}
            itemLabel="requests" onPageChange={requests.setPage} />
        )}
        {openRequestId && (
          <PositionChangeDetailModal key={openRequestId} requestId={openRequestId} onClose={() => onOpenRequest(null)} onChanged={refresh}
            onEdit={request => { onOpenRequest(null); setFormOf(request.employee.employee_id); }} />
        )}
        {formOf && <PositionChangeFormModal employeeCode={formOf} onClose={() => setFormOf(null)} onSaved={refresh} />}
      </section>
    </>
  );
}
