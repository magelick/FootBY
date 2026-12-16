import { createHash } from "node:crypto";
import type { TestInfo } from "@playwright/test";
// Stable, distinct synthetic clients prevent unrelated test logins from sharing
// the real five-attempt/minute throttle; production throttling stays enabled.
export function syntheticAddress(info: TestInfo) {
  const hash = createHash("sha256").update(info.testId).digest("hex");
  return `2001:db8:${hash.slice(0, 4)}:${hash.slice(4, 8)}::1`;
}
