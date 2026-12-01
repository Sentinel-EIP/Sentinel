import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

export default function MonthlyPnlWidget() {
  const monthlyPnl = useAppStore((state) => state.analytics?.monthlyPnl);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  if (!monthlyPnl || monthlyPnl.length === 0) return null;

  const maxAbs = Math.max(...monthlyPnl.map((d) => Math.abs(d.value)), 2000);
  const topScale = Math.ceil(maxAbs / 2000) * 2000;
  const yTicks = [
    `$${Math.round(topScale / 1000)}k`,
    `$${Math.round((topScale * 0.66) / 1000)}k`,
    `$${Math.round((topScale * 0.33) / 1000)}k`,
    '$0k',
    `$-${Math.round((topScale * 0.33) / 1000)}k`,
  ];

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>P&L mensuel</h3>

      <div style={{ display: 'flex', gap: '12px', alignItems: 'stretch', height: '240px' }}>
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', fontSize: '11px', color: '#71717a', paddingBottom: '24px', textAlign: 'right', width: '32px' }}>
          {yTicks.map((t, i) => <span key={i}>{t}</span>)}
        </div>

        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', position: 'relative' }}>
          <div style={{ flex: 1, display: 'grid', gridTemplateColumns: `repeat(${monthlyPnl.length}, 1fr)`, gap: '6px', alignItems: 'center', position: 'relative', borderBottom: '1px solid #27272a' }}>
            {monthlyPnl.map((item, idx) => {
              const isPos = item.value >= 0;
              const heightPct = Math.min(72, (Math.abs(item.value) / topScale) * 75);
              const barColor = isPos ? '#22c55e' : '#f87171';
              
              return (
                <div
                  key={item.month}
                  onMouseEnter={() => setHoveredIdx(idx)}
                  onMouseLeave={() => setHoveredIdx(null)}
                  style={{
                    height: '100%', position: 'relative', cursor: 'pointer',
                    backgroundColor: hoveredIdx === idx ? 'rgba(255,255,255,0.12)' : 'transparent',
                    borderRadius: '4px'
                  }}
                >
                  <div style={{
                    position: 'absolute',
                    left: '10%', right: '10%',
                    bottom: isPos ? '25%' : `calc(25% - ${heightPct}%)`,
                    height: `${Math.max(4, heightPct)}%`,
                    backgroundColor: barColor,
                    borderRadius: isPos ? '3px 3px 0 0' : '0 0 3px 3px',
                  }} />
                </div>
              );
            })}

            {hoveredIdx !== null && monthlyPnl[hoveredIdx] && (
              <div style={{
                position: 'absolute',
                left: `${Math.min(68, (hoveredIdx / monthlyPnl.length) * 100)}%`,
                top: '20%',
                backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px',
                padding: '8px 12px', pointerEvents: 'none', zIndex: 10
              }}>
                <div style={{ fontSize: '12px', color: '#fafafa', marginBottom: '4px' }}>{monthlyPnl[hoveredIdx].month}</div>
                <div style={{ fontSize: '12px', fontWeight: 'bold', color: monthlyPnl[hoveredIdx].value >= 0 ? '#4ade80' : '#f87171' }}>
                  {monthlyPnl[hoveredIdx].value >= 0 ? '+' : ''}${monthlyPnl[hoveredIdx].value}
                </div>
              </div>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: `repeat(${monthlyPnl.length}, 1fr)`, fontSize: '10px', color: '#71717a', marginTop: '8px', textAlign: 'center' }}>
            {monthlyPnl.map((d) => <span key={d.month}>{d.month}</span>)}
          </div>
        </div>
      </div>
    </div>
  );
}