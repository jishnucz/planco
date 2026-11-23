import { useEffect, useRef, useState } from "react";
import { authedBlobUrl } from "../api";

export /** The plan's ground floor as a small picture, loaded when the card scrolls into view. */
function PlanThumb({ id, revision }: { id: string; revision: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let made = "";
    const io = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) {
        io.disconnect();
        authedBlobUrl(`/api/projects/${id}/thumbnail.svg?r=${revision}`).then((u) => { made = u; setUrl(u); }).catch(() => undefined);
      }
    });
    io.observe(el);
    return () => { io.disconnect(); if (made) URL.revokeObjectURL(made); };
  }, [id, revision]);
  return <div ref={ref} className="dash-thumb">{url ? <img src={url} alt="" /> : null}</div>;
}
