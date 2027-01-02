import type { ReactNode } from 'react'

const SHAPES: Record<string, ReactNode> = {
  check: <path d="m4 10.5 4 4 8-9" />,
  warning: (
    <>
      <path d="M10 3 2.5 16.5h15z" />
      <path d="M10 8v4M10 14.2v.3" />
    </>
  ),
  cross: <path d="m5 5 10 10M15 5 5 15" />,
  question: (
    <>
      <path d="M7 7.5a3 3 0 1 1 4.3 2.7c-.9.5-1.3 1-1.3 2" />
      <path d="M10 15v.3" />
    </>
  ),
  wait: (
    <>
      <circle cx="10" cy="10" r="7" />
      <path d="M10 6v4.3l2.8 1.7" />
    </>
  ),
  none: <path d="M4.5 10h11" />,
  undo: <path d="M7.5 4 4 7.5 7.5 11M4 7.5h7.5a4.3 4.3 0 0 1 0 8.5H8" />,
  redo: <path d="M12.5 4 16 7.5 12.5 11M16 7.5H8.5a4.3 4.3 0 0 0 0 8.5H12" />,
  down: <path d="m5.5 8 4.5 4.5L14.5 8" />,
  export: <path d="M10 3v9M6.5 8.5 10 12l3.5-3.5M4 13v3.5h12V13" />,
  report: <path d="M5 2.5h7l3 3v12H5zM7.5 9h5M7.5 12h5M7.5 6h2" />,
  settings: (
    <>
      <path d="M3 6h7M14 6h3M3 14h3M10 14h7" />
      <circle cx="12" cy="6" r="2" />
      <circle cx="8" cy="14" r="2" />
    </>
  ),
  feedback: <path d="M3 4h14v9.5H9L5.5 17v-3.5H3z" />,
  send: <path d="M3 10h13M11 5l5 5-5 5" />,
  lock: (
    <>
      <rect x="4.5" y="9" width="11" height="8" rx="1" />
      <path d="M7 9V6.5a3 3 0 0 1 6 0V9" />
    </>
  ),
  part: <path d="M4 3v14h13v-4H8V3zM8 7l5 6" />,
  stress: <path d="M3 16h14M4.5 13V9.5M8.2 13V7M11.9 13V4M15.5 13V8" />,
  bending: <path d="M3 4v12M3 7c6 0 10 2 13.5 7M3 10.5c5 0 8 1.5 11 5.5" />,
  print: <path d="M3 16.5h14M5 13.5h10M5 11h10M5 8.5h10M10 2v3.5M8.5 4 10 5.7 11.5 4" />,
  cut: <path d="M3 5h6v10H3zM11 3v14M13 5h4M13 15h4M17 5v10" strokeDasharray="0" />,
  compare: (
    <>
      <rect x="3" y="3" width="10" height="10" strokeDasharray="2.2 2" />
      <rect x="7.5" y="7.5" width="9.5" height="9.5" />
    </>
  ),
  ruler: <path d="M2.5 7h15v6h-15zM6 7v2.5M9 7v3.5M12 7v2.5M15 7v3.5" />,
  size: (
    <>
      <rect x="2.5" y="5" width="15" height="10" rx="1.5" />
      <path d="M5 9h3M5 12h8" />
    </>
  ),
  home: <path d="M3 7.5V3h4.5M12.5 3H17v4.5M17 12.5V17h-4.5M7.5 17H3v-4.5" />,
  lighter: <path d="M10 3v12M6 11l4 4 4-4M4 17.5h12" />,
  stop: <rect x="5" y="5" width="10" height="10" />,
  close: <path d="m5 5 10 10M15 5 5 15" />,
  flip: <path d="M6 4 3 7l3 3M3 7h14M14 10l3 3-3 3M17 13H3" />,
  save: <path d="M3.5 3.5h10l3 3v10h-13zM6.5 3.5v4h6v-4M6.5 16.5v-5h7v5" />,
  edit: <path d="M4 16l.8-3.6L13.3 4l2.7 2.7-8.4 8.5zM11.3 6l2.7 2.7" />,
  copy: <path d="M7 7h9.5v9.5H7zM13 7V3.5H3.5V13H7" />,
  trash: <path d="M3.5 5.5h13M8 5.5V3h4v2.5M5 5.5l.8 11.5h8.4L15 5.5M8.3 9v4.5M11.7 9v4.5" />,
  search: (
    <>
      <circle cx="8.5" cy="8.5" r="5" />
      <path d="m12.3 12.3 4.7 4.7" />
    </>
  ),
  play: <path d="M6 4v12l10-6z" />,
}

/** These point along the line of text, so they turn around in Hebrew. */
const POINTS_ALONG = new Set(['undo', 'redo', 'send'])

export type IconName = keyof typeof SHAPES

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  return (
    <svg className={POINTS_ALONG.has(name) ? 'icon along' : 'icon'} width={size} height={size} viewBox="0 0 20 20" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  )
}

/** The mark: a speech bubble that holds a dimension line. */
export function Mark() {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
      <path d="M2 3h22v16H11l-5.5 5v-5H2z" fill="var(--tape)" />
      <path d="M6.5 7v8M19.5 7v8M7 11h12M10 8.5 7.2 11l2.8 2.5M16 8.5l2.8 2.5L16 13.5" fill="none" stroke="#1c1a12" strokeWidth="1.7" />
    </svg>
  )
}
