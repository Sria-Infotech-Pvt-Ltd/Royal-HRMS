import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import TablePager, { usePagedRows } from "./TablePager";

function Harness({ total, page = 1 }: { total: number; page?: number }) {
  const rows = Array.from({ length: total }, (_, i) => i + 1);
  const paged = usePagedRows(rows);
  return (
    <div>
      <span data-rows={paged.pageRows.join(",")} />
      <TablePager {...paged} page={Math.min(page, paged.totalPages)} />
    </div>
  );
}

describe("TablePager", () => {
  it("shows the first 20 rows and the full count", () => {
    const html = renderToStaticMarkup(<Harness total={32} />);
    expect(html).toContain(`data-rows="${Array.from({ length: 20 }, (_, i) => i + 1).join(",")}"`);
    expect(html).toContain("Showing 1–20 of 32 · Page 1 of 2");
  });

  it("labels the last page and hides itself for a single page", () => {
    expect(renderToStaticMarkup(<Harness total={32} page={2} />)).toContain("Showing 21–32 of 32 · Page 2 of 2");
    expect(renderToStaticMarkup(<Harness total={15} />)).not.toContain("Showing");
  });
});
