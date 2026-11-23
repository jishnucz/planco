import { describe, expect, it } from "vitest";
import { profileProblems } from "./components/ProfilePage";
import type { Profile } from "./api";

const base: Profile = { email: "a@example.com", name: "Anil", phone: "", role: "owner", licence_no: "", office_address: "", company: "" };

describe("profile checks", () => {
  it("accepts a plain owner", () => expect(profileProblems(base)).toEqual({}));
  it("needs a name", () => expect(profileProblems({ ...base, name: "  " }).name).toBeTruthy());
  it("accepts Indian phone formats and rejects letters", () => {
    expect(profileProblems({ ...base, phone: "+91 94470 12345" })).toEqual({});
    expect(profileProblems({ ...base, phone: "call me" }).phone).toBeTruthy();
  });
  it("needs the licence number for those who sign drawings", () => {
    expect(profileProblems({ ...base, role: "engineer" }).licence_no).toBeTruthy();
    expect(profileProblems({ ...base, role: "licensee", licence_no: "KL-123" })).toEqual({});
  });
});
