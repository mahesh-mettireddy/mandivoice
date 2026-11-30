import type { ReactNode } from "react";

const paths: Record<string, ReactNode> = {
  talk: <><rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 10v1a7 7 0 0 0 14 0v-1M12 18v4m-3 0h6" /></>,
  market: <><path d="M3 3v18h18M6 15l5-5 4 3 6-7m-5 0h5v5" /></>,
  deals: <path d="M3 7h17m-4-4 4 4-4 4M21 17H4m4-4-4 4 4 4" />,
  history: <><path d="M4 11a8 8 0 1 1 2 7M4 5v6h6m2-4v5l3 2" /></>,
  account: <><circle cx="12" cy="8" r="4" /><path d="M4 21v-1a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v1" /></>,
  brand: <path d="M2 12h3l2-5 3 11 3-15 3 17 2-8h4" />,
  leaf: <path d="M5 19c0-8 5-13 14-14-1 9-6 14-14 14Zm0 0 7-7" />,
  scale: <><path d="M12 3v18M5 21h14M5 8h14" /><path d="m5 8-3 6a3 3 0 0 0 6 0L5 8Zm14 0-3 6a3 3 0 0 0 6 0l-3-6Z" /></>,
  ear: <><path d="M7 9a5 5 0 0 1 10 0c0 3-3 4-3 7a3 3 0 0 1-5.6 1.5" /><path d="M10 9a2 2 0 0 1 4 0" /></>,
  chip: <><rect x="6" y="6" width="12" height="12" rx="2" /><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4" /></>,
  key: <><circle cx="8" cy="15" r="4" /><path d="m11 12 9-9m-3 3 3 3m-6 0 2 2" /></>,
  receipt: <><path d="M6 2h12v20l-3-2-3 2-3-2-3 2V2Z" /><path d="M9 7h6M9 11h6M9 15h4" /></>,
  check: <path d="M5 12.5l4.2 4.2L19 7" />,
  sprout: <><path d="M12 21v-9" /><path d="M12 12C12 7 8 5 4 5c0 4 3 7 8 7Zm0 0c0-4 3-7 8-7 0 4-3 7-8 7" /></>,
  arrow: <path d="M5 12h14m-6-6 6 6-6 6" />,
  stop: <rect x="7" y="7" width="10" height="10" rx="1" fill="currentColor" />,
  speaking: <path d="M3 9v6h4l5 4V5L7 9H3m13 0a4 4 0 0 1 0 6m2-9a8 8 0 0 1 0 12" />,
};

export default function Icon({ name, size = 22 }: { name: string; size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}
