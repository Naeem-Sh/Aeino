import { Card } from "antd";
import type { CardProps } from "antd";
import type { ReactNode } from "react";

import { useFitTableHeight } from "@shared/hooks/useFitTableHeight";

export interface FitTableCardProps extends Omit<CardProps, "children"> {
  /**
   * Sits above the table and outside the measured area — typically the
   * `ExportBar` returned by `withColumnFilters`.
   */
  toolbar?: ReactNode;
  /** Receives the measured body height; pass it as the table's `scroll.y`. */
  children: (scrollY: number) => ReactNode;
}

/**
 * The table half of a full-height admin page: a card that takes the space its
 * `.fit-page` parent has left over and hands it to the table body, so the rows
 * scroll under a pinned header instead of stretching the page.
 *
 * ```tsx
 * <div className="fit-page">
 *   <Card>{filters}</Card>
 *   <FitTableCard toolbar={<ExportBar />}>
 *     {(y) => <Table columns={columns} scroll={{ x: 900, y }} />}
 *   </FitTableCard>
 * </div>
 * ```
 *
 * Layout lives in `index.css` (`.fit-page` / `.fit-table-card`) rather than in
 * inline styles, because it takes rules on Antd's own `.ant-card-body` that a
 * `style` prop cannot reach.
 */
export function FitTableCard({ toolbar, children, className, ...cardProps }: FitTableCardProps) {
  const { containerRef, scrollY } = useFitTableHeight();

  return (
    <Card {...cardProps} className={className ? `fit-table-card ${className}` : "fit-table-card"}>
      {toolbar ? <div className="fit-table-card__toolbar">{toolbar}</div> : null}
      <div ref={containerRef} className="fit-table-card__body">
        {children(scrollY)}
      </div>
    </Card>
  );
}

export default FitTableCard;
