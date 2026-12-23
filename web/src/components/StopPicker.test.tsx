import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StopPicker } from "@/components/StopPicker";

const lma = { id: "place-lngmd", name: "Longwood Medical Area", kind: "station", town: "Boston", lat: 42.33, lon: -71.1, routes: ["E"] };
const bus = { id: "1508", name: "Huntington Ave @ Longwood Ave", kind: "stop", town: "Boston", lat: 42.33, lon: -71.1, routes: ["39"] };

afterEach(() => vi.unstubAllGlobals());

describe("StopPicker", () => {
  it("suggests stations and stops as you type and submits the chosen id", async () => {
    const fetchMock = vi.fn(async (_url: string) => ({ ok: true, json: async () => ({ data: [lma, bus] }) }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<form><StopPicker name="from" label="From" /></form>);
    const box = screen.getByRole("combobox");
    fireEvent.change(box, { target: { value: "longw" } });
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(2));
    expect(fetchMock.mock.calls[0][0]).toContain("kind=suggest&q=longw");
    expect(screen.getByText("39")).toBeInTheDocument(); // the stop's routes
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(box).toHaveValue("Huntington Ave @ Longwood Ave");
    expect(container.querySelector<HTMLInputElement>('input[name="from"]')!.value).toBe("1508");
  });

  it("offers the stops near you first, with walking minutes", async () => {
    const fetchMock = vi.fn(async (_url: string) => ({ ok: true, json: async () => ({ data: [{ ...lma, walk_minutes: 3, metres: 210 }] }) }));
    vi.stubGlobal("fetch", fetchMock);
    const geo = { getCurrentPosition: (ok: (p: { coords: { latitude: number; longitude: number } }) => void) => ok({ coords: { latitude: 42.33493, longitude: -71.1009 } }) };
    vi.stubGlobal("navigator", { ...navigator, geolocation: geo });
    const { container } = render(<form><StopPicker name="from" label="From" nearMe /></form>);
    await act(async () => {
      fireEvent.focus(screen.getByRole("combobox"));
    });
    await waitFor(() => expect(screen.getByText("Near you")).toBeInTheDocument());
    expect(fetchMock.mock.calls[0][0]).toContain("kind=nearby&lat=42.33493&lon=-71.10090");
    expect(screen.getByText(/3 min walk/)).toBeInTheDocument();
    fireEvent.mouseDown(screen.getByRole("option"));
    expect(container.querySelector<HTMLInputElement>('input[name="from"]')!.value).toBe("place-lngmd");
  });

  it("starts with a given place", () => {
    const { container } = render(<form><StopPicker name="to" label="To" initial={lma as never} /></form>);
    expect(screen.getByRole("combobox")).toHaveValue("Longwood Medical Area");
    expect(container.querySelector<HTMLInputElement>('input[name="to"]')!.value).toBe("place-lngmd");
  });
});
