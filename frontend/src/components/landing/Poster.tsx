// Static stand-in for the 3D scene: shown while it loads, without WebGL, or if it fails.
// Same idea in SVG: drifting pages, a few of them lit with amber evidence lines.

const PAGES = [
  { x: 8, y: 18, r: -14, s: 0.8, lit: false },
  { x: 22, y: 62, r: 9, s: 0.65, lit: false },
  { x: 35, y: 30, r: -4, s: 1, lit: true },
  { x: 48, y: 70, r: 12, s: 0.7, lit: false },
  { x: 58, y: 22, r: 6, s: 0.9, lit: true },
  { x: 70, y: 58, r: -10, s: 1.05, lit: true },
  { x: 84, y: 26, r: 15, s: 0.6, lit: false },
  { x: 90, y: 72, r: -6, s: 0.75, lit: false },
  { x: 14, y: 84, r: 4, s: 0.55, lit: false },
];

export function Poster() {
  return (
    <svg
      aria-hidden
      className="absolute inset-0 h-full w-full"
      viewBox="0 0 100 100"
      preserveAspectRatio="xMidYMid slice"
    >
      <defs>
        <radialGradient id="poster-vignette" cx="50%" cy="45%" r="70%">
          <stop offset="0%" stopColor="#0b0b0c" stopOpacity="0" />
          <stop offset="100%" stopColor="#0b0b0c" stopOpacity="0.95" />
        </radialGradient>
      </defs>
      {PAGES.map((p, i) => (
        <g
          key={i}
          transform={`translate(${p.x} ${p.y}) rotate(${p.r}) scale(${p.s})`}
          opacity={p.lit ? 0.95 : 0.22}
        >
          <rect x={-4.2} y={-5.9} width={8.4} height={11.8} fill="#ede8df" />
          {[0, 1, 2, 3, 4, 5, 6].map((l) => (
            <rect
              key={l}
              x={-3.2}
              y={-3.6 + l * 1.25}
              width={2.6 + ((i * 7 + l * 3) % 5) * 0.75}
              height={0.42}
              fill={p.lit && l % 3 === 1 ? "#ff9f1c" : "#0b0b0c"}
              opacity={p.lit && l % 3 === 1 ? 1 : 0.28}
            />
          ))}
        </g>
      ))}
      <rect width="100" height="100" fill="url(#poster-vignette)" />
    </svg>
  );
}
