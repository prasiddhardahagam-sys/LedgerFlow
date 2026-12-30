import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getReviewQueue } from "../services/api";
import { makeFinding, makeQueueItem } from "../test/fixtures";
import { ReviewQueuePage } from "./ReviewQueuePage";

vi.mock("../services/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/api")>();
  return {
    ...actual,
    getReviewQueue: vi.fn(),
  };
});

const mockedQueue = vi.mocked(getReviewQueue);

function renderQueue() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/review"]}>
        <Routes>
          <Route path="/review" element={<ReviewQueuePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const eligibleItem = makeQueueItem({
  id: 1,
  vendor_name: "Acme Supplies Pvt Ltd",
  invoice_number: "INV-2048",
});

const blockedItem = makeQueueItem({
  id: 2,
  vendor_name: "Beta Traders",
  invoice_number: "INV-3001",
  can_approve: false,
  review_overrideable_count: 0,
  hard_reject_count: 1,
  findings: [
    makeFinding({
      id: 2,
      code: "DUPLICATE_FILE",
      policy: "HARD_REJECT",
      severity: "CRITICAL",
      message: "Duplicate file hash detected.",
    }),
  ],
});

describe("ReviewQueuePage", () => {
  beforeEach(() => {
    mockedQueue.mockReset();
  });

  it("renders queue items with policy counts and review links", async () => {
    mockedQueue.mockResolvedValue({ items: [eligibleItem, blockedItem], total: 2 });
    renderQueue();

    expect(await screen.findByText("Acme Supplies Pvt Ltd")).toBeInTheDocument();
    expect(screen.getByText("Beta Traders")).toBeInTheDocument();
    expect(screen.getByText("1 overrideable")).toBeInTheDocument();
    expect(screen.getByText("1 hard reject")).toBeInTheDocument();
    expect(screen.getByText("Approval eligible")).toBeInTheDocument();
    expect(screen.getByText("Approval blocked")).toBeInTheDocument();
    expect(screen.getByText("Duplicate file hash detected.")).toBeInTheDocument();

    const reviewLinks = screen.getAllByRole("link", { name: /Review invoice/i });
    expect(reviewLinks).toHaveLength(2);
    expect(reviewLinks[0]).toHaveAttribute("href", "/review/1");
    expect(reviewLinks[1]).toHaveAttribute("href", "/review/2");
    expect(mockedQueue).toHaveBeenCalledTimes(1);
  });

  it("filters between eligible and blocked invoices", async () => {
    const user = userEvent.setup();
    mockedQueue.mockResolvedValue({ items: [eligibleItem, blockedItem], total: 2 });
    renderQueue();

    await screen.findByText("Acme Supplies Pvt Ltd");
    await user.click(screen.getByRole("button", { name: "Approval blocked 1" }));

    expect(screen.queryByText("Acme Supplies Pvt Ltd")).not.toBeInTheDocument();
    expect(screen.getByText("Beta Traders")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Approval eligible 1" }));

    expect(screen.getByText("Acme Supplies Pvt Ltd")).toBeInTheDocument();
    expect(screen.queryByText("Beta Traders")).not.toBeInTheDocument();
  });

  it("shows a friendly empty state when nothing needs review", async () => {
    mockedQueue.mockResolvedValue({ items: [], total: 0 });
    renderQueue();

    expect(await screen.findByText("Everything is reviewed")).toBeInTheDocument();
    expect(mockedQueue).toHaveBeenCalledTimes(1);
  });
});
