export type PixelIconName = "invoice" | "check" | "alert" | "reject";

const PATTERNS: Record<PixelIconName, string[]> = {
  invoice: [
    "..111111..",
    ".10000001.",
    ".10000001.",
    ".10111101.",
    ".10000001.",
    ".10111101.",
    ".10000001.",
    ".10000001.",
    ".11111111.",
    "..........",
  ],
  check: [
    "..........",
    "........11",
    ".......111",
    "......111.",
    ".....111..",
    ".11.111...",
    ".11111....",
    "..111.....",
    "...1......",
    "..........",
  ],
  alert: [
    "....11....",
    "....11....",
    "...1111...",
    "...1001...",
    "..110011..",
    "..100001..",
    ".11000011.",
    ".10000001.",
    ".10111101.",
    ".11111111.",
  ],
  reject: [
    "..........",
    ".11....11.",
    ".111..111.",
    "..111111..",
    "...1111...",
    "...1111...",
    "..111111..",
    ".111..111.",
    ".11....11.",
    "..........",
  ],
};

export function PixelIcon({
  name,
  className = "h-5 w-5",
}: {
  name: PixelIconName;
  className?: string;
}) {
  const rows = PATTERNS[name];
  const columns = rows[0].length;

  return (
    <svg
      viewBox={`0 0 ${columns} ${rows.length}`}
      className={className}
      fill="currentColor"
      shapeRendering="crispEdges"
      aria-hidden="true"
      focusable="false"
    >
      {rows.flatMap((row, y) =>
        Array.from(row).map((cell, x) =>
          cell === "1" ? (
            <rect key={`${x}-${y}`} x={x} y={y} width="1.04" height="1.04" />
          ) : null,
        ),
      )}
    </svg>
  );
}
