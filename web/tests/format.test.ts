import { describe, expect, it } from "vitest";

import { closingLabel, count, daysLeft, groupIN, inr, monthLabel, money } from "@/lib/format";

describe("Indian number formatting", () => {
  it("groups digits the Indian way", () => {
    expect(groupIN(165197)).toBe("1,65,197");
    expect(groupIN(12345678)).toBe("1,23,45,678");
  });
  it("formats lakh and crore compactly", () => {
    expect(inr(480000)).toBe("₹4.8 L");
    expect(inr(24000000)).toBe("₹2.4 Cr");
    expect(inr(18975000000)).toBe("₹1898 Cr");
    expect(inr(5000)).toBe("₹5,000");
    expect(inr(100000)).toBe("₹1 L");
  });
  it("uses a fallback for missing values", () => {
    expect(inr(null)).toBe("Refer docs");
    expect(inr(undefined, { fallback: "—" })).toBe("—");
    expect(count(null)).toBe("—");
  });
  it("formats non-INR currency", () => {
    expect(money(1500000, "USD")).toBe("$1,500,000");
    expect(money(null, "USD")).toBe("Not stated");
  });
});

describe("deadlines", () => {
  const now = new Date("2026-11-28T06:00:00Z");
  it("computes days left", () => {
    expect(daysLeft("2026-11-30T06:00:00", now)).toBe(2);
    expect(daysLeft(null, now)).toBeNull();
  });
  it("labels urgency", () => {
    expect(closingLabel("2026-11-29T10:00:00", now).tone).toBe("danger");
    expect(closingLabel("2026-12-04T10:00:00", now).tone).toBe("warn");
    expect(closingLabel("2026-12-20T10:00:00", now).tone).toBe("ok");
    expect(closingLabel("2026-11-01T10:00:00", now).text).toMatch(/^Closed/);
  });
  it("labels months", () => {
    expect(monthLabel("2026-03")).toMatch(/Mar/);
  });
});
