import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

export default function PortfolioHistoryWidget() {
  const history = useAppStore((state) => state.portfolio?.history);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  if (!history || history.length === 0) return null;

  const chartW = 680;
  const chartH = 210;
  const rawMax = Math.max(...history.map((d) => d.value), 100000);
  const maxVal = Math.ceil(rawMax / 30000) * 30000;
  const yTicks = [1, 0.75, 0.5, 0.25, 0].map((r) => `$${Math.round((maxVal * r) / 1000)}k`);

  const points = history.map((item, idx) => {
    const x = (idx / Math.max(1, history.length - 1)) * chartW;
    const y = chartH - (item.value / maxVal) * (chartH - 20) - 10;
    return { x, y, ...item };
  });

  let linePath = `M ${points[0].x} ${points[0].y} `;
  points.forEach((pt, i) => {
    if (i === 0) return;
    const prev = points[i - 1];
    const cx = (prev.x + pt.x) / 2;
    linePath += `C ${cx} ${prev.y}, ${cx} ${pt.y}, ${pt.x} ${pt.y} `;
  });
  const areaPath = `${linePath} L ${chartW} ${chartH} L 0 ${chartH} Z`;

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Valeur du portefeuille dans le temps</h3>

      <div style={{ display: 'flex', gap: '12px', alignItems: 'stretch', height: '240px' }}>
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', fontSize: '11px', color: '#71717a', paddingBottom: '24px', textAlign: 'right', width: '36px' }}>
          {yTicks.map((t, i) => <span key={i}>{t}</span>)}
        </div>

        <div style={{ flex: 1, position: 'relative', display: 'flex', flexDirection: 'column' }}>
          <svg viewBox={`0 0 ${chartW} ${chartH}`} style={{ width: '100%', height: '210px', overflow: 'visible' }}>
            <defs>
              <linearGradient id="walletHistGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#3b82f6" stopOpacity="0.28" />
                <stop offset="100%" stopColor="#3b82f6" stopOpacity="0.0" />
              </linearGradient>
            </defs>

            {[0, 0.25, 0.5, 0.75, 1].map((ratio, idx) => (
              <line key={idx} x1={0} y1={ratio * (chartH - 10)} x2={chartW} y2={ratio * (chartH - 10)} stroke="#27272a" strokeDasharray="3 3" strokeWidth="1" />
            ))}

            <path d={areaPath} fill="url(#walletHistGrad)" />
            <path d={linePath} fill="none" stroke="#3b82f6" strokeWidth="2.5" />

            {hoveredIdx !== null && points[hoveredIdx] && (
              <>
                <line x1={points[hoveredIdx].x} y1={0} x2={points[hoveredIdx].x} y2={chartH} stroke="#e4e4e7" strokeWidth="1" />
                <circle cx={points[hoveredIdx].x} cy={points[hoveredIdx].y} r="5" fill="#3b82f6" stroke="#fafafa" strokeWidth="2" />
              </>
            )}

            {points.map((pt, idx) => (
              <rect
                key={pt.month}
                x={pt.x - chartW / (points.length * 2)}
                y={0}
                width={chartW / points.length}
                height={chartH}
                fill="transparent"
                style={{ cursor: 'pointer' }}
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
              />
            ))}
          </svg>

          {hoveredIdx !== null && points[hoveredIdx] && (
            <div style={{
              position: 'absolute',
              left: `calc(${Math.min(80, (hoveredIdx / Math.max(1, points.length - 1)) * 100)}% + 10px)`,
              top: `${Math.max(12, (points[hoveredIdx].y / chartH) * 180 - 6)}px`,
              backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px',
              padding: '10px 14px', pointerEvents: 'none', zIndex: 10, boxShadow: '0 8px 24px rgba(0,0,0,0.85)'
            }}>
              <div style={{ fontSize: '12px', color: '#fafafa', marginBottom: '4px' }}>{points[hoveredIdx].month}</div>
              <div style={{ fontSize: '12px', fontWeight: 'bold', color: '#3b82f6' }}>
                ${Math.round(points[hoveredIdx].value).toLocaleString('fr-FR')}
              </div>
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: '#71717a', marginTop: '8px' }}>
            {history.map((d) => <span key={d.month}>{d.month}</span>)}
          </div>
        </div>
      </div>
    </div>
  );
}