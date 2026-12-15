import { create } from "zustand";
import type { Role } from "../shared/api";
// Persist only the preferred workspace. User, teams, children and permissions stay in Query memory.
function preference(): Role {
  try {
    return localStorage.getItem("footby-workspace") === "parent"
      ? "parent"
      : "coach";
  } catch {
    return "coach";
  }
}
export const useContext = create<{
  role: Role;
  setRole: (role: Role) => void;
}>((set) => ({
  role: preference(),
  setRole: (role) => {
    try {
      localStorage.setItem("footby-workspace", role);
    } catch {
      /* Storage may be disabled. */
    }
    set({ role });
  },
}));
