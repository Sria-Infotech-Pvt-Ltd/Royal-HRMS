"use client";

import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useDragScroll } from "@/hooks/useDragScroll";
import { useT } from "@/hooks/useI18n";
import { CHART_CSS } from "./orgChartStyles";

const MIN_ZOOM = 0.25;
const MAX_ZOOM = 1.5;
const ZOOM_STEP = 0.15;
// Room kept free around a fitted chart: the scroll area's own padding (20px each side, 28px top / 40px bottom) plus a little air.
const FIT_SPARE_WIDTH_PX = 48;
const FIT_SPARE_HEIGHT_PX = 76;

interface Props {
  query: string;
  onQueryChange: (query: string) => void;
  searchPlaceholder: string;
  onExpandAll: () => void;
  onCollapseAll: () => void;
  isEmpty: boolean;
  emptyText: string;
  /** Extra controls, placed after the search box. */
  tools?: ReactNode;
  /** The chart itself: a `<ul>` of nested `<li>` boxes. */
  children: ReactNode;
}

const clampZoom = (value: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(value * 100) / 100));

/**
 * What every org chart shares: search, expand/collapse, zoom, fit to screen, drag to pan, and print. The chart opens fitted to the
 * screen (width AND height, never enlarged past 100%) and stays fitted while branches open or close or the window changes size,
 * until the person zooms by hand; "Fit" turns that back on.
 */
export default function OrgChartFrame({ query, onQueryChange, searchPlaceholder, onExpandAll, onCollapseAll, isEmpty, emptyText, tools, children }: Props) {
  const t = useT();
  const [zoom, setZoom] = useState(1);
  const [isAutoFit, setIsAutoFit] = useState(true);
  const scrollRef = useDragScroll<HTMLDivElement>();
  const chartRef = useRef<HTMLDivElement>(null);
  // The zoom the chart is drawn at right now, for measuring its natural size from inside a ResizeObserver callback.
  const zoomRef = useRef(zoom);
  useLayoutEffect(() => { zoomRef.current = zoom; }, [zoom]);

  const fitToScreen = useCallback(() => {
    const area = scrollRef.current;
    const root = chartRef.current?.firstElementChild;
    if (!area || !root) return;
    // The chart's size on screen divided by the zoom it is drawn at is its natural size.
    const box = root.getBoundingClientRect();
    const naturalWidth = box.width / zoomRef.current;
    const naturalHeight = box.height / zoomRef.current;
    if (naturalWidth <= 0 || naturalHeight <= 0) return;
    const widthFit = (area.clientWidth - FIT_SPARE_WIDTH_PX) / naturalWidth;
    const heightFit = (area.clientHeight - FIT_SPARE_HEIGHT_PX) / naturalHeight;
    setZoom(clampZoom(Math.min(1, widthFit, heightFit)));
    area.scrollTo({ left: 0, top: 0 });
  }, [scrollRef]);

  // Re-fit whenever the scroll area or the chart changes size (a branch opened or closed, the window resized). Setting the
  // same zoom again does not re-render, so the observer cannot loop.
  useLayoutEffect(() => {
    if (!isAutoFit || isEmpty) return undefined;
    fitToScreen();
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(() => fitToScreen());
    if (scrollRef.current) observer.observe(scrollRef.current);
    const root = chartRef.current?.firstElementChild;
    if (root) observer.observe(root);
    return () => observer.disconnect();
  }, [isAutoFit, isEmpty, fitToScreen, scrollRef]);

  function zoomBy(step: number) {
    setIsAutoFit(false);
    setZoom(clampZoom(zoom + step));
  }
  function fitAgain() {
    setIsAutoFit(true);
    fitToScreen();
  }

  return (
    <div>
      <div className="oc-toolbar">
        <div className="oc-search">
          <i className="ti ti-search" />
          <input className="field-input" value={query} placeholder={searchPlaceholder} aria-label={t("Search the chart")} onChange={event => onQueryChange(event.target.value)} />
        </div>
        {tools}
        <button type="button" className="btn btn-ghost btn-sm" onClick={onExpandAll}><i className="ti ti-arrows-diagonal" /> {t("Expand all")}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCollapseAll}><i className="ti ti-arrows-diagonal-minimize-2" /> {t("Collapse all")}</button>
        <span className="oc-spacer" />
        <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Zoom out")} disabled={zoom <= MIN_ZOOM} onClick={() => zoomBy(-ZOOM_STEP)}><i className="ti ti-minus" /></button>
        <span className="oc-zoom">{Math.round(zoom * 100)}%</span>
        <button type="button" className="btn btn-ghost btn-sm" aria-label={t("Zoom in")} disabled={zoom >= MAX_ZOOM} onClick={() => zoomBy(ZOOM_STEP)}><i className="ti ti-plus" /></button>
        <button type="button" className={isAutoFit ? "btn btn-filled btn-sm" : "btn btn-ghost btn-sm"} aria-pressed={isAutoFit} onClick={fitAgain}><i className="ti ti-arrows-maximize" /> {t("Fit")}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => window.print()} title={t("Print, or save as PDF")}><i className="ti ti-printer" /> {t("Print")}</button>
      </div>
      <div className="oc-scroll" ref={scrollRef}>
        {isEmpty
          ? <div className="oc-empty">{emptyText}</div>
          : <div className="oc" ref={chartRef} style={{ zoom }}>{children}</div>}
      </div>
      <div style={{ fontSize: 11.5, color: "var(--on-variant)", marginTop: 6 }}>{t("Drag the chart to move around it.")}</div>
      <style>{CHART_CSS}</style>
    </div>
  );
}
