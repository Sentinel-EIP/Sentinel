import { useAppStore } from '../../store/useAppStore';

export default function AssetPerformanceWidget() {
  const assetPerformance = useAppStore((state) => state.analytics?.assetPerformance);
  if (!assetPerformance) return null;

  const maxAbs = Math.max(...assetPerformance.map((a) => Math.abs(a.percentage)), 50);

  return (
    <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Performance par actif (%)</h3>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
        {assetPerformance.map((item) => {
          const isPos = item.percentage >= 0;
          const widthPct = Math.min(50, (Math.abs(item.percentage) / maxAbs) * 45);
          return (
            <div key={item.symbol} style={{ display: 'grid', gridTemplateColumns: '48px 1fr 64px', alignItems: 'center', gap: '12px' }}>
              <span style={{ fontSize: '13px', color: '#a1a1aa', fontWeight: 500 }}>{item.symbol}</span>
              <div style={{ height: '6px', backgroundColor: '#27272a', borderRadius: '99px', position: 'relative', overflow: 'hidden' }}>
                <div style={{
                  position: 'absolute',
                  top: 0, bottom: 0,
                  left: isPos ? '50%' : `${50 - widthPct}%`,
                  width: `${widthPct}%`,
                  backgroundColor: isPos ? '#22c55e' : '#ef4444',
                  borderRadius: '99px'
                }} />
              </div>
              <span style={{ fontSize: '13px', fontWeight: 'bold', textAlign: 'right', color: isPos ? '#4ade80' : '#f87171' }}>
                {isPos ? '+' : ''}{item.percentage}%
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}