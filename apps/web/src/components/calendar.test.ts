import { describe, expect, it } from "vitest";
import { monthGrid } from "./calendar";

describe("content calendar month grid", () => {
  it("returns 6 Monday-first weeks covering the month", () => {
    const days = monthGrid(2026, 11); // December 2026 starts on a Tuesday
    expect(days).toHaveLength(42);
    expect(days[0].getDay()).toBe(1);
    expect(days[0].getDate()).toBe(30); // Mon 30 Nov
    expect(days[1].getMonth()).toBe(11);
    expect(days[1].getDate()).toBe(1);
  });
});
