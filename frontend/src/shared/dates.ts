export const today = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Minsk" }).format(
    new Date(),
  );
export function age(birth: string | null, on = today()) {
  if (!birth || Number.isNaN(Date.parse(birth)) || birth > on) return null;
  const b = birth.split("-").map(Number),
    d = on.split("-").map(Number);
  return d[0] - b[0] - (d[1] < b[1] || (d[1] === b[1] && d[2] < b[2]) ? 1 : 0);
}
