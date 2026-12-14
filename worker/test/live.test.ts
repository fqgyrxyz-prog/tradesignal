import { describe, expect, it } from "vitest";
import live from "../../collector/tests/fixtures/pi_live_20261214.json";
import { parseDoc } from "../src/frpi";

const docs = Object.fromEntries(live.results.map(parseDoc).filter(Boolean).map((d) => [d!.document_number, d!]));

describe("fast track agrees with the main track on the 2026-12-14 live titles", () => {
  it("marks information-collection notices low", () => {
    const low = Object.values(docs).filter((d) => d.relevance === "low").map((d) => d.document_number).sort();
    expect(low).toEqual(["2026-25309", "2026-25319", "2026-25321", "2026-25325"]);
  });
  it("no false 'investigation' on AD/CVD headings", () => {
    for (const n of ["2026-25274", "2026-25275", "2026-25276", "2026-25277", "2026-25372"]) {
      expect([docs[n].proceeding, docs[n].phase]).toEqual(["adcvd", null]);
    }
    expect(docs["2026-25318"].proceeding).toBe("section_337");
    expect(docs["2026-25552"].proceeding).toBe("section_232");
    expect(docs["2026-25274"].subject).toBe("Carbon and Certain Alloy Steel Wire Rod from Mexico");
  });
});
