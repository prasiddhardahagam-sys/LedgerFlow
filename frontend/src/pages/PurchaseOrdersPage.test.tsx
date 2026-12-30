import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  getPurchaseOrder,
  listPurchaseOrders,
  listVendors,
} from "../services/api";
import {
  makePurchaseOrderDetail,
  makePurchaseOrderSummary,
  makeVendor,
} from "../test/fixtures";
import { PurchaseOrdersPage } from "./PurchaseOrdersPage";

vi.mock("../services/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/api")>();
  return {
    ...actual,
    listPurchaseOrders: vi.fn(),
    getPurchaseOrder: vi.fn(),
    listVendors: vi.fn(),
  };
});

const mockedList = vi.mocked(listPurchaseOrders);
const mockedDetail = vi.mocked(getPurchaseOrder);
const mockedVendors = vi.mocked(listVendors);

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/purchase-orders"]}>
        <Routes>
          <Route path="/purchase-orders" element={<PurchaseOrdersPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("PurchaseOrdersPage", () => {
  beforeEach(() => {
    mockedList.mockReset();
    mockedDetail.mockReset();
    mockedVendors.mockReset();
  });

  it("loads POs, auto-selects the first PO, and shows balances and vendor info", async () => {
    mockedList.mockResolvedValue({
      items: [makePurchaseOrderSummary()],
      total: 1,
    });
    mockedDetail.mockResolvedValue(makePurchaseOrderDetail());
    mockedVendors.mockResolvedValue({ items: [makeVendor()], total: 1 });

    renderPage();

    expect(await screen.findByText("Line items and balances")).toBeInTheDocument();
    expect(screen.getAllByText("PO-2026-001").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Cloud hosting - April")).toBeInTheDocument();
    expect(screen.getByText(/Tax ID 27ABCDE1234F1Z5/)).toBeInTheDocument();
    expect(screen.getByText("No consumption yet")).toBeInTheDocument();
    await waitFor(() => expect(mockedDetail).toHaveBeenCalledWith(1));
    expect(mockedVendors).toHaveBeenCalledTimes(1);
  });

  it("shows an empty state when there are no purchase orders", async () => {
    mockedList.mockResolvedValue({ items: [], total: 0 });
    mockedVendors.mockResolvedValue({ items: [], total: 0 });

    renderPage();

    expect(await screen.findByText("No purchase orders yet")).toBeInTheDocument();
    expect(mockedDetail).not.toHaveBeenCalled();
  });
});
