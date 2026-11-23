import { useRef, useState } from "react";

/** Two pictures of the same thing, one over the other: drag (or use the arrow keys) to compare them. */
export function BeforeAfter({ before, after, beforeLabel, afterLabel, label }: {
  before: string; after: string; beforeLabel: string; afterLabel: string; label: string;
}) {
  const [pos, setPos] = useState(50);
  const box = useRef<HTMLDivElement>(null);
  const move = (clientX: number) => {
    const r = box.current?.getBoundingClientRect();
    if (r) setPos(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)));
  };
  return (
    <div className="ba" ref={box} data-testid="before-after"
      onPointerDown={(e) => { (e.target as Element).setPointerCapture?.(e.pointerId); move(e.clientX); }}
      onPointerMove={(e) => { if (e.buttons) move(e.clientX); }}>
      <img src={after} alt={afterLabel} draggable={false} />
      <div className="ba-before" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}><img src={before} alt={beforeLabel} draggable={false} /></div>
      <span className="ba-tag left">{beforeLabel}</span><span className="ba-tag right">{afterLabel}</span>
      <div className="ba-handle" style={{ left: `${pos}%` }} role="slider" tabIndex={0} aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pos)}
        onKeyDown={(e) => { if (e.key === "ArrowLeft") setPos((p) => Math.max(0, p - 5)); if (e.key === "ArrowRight") setPos((p) => Math.min(100, p + 5)); }}>
        <span aria-hidden>‹ ›</span>
      </div>
    </div>
  );
}
