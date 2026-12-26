import type { TablePaginationConfig } from "antd";

import { formatDigits } from "./format";

/**
 * Table pagination with Persian page numbers.
 *
 * Antd draws the pager from the raw page index, so a table whose every cell is
 * Persian still ends with «1 2 3» underneath it. Page numbers are ordinals, not
 * quantities, so they get Persian digits without a grouping separator.
 *
 * Wrap whatever the page already passed: `pagination={persianPagination({ pageSize: 20 })}`.
 */
export function persianPagination(config: TablePaginationConfig = {}): TablePaginationConfig {
  return {
    ...config,
    itemRender:
      config.itemRender ??
      ((page, type, element) => (type === "page" ? formatDigits(page) : element)),
  };
}
