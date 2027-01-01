"use client";

// The round picture in the head of the employee panel: a click opens the full photo, and people who may edit the record can replace it.

import EditablePhoto from "@/components/photo/EditablePhoto";
import ViewablePhoto from "@/components/photo/ViewablePhoto";
import { useEmployeePhoto } from "@/hooks/useEmployeePhoto";
import { avatarColor, fullName, initials, type Employee } from "../_data";
import Avatar from "./Avatar";

interface Props {
  employee: Employee;
  canChange: boolean;
  onChanged?: () => void;
}

export default function DrawerPhoto({ employee, canChange, onChanged }: Props) {
  const { photoUrl, isUploading, error, upload } = useEmployeePhoto(employee.id, employee.photoUrl);
  const picture = <Avatar text={initials(employee.firstName, employee.lastName)} size={40} color={avatarColor(employee.department)} photoUrl={photoUrl} />;
  if (!canChange) return <ViewablePhoto name={fullName(employee)} photoUrl={photoUrl}>{picture}</ViewablePhoto>;
  return (
    <>
      <EditablePhoto name={fullName(employee)} photoUrl={photoUrl} isUploading={isUploading} onUpload={async file => { if (await upload(file)) onChanged?.(); }}>
        {picture}
      </EditablePhoto>
      {error && <span role="alert" style={{ fontSize: 11, maxWidth: 160, color: "var(--error)" }}>{error}</span>}
    </>
  );
}
