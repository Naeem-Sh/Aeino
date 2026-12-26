import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";

import Money from "./Money";

describe("Money (admin)", () => {
  it("renders the Rial figure admin surfaces quote", () => {
    render(<Money rials={5_000_000} />);
    expect(screen.getByText("۵٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument();
  });

  it("carries the Toman equivalent spelled out as its hover title", () => {
    render(<Money rials={5_000_000} />);
    expect(screen.getByText("۵٬۰۰۰٬۰۰۰ ریال")).toHaveAttribute("title", "پانصد هزار تومان");
  });

  it("tells apart two amounts one zero apart — the reason the title exists", () => {
    const { rerender } = render(<Money rials={5_000_000} />);
    expect(screen.getByText("۵٬۰۰۰٬۰۰۰ ریال")).toHaveAttribute("title", "پانصد هزار تومان");
    rerender(<Money rials={50_000_000} />);
    expect(screen.getByText("۵۰٬۰۰۰٬۰۰۰ ریال")).toHaveAttribute("title", "پنج میلیون تومان");
  });

  it("renders digits left-to-right inside the RTL shell", () => {
    const { container } = render(<Money rials={1_000_000} />);
    expect(container.querySelector("span")).toHaveAttribute("dir", "ltr");
  });

  it("shows a dash and no title for a missing amount", () => {
    render(<Money rials={null} />);
    const el = screen.getByText("—");
    expect(el).not.toHaveAttribute("title");
  });
});
