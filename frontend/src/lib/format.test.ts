import { describe, expect, it } from "vitest";

import {
  clampPercent,
  formatBytes,
  formatConfidence,
  formatDuration,
  formatMoney,
  formatNumber,
  toDateInput,
  toNumber,
} from "./format";
import { fileValidationError } from "./labels";

describe("format helpers", () => {
  it("formats INR money with two decimals and graceful missing values", () => {
    expect(formatMoney("1234.5", "INR")).toMatch(/1,234\.50/);
    expect(formatMoney(0, "USD")).toMatch(/0\.00/);
    expect(formatMoney(null)).toBe("—");
    expect(formatMoney("not-a-number")).toBe("—");
  });

  it("formats numbers, byte sizes, confidence, and durations", () => {
    expect(formatNumber("1234.567", 2)).toBe("1,234.57");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(10 * 1024 * 1024)).toBe("10 MB");
    expect(formatConfidence(0.934)).toBe("93%");
    expect(formatConfidence(93)).toBe("93%");
    expect(formatDuration(250)).toBe("250 ms");
    expect(formatDuration(1500)).toBe("1.50 s");
    expect(formatDuration(62_000)).toBe("1m 2s");
  });

  it("converts numeric values and clamps percentages", () => {
    expect(toNumber("42.5")).toBe(42.5);
    expect(toNumber("")).toBeNull();
    expect(toNumber("abc")).toBeNull();
    expect(clampPercent(120)).toBe(100);
    expect(clampPercent(-5)).toBe(0);
    expect(toDateInput("2026-04-05T00:00:00Z")).toBe("2026-04-05");
  });
});

describe("fileValidationError", () => {
  it("accepts a non-empty PDF under 10 MB", () => {
    const file = new File(["%PDF-1.4 hello"], "invoice.pdf", { type: "application/pdf" });
    expect(fileValidationError(file)).toBeNull();
  });

  it("rejects non-PDF, empty, and oversized files", () => {
    expect(
      fileValidationError(new File(["hello"], "notes.txt", { type: "text/plain" })),
    ).toBe("Only PDF files are accepted.");
    expect(
      fileValidationError(new File([], "empty.pdf", { type: "application/pdf" })),
    ).toBe("This file is empty. Choose a PDF with invoice content.");
    expect(
      fileValidationError(
        new File([new Uint8Array(10 * 1024 * 1024 + 1)], "big.pdf", {
          type: "application/pdf",
        }),
      ),
    ).toBe("The PDF exceeds the 10 MB upload limit.");
    expect(fileValidationError(null)).toBe("Choose a PDF invoice to continue.");
  });
});
