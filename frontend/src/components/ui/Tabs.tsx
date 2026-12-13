import { useRef, type KeyboardEvent } from "react";

export interface TabDef<K extends string> { key: K; label: string; count?: number }

/** Accessible tabs: arrow keys move between them (WAI-ARIA tabs pattern). */
export function Tabs<K extends string>({ tabs, value, onChange, label }: { tabs: TabDef<K>[]; value: K; onChange: (k: K) => void; label: string }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  function onKey(e: KeyboardEvent, i: number) {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    const n = (i + d + tabs.length) % tabs.length;
    onChange(tabs[n].key);
    refs.current[n]?.focus();
  }
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button key={t.key} ref={(el) => { refs.current[i] = el; }} role="tab" className="tab" aria-selected={t.key === value}
                tabIndex={t.key === value ? 0 : -1} onClick={() => onChange(t.key)} onKeyDown={(e) => onKey(e, i)}>
          {t.label}{t.count != null && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}
