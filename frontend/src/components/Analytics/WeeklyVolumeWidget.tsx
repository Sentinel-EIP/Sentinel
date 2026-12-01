import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

export default function WeeklyVolumeWidget() {
  const weeklyVolume = useAppStore((state) => state.analytics?.weeklyVolume);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  if (!weeklyVolume || weeklyVolume.length === 0) return null;

  const rawMax = Math.max(...weeklyVolume.map((w) => w.volume), 15000);
  const maxVol = Math.ceil(rawMax / 15000) * 15000;
  const yTicks = [1, 0.75, 0.5, 0.25, 0].map((r) => `$${Math.round((maxVol * r) / 1000)}k`);

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Volume de trading hebdomadaire</h3>

      <div style={{ display: 'flex', gap: '12px', alignItems: 'stretch', height: '200px' }}>
        <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', fontSize: '11px', color: '#71717a', paddingBottom: '24px', textAlign: 'right', width: '36px' }}>
          {yTicks.map((t, i) => <span key={i}>{t}</span>)}
        </div>

        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', position: 'relative' }}>
          <div style={{ flex: 1, display: 'grid', gridTemplateColumns: `repeat(${weeklyVolume.length}, 1fr)`, gap: '16px', alignItems: 'end', borderBottom: '1px solid #27272a', position: 'relative' }}>
            {weeklyVolume.map((item, idx) => {
              const hPct = Math.min(95, (item.volume / maxVol) * 100);
              return (
                <div
                  key={item.day}
                  onMouseEnter={() => setHoveredIdx(idx)}
                  onMouseLeave={() => setHoveredIdx(null)}
                  style={{
                    height: '100%', display: 'flex', alignItems: 'flex-end', justifyContent: 'center',
                    backgroundColor: hoveredIdx === idx ? 'rgba(255,255,255,0.12)' : 'transparent',
                    borderRadius: '6px', cursor: 'pointer', padding: '0 8px'
                  }}
                >
                  <div style={{ width: '100%', height: `${hPct}%`, backgroundColor: '#3b82f6', borderRadius: '4px 4px 0 0' }} />
                </div>
              );
            })}

            {hoveredIdx !== null && weeklyVolume[hoveredIdx] && (
              <div style={{
                position: 'absolute',
                left: `${Math.min(72, (hoveredIdx / weeklyVolume.length) * 100 + 8)}%`,
                top: '12%',
                backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px',
                padding: '10px 14px', pointerEvents: 'none', zIndex: 10, boxShadow: '0 8px 24px rgba(0,0,0,0.85)'
              }}>
                <div style={{ fontSize: '12px', color: '#fafafa', marginBottom: '4px' }}>{weeklyVolume[hoveredIdx].day}</div>
                <div style={{ fontSize: '12px', fontWeight: 'bold', color: '#60a5fa', marginBottom: '2px' }}>${weeklyVolume[hoveredIdx].volume.toLocaleString('en-US')}</div>
                <div style={{ fontSize: '11px', color: '#a1a1aa' }}>{weeklyVolume[hoveredIdx].trades} trades</div>
              </div>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: `repeat(${weeklyVolume.length}, 1fr)`, fontSize: '11px', color: '#71717a', marginTop: '8px', textAlign: 'center' }}>
            {weeklyVolume.map((d) => <span key={d.day}>{d.day}</span>)}
          </div>
        </div>
      </div>
    </div>
  );
}