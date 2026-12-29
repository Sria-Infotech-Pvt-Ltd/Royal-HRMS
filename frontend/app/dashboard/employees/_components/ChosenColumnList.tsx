"use client";

// The columns being shown, in order: drag a row, or use its arrows. The employee's name always comes first.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { columnLabel, moved, type FieldsByKey } from "@/lib/employeeDirectory";

interface Props {
  columns: string[];
  fields: FieldsByKey;
  onChange: (columns: string[]) => void;
}

export default function ChosenColumnList({ columns, fields, onChange }: Props) {
  const t = useT();
  const [dragged, setDragged] = useState<number | null>(null);

  function dragOver(index: number) {
    if (dragged === null || dragged === index) return;
    onChange(moved(columns, dragged, index));
    setDragged(index);
  }

  return (
    <ol className="dir-chosen" aria-label={t("Columns")}>
      <li className="is-fixed">
        <i className="ti ti-lock" aria-hidden="true" /> <span>{t("Employee")}</span>
      </li>
      {columns.map((key, index) => {
        const name = t(columnLabel(key, fields));
        return (
          <li
            key={key} draggable className={dragged === index ? "is-dragged" : undefined}
            onDragStart={event => { event.dataTransfer.setData("text/plain", key); setDragged(index); }}
            onDragOver={event => { event.preventDefault(); dragOver(index); }}
            onDrop={event => event.preventDefault()} onDragEnd={() => setDragged(null)}
          >
            <i className="ti ti-grip-vertical" aria-hidden="true" /> <span>{name}</span>
            <button type="button" className="xbtn" disabled={index === 0} aria-label={t("Move {name} up", { name })} onClick={() => onChange(moved(columns, index, index - 1))}><i className="ti ti-chevron-up" /></button>
            <button type="button" className="xbtn" disabled={index === columns.length - 1} aria-label={t("Move {name} down", { name })} onClick={() => onChange(moved(columns, index, index + 1))}><i className="ti ti-chevron-down" /></button>
            <button type="button" className="xbtn" aria-label={t("Hide {name}", { name })} onClick={() => onChange(columns.filter(column => column !== key))}><i className="ti ti-x" /></button>
          </li>
        );
      })}
    </ol>
  );
}
