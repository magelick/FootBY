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
  teamId: string | null;
  selectTeam: (id: string | null) => void;
}>((set) => ({
  role: preference(),
  teamId: (() => {
    try {
      return localStorage.getItem("footby-team");
    } catch {
      return null;
    }
  })(),
  selectTeam: (teamId) => {
    try {
      if (teamId) localStorage.setItem("footby-team", teamId);
      else localStorage.removeItem("footby-team");
    } catch {
      /* Storage optional. */
    }
    set({ teamId });
  },
  setRole: (role) => {
    try {
      localStorage.setItem("footby-workspace", role);
    } catch {
      /* Storage may be disabled. */
    }
    set({ role });
  },
}));
