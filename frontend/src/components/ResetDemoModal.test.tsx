import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ResetDemoModal } from "./ResetDemoModal";
import { ApiError, resetDemoData } from "../services/api";

vi.mock("../services/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/api")>();
  return {
    ...actual,
    resetDemoData: vi.fn(),
  };
});

function renderModal(onClose = vi.fn()) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ResetDemoModal open onClose={onClose} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { onClose };
}

describe("ResetDemoModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("requires a password before clearing and submits the entered password", async () => {
    vi.mocked(resetDemoData).mockResolvedValue({
      status: "reset",
      confirmed: "RESET",
      cleared: { invoices: 2 },
      preserved: { vendors: 5, purchase_orders: 6 },
    });
    const { onClose } = renderModal();
    const user = userEvent.setup();

    const clearButton = screen.getByRole("button", { name: /clear demo data/i });
    expect(clearButton).toBeDisabled();

    await user.type(screen.getByLabelText(/demo reset password/i), "reset-secret");
    expect(clearButton).toBeEnabled();
    await user.click(clearButton);

    await waitFor(() => expect(resetDemoData).toHaveBeenCalledWith("reset-secret"));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("shows the server error and keeps the dialog open on failure", async () => {
    vi.mocked(resetDemoData).mockRejectedValue(
      new ApiError("The demo reset password is incorrect.", {
        status: 403,
        code: "INVALID_DEMO_RESET_TOKEN",
      }),
    );
    const { onClose } = renderModal();
    const user = userEvent.setup();

    await user.type(screen.getByLabelText(/demo reset password/i), "wrong");
    await user.click(screen.getByRole("button", { name: /clear demo data/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The demo reset password is incorrect.",
    );
    expect(onClose).not.toHaveBeenCalled();
  });
});
