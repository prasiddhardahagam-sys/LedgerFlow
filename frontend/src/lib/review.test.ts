import { describe, expect, it } from "vitest";

import { makeInvoiceDetail } from "../test/fixtures";
import { blockingFeedback, buildCorrections, buildDraft } from "./review";

describe("review draft and corrections", () => {
  it("builds a draft from the current invoice fields and line items", () => {
    const invoice = makeInvoiceDetail();
    const draft = buildDraft(invoice);

    expect(draft.vendor_name).toBe("Acme Supplies Pvt Ltd");
    expect(draft.invoice_date).toBe("2026-04-05");
    expect(draft.total_amount).toBe("1180.00");
    expect(draft.line_items).toEqual([
      {
        key: "line-0",
        description: "Cloud hosting - April",
        quantity: "1",
        unit_price: "1000.00",
        total: "1000.00",
      },
    ]);
  });

  it("returns no corrections when nothing changed", () => {
    const invoice = makeInvoiceDetail();
    const result = buildCorrections(invoice, buildDraft(invoice));
    expect(result).toEqual({ corrections: null, error: null });
  });

  it("sends only changed fields and trims text values", () => {
    const invoice = makeInvoiceDetail();
    const draft = buildDraft(invoice);
    draft.vendor_name = "  Acme Supplies Private Limited  ";
    draft.total_amount = "1190.00";
    draft.invoice_date = "2026-04-06";

    const result = buildCorrections(invoice, draft);
    expect(result.error).toBeNull();
    expect(result.corrections).toEqual({
      vendor_name: "Acme Supplies Private Limited",
      invoice_date: "2026-04-06",
      total_amount: 1190,
    });
  });

  it("replaces line items when any line changes and supports adding a line", () => {
    const invoice = makeInvoiceDetail();
    const draft = buildDraft(invoice);
    draft.line_items[0].quantity = "2";
    draft.line_items.push({
      key: "new-line-1",
      description: "Priority support",
      quantity: "1",
      unit_price: "150",
      total: "150",
    });

    const result = buildCorrections(invoice, draft);
    expect(result.error).toBeNull();
    expect(result.corrections).toEqual({
      line_items: [
        {
          description: "Cloud hosting - April",
          quantity: 2,
          unit_price: 1000,
          total: 1000,
        },
        {
          description: "Priority support",
          quantity: 1,
          unit_price: 150,
          total: 150,
        },
      ],
    });
  });

  it("rejects negative amounts and malformed dates", () => {
    const invoice = makeInvoiceDetail();
    const negative = buildDraft(invoice);
    negative.subtotal = "-10";
    expect(buildCorrections(invoice, negative)).toEqual({
      corrections: null,
      error: "Subtotal cannot be negative.",
    });

    const badDate = buildDraft(invoice);
    badDate.due_date = "05/05/2026";
    expect(buildCorrections(invoice, badDate)).toEqual({
      corrections: null,
      error: "Dates must use the YYYY-MM-DD format.",
    });

    const badLine = buildDraft(invoice);
    badLine.line_items[0].quantity = "abc";
    expect(buildCorrections(invoice, badLine)).toEqual({
      corrections: null,
      error: "Line 1 quantity must be a valid number.",
    });
  });

  it("extracts blocking finding messages from API error details", () => {
    const feedback = blockingFeedback({
      details: {
        review_blocking_findings: [
          { message: "Invoice total does not equal subtotal plus tax." },
        ],
        review_overrideable_findings: [
          { message: "Vendor name is a close but non-exact match." },
        ],
      },
    });
    expect(feedback).toEqual({
      title: "Approval is blocked by remaining findings",
      messages: [
        "Invoice total does not equal subtotal plus tax.",
        "Vendor name is a close but non-exact match.",
      ],
    });
    expect(blockingFeedback(new Error("plain error"))).toBeNull();
  });
});
