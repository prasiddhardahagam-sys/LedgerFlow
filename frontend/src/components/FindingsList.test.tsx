import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeFinding } from "../test/fixtures";
import { FindingsList } from "./FindingsList";

describe("FindingsList", () => {
  it("renders an empty state when there are no findings", () => {
    render(<FindingsList findings={[]} emptyMessage="No issues found." />);
    expect(screen.getByText("No issues found.")).toBeInTheDocument();
  });

  it("renders policy badge, metadata, message, and technical details", () => {
    render(
      <FindingsList
        findings={[
          makeFinding({
            policy: "REVIEW_BLOCKING",
            code: "TOTAL_MISMATCH",
            message: "Invoice total does not equal subtotal plus tax.",
            field: "total_amount",
            details: { expected: "1180.00", actual: "1200.00" },
          }),
        ]}
      />,
    );

    expect(screen.getByText("Blocking review")).toBeInTheDocument();
    expect(screen.getByText("Total Mismatch")).toBeInTheDocument();
    expect(
      screen.getByText("Invoice total does not equal subtotal plus tax."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Total amount/)).toBeInTheDocument();
    expect(screen.getByText(/"expected": "1180.00"/)).toBeInTheDocument();
  });
});
