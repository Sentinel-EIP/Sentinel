import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

// Convertit un angle polaire en coordonnées cartésiennes SVG
function polarToCartesian(cx: number, cy: number, r: number, angleInDegrees: number) {
  const angleInRadians = ((angleInDegrees - 90) * Math.PI) / 180.0;
  return {
    x: cx + r * Math.cos(angleInRadians),
    y: cy + r * Math.sin(angleInRadians),
  };
}

// Génère uniquement l'arc SVG correspondant à la tranche [startAngle, endAngle]
function describeArc(cx: number, cy: number, r: number, startAngle: number, endAngle: number) {
  const safeEnd = Math.min(endAngle, startAngle + 359.99);
  const start = polarToCartesian(cx, cy, r, safeEnd);
  const end = polarToCartesian(cx, cy, r, startAngle);
  const largeArcFlag = safeEnd - startAngle <= 180 ? '0' : '1';
  return `M ${start.x} ${start.y} A ${r} ${r} 0 ${largeArcFlag} 0 ${end.x} ${end.y}`;
}

export default function PortfolioAllocationWidget() {
  const holdings = useAppStore((state) => state.portfolio?.holdings);
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  if (!holdings || holdings.length === 0) return null;

  const totalPct = holdings.reduce((acc, h) => acc + h.allocationPercent, 0) || 100;
  let currentAngle = 0;

  const slices = holdings.map((item) => {
    const sliceAngle = (item.allocationPercent / totalPct) * 360;
    const startAngle = currentAngle;
    const endAngle = currentAngle + sliceAngle;
    currentAngle = endAngle;
    return {
      ...item,
      startAngle,
      endAngle,
      pathD: describeArc(80, 80, 58, startAngle, endAngle),
    };
  });

  const hoveredItem = holdings.find((h) => h.id === hoveredId) ?? null;

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Allocation</h3>

      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '36px', position: 'relative' }}>
        {/* Donut SVG avec arcs indépendants */}
        <div style={{ position: 'relative', width: '160px', height: '160px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <svg width="160" height="160" viewBox="0 0 160 160">
            {slices.map((slice) => {
              const isHovered = hoveredId === slice.id;
              return (
                <path
                  key={slice.id}
                  d={slice.pathD}
                  fill="none"
                  stroke={slice.color}
                  strokeWidth={isHovered ? 24 : 20}
                  strokeLinecap="butt"
                  style={{
                    cursor: 'pointer',
                    transition: 'stroke-width 0.15s ease, opacity 0.15s ease',
                    opacity: hoveredId && !isHovered ? 0.55 : 1,
                    pointerEvents: 'stroke',
                  }}
                  onMouseEnter={() => setHoveredId(slice.id)}
                  onMouseLeave={() => setHoveredId(null)}
                />
              );
            })}
          </svg>

          {hoveredItem && (
            <div style={{
              position: 'absolute',
              backgroundColor: '#09090b',
              border: '1px solid #27272a',
              borderRadius: '10px',
              padding: '8px 12px',
              pointerEvents: 'none',
              zIndex: 20,
              boxShadow: '0 8px 24px rgba(0,0,0,0.9)',
              textAlign: 'center',
            }}>
              <div style={{ fontSize: '12px', fontWeight: 'bold', color: '#fafafa', marginBottom: '2px' }}>{hoveredItem.symbol}</div>
              <div style={{ fontSize: '11px', color: '#e4e4e7', fontFamily: 'monospace' }}>
                ${hoveredItem.valueUSD.toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </div>
              <div style={{ fontSize: '11px', color: hoveredItem.color, fontWeight: 'bold', marginTop: '2px' }}>
                {hoveredItem.allocationPercent.toFixed(1)}%
              </div>
            </div>
          )}
        </div>

        {/* Légende interactive */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', minWidth: '120px' }}>
          {holdings.map((item) => {
            const isHovered = hoveredId === item.id;
            return (
              <div
                key={item.id}
                onMouseEnter={() => setHoveredId(item.id)}
                onMouseLeave={() => setHoveredId(null)}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '16px',
                  cursor: 'pointer',
                  fontSize: '12px',
                  opacity: hoveredId && !isHovered ? 0.55 : 1,
                  transition: 'opacity 0.15s ease',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ width: '8px', height: '8px', borderRadius: '50%', backgroundColor: item.color, flexShrink: 0 }} />
                  <span style={{ color: isHovered ? '#fafafa' : '#e4e4e7', fontWeight: isHovered ? 'bold' : 500 }}>{item.symbol}</span>
                </div>
                <span style={{ color: isHovered ? '#fafafa' : '#71717a', fontFamily: 'monospace' }}>{item.allocationPercent.toFixed(1)}%</span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}