import { useAppStore } from '../../store/useAppStore';

export default function SessionVolatilityWidget() {
  const data = useAppStore((state) => state.sessionVolatility);
  if (!data) return null;

  const curveW = 800;
  const curveH = 60;
  const points = data.hourlyCurve.map((val, idx) => {
    const x = (idx / Math.max(1, data.hourlyCurve.length - 1)) * curveW;
    const y = curveH - (val / 100) * (curveH - 12) - 6;
    return [x, y];
  });

  let pathD = `M ${points[0][0]} ${points[0][1]} `;
  points.forEach((pt, i) => {
    if (i === 0) return;
    const prev = points[i - 1];
    const cx = (prev[0] + pt[0]) / 2;
    pathD += `C ${cx} ${prev[1]}, ${cx} ${pt[1]}, ${pt[0]} ${pt[1]} `;
  });

  const currentHourPct = (data.currentHourDecimal / 24) * 100;

  return (
    <div style={{
      backgroundColor: '#18181b',
      border: '1px solid #27272a',
      borderRadius: '12px',
      padding: '24px',
      display: 'flex',
      flexDirection: 'column',
      gap: '20px',
      flexShrink: 0,
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div style={{ width: '36px', height: '36px', borderRadius: '8px', backgroundColor: 'rgba(37, 99, 235, 0.1)', border: '1px solid rgba(37, 99, 235, 0.25)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" strokeWidth="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
          </div>
          <div>
            <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Volatilité par session</h3>
            <span style={{ fontSize: '12px', color: '#71717a' }}>Activité typique sur 24 heures</span>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '6px 12px', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '99px', fontSize: '12px', color: '#a1a1aa' }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#60a5fa" strokeWidth="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
          <span>{data.timezoneLabel} <strong style={{ color: '#fafafa' }}>{data.currentTime}</strong></span>
        </div>
      </div>

      <div style={{ display: 'flex', gap: '20px', fontSize: '11px', color: '#71717a' }}>
        <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <span style={{ width: '8px', height: '8px', borderRadius: '50%', border: '1px solid #3b82f6', backgroundColor: 'rgba(59, 130, 246, 0.2)' }} />
          Chevauchement de sessions
        </span>
        <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <span style={{ width: '8px', height: '8px', borderRadius: '50%', border: '1px solid #60a5fa', backgroundColor: 'rgba(96, 165, 250, 0.35)' }} />
          {data.peakNote}
        </span>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '90px 1fr', gap: '12px' }}>
          <div />
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '10px', color: '#71717a' }}>
            {['00h', '04h', '08h', '12h', '16h', '20h', '24h'].map((h) => <span key={h}>{h}</span>)}
          </div>
        </div>

        {data.sessions.map((session) => (
          <div key={session.name} style={{ display: 'grid', gridTemplateColumns: '90px 1fr', alignItems: 'center', gap: '12px', height: '42px' }}>
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              <span style={{ fontSize: '13px', fontWeight: 500, color: '#fafafa' }}>{session.name}</span>
              <span style={{ fontSize: '11px', color: session.isOpen ? '#60a5fa' : '#71717a' }}>{session.isOpen ? 'Ouverte' : 'Fermée'}</span>
            </div>

            <div style={{ position: 'relative', height: '100%', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '6px', overflow: 'hidden' }}>
              {session.ranges.map(([start, end], idx) => (
                <div
                  key={idx}
                  style={{
                    position: 'absolute',
                    left: `${(start / 24) * 100}%`,
                    width: `${((end - start) / 24) * 100}%`,
                    top: '8px', bottom: '8px',
                    backgroundColor: session.isOpen ? 'rgba(37, 99, 235, 0.18)' : 'rgba(255, 255, 255, 0.04)',
                    border: `1px solid ${session.isOpen ? 'rgba(59, 130, 246, 0.45)' : '#27272a'}`,
                    borderRadius: '6px',
                  }}
                />
              ))}
              <div style={{ position: 'absolute', left: `${currentHourPct}%`, top: 0, bottom: 0, width: '1px', backgroundColor: '#3b82f6' }} />
            </div>
          </div>
        ))}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '4px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Courbe de volatilité typique</div>
            <div style={{ fontSize: '11px', color: '#71717a' }}>Activité moyenne du marché sur 24 heures</div>
          </div>
          <span style={{ fontSize: '12px', fontWeight: 600, color: '#60a5fa', display: 'flex', alignItems: 'center', gap: '6px' }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', backgroundColor: '#3b82f6' }} />
            {data.currentLevelLabel}
          </span>
        </div>

        <div style={{ position: 'relative', height: '64px', backgroundColor: '#09090b', border: '1px solid #27272a', borderRadius: '8px', overflow: 'hidden' }}>
          <svg viewBox={`0 0 ${curveW} ${curveH}`} preserveAspectRatio="none" style={{ width: '100%', height: '100%' }}>
            <path d={`${pathD} L ${curveW} ${curveH} L 0 ${curveH} Z`} fill="rgba(59, 130, 246, 0.12)" />
            <path d={pathD} fill="none" stroke="#3b82f6" strokeWidth="2" />
          </svg>
          <div style={{ position: 'absolute', left: `${currentHourPct}%`, top: 0, bottom: 0, width: '1px', backgroundColor: '#3b82f6' }} />
        </div>
      </div>
    </div>
  );
}