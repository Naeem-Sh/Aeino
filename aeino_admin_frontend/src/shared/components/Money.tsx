import { formatRial, formatTomanInWords } from "@shared/utils/format";

interface Props {
  /** Amount in Rials — the unit every API/DB money value is stored in. */
  rials: number | string | null | undefined;
}

/**
 * A money figure an operator can verify at a glance.
 *
 * Renders the Rial amount admin surfaces quote, and carries its Toman
 * equivalent spelled out as the hover title — the only practical way to tell
 * ۵٬۰۰۰٬۰۰۰ from ۵۰٬۰۰۰٬۰۰۰ without counting digits, which matters most here,
 * where the numbers being read are refunds, settlements and ledger balances.
 *
 * `dir="ltr"` so the digits and their grouping read left-to-right inside the
 * RTL shell. Bare span, no styling of its own: it drops into an Antd table
 * cell or a <Text strong> without changing anything around it.
 */
export default function Money({ rials }: Props) {
  const words = formatTomanInWords(rials);
  return (
    <span dir="ltr" title={words || undefined} style={{ display: "inline-block" }}>
      {formatRial(rials)}
    </span>
  );
}
