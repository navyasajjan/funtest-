/** Every status in the app is a soft pill with a word: color never carries meaning alone. */
export type Tone = "pass" | "fail" | "warn" | "info" | "idle";

export function Pill({ tone, children, live = false, title }: { tone: Tone; children: React.ReactNode; live?: boolean; title?: string }) {
  return <span className={`pill pill-${tone}${live ? " pill-live" : ""}`} title={title}>{children}</span>;
}
