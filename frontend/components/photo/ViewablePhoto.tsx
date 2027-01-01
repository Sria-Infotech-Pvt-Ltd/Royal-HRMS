"use client";

// Makes a person's round picture open the full photo. Without a photo the picture (their initials) stays as it is.

import { useState, type ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import PhotoViewer from "./PhotoViewer";

interface ViewablePhotoProps {
  name: string;
  photoUrl: string | null | undefined;
  /** For people who may replace the photo: called from the large photo, which closes first. */
  onChange?: () => void;
  children: ReactNode;
}

export default function ViewablePhoto({ name, photoUrl, onChange, children }: ViewablePhotoProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  if (!photoUrl) return <>{children}</>;
  return (
    <>
      <button type="button" className="photo-open" aria-haspopup="dialog" aria-label={t("View photo of {name}", { name })} title={t("View photo of {name}", { name })}
        onClick={event => { event.stopPropagation(); setIsOpen(true); }}>
        {children}
      </button>
      {isOpen && (
        <PhotoViewer name={name} photoUrl={photoUrl} onClose={() => setIsOpen(false)} onChange={onChange && (() => { setIsOpen(false); onChange(); })} />
      )}
    </>
  );
}
