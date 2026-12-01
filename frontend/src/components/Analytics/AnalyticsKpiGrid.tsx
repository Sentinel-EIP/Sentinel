import { useAppStore } from '../../store/useAppStore';

export default function AnalyticsKpiGrid() {
  const kpis = useAppStore((state) => state.analytics?.kpis);
  if (!kpis) return null;

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
      {/* P&L Total */}
      <div style={{
        backgroundColor: kpis.totalPnl.isPositive ? 'rgba(16, 185, 129, 0.06)' : 'rgba(239, 68, 68, 0.06)',
        border: `1px solid ${kpis.totalPnl.isPositive ? 'rgba(16, 185, 129, 0.25)' : 'rgba(239, 68, 68, 0.25)'}`,
        borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '10px'
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>P&L total</span>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke={kpis.totalPnl.isPositive ? '#4ade80' : '#f87171'} strokeWidth="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>
        </div>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: kpis.totalPnl.isPositive ? '#4ade80' : '#f87171' }}>{kpis.totalPnl.value}</div>
        <div style={{ fontSize: '12px', color: '#71717a' }}>{kpis.totalPnl.subtitle}</div>
      </div>

      {/* Taux de réussite */}
      <div style={{ backgroundColor: 'rgba(37, 99, 235, 0.06)', border: '1px solid rgba(37, 99, 235, 0.25)', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Taux de réussite</span>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#60a5fa" strokeWidth="2"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/></svg>
        </div>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#60a5fa' }}>{kpis.winRate.value}</div>
        <div style={{ fontSize: '12px', color: '#71717a' }}>{kpis.winRate.subtitle}</div>
      </div>

      {/* Profit moyen */}
      <div style={{ backgroundColor: 'rgba(168, 85, 247, 0.06)', border: '1px solid rgba(168, 85, 247, 0.25)', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Profit moyen</span>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#c084fc" strokeWidth="2"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>
        </div>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#c084fc' }}>{kpis.avgProfit.value}</div>
        <div style={{ fontSize: '12px', color: '#71717a' }}>{kpis.avgProfit.subtitle}</div>
      </div>

      {/* Ratio de Sharpe */}
      <div style={{ backgroundColor: 'rgba(249, 115, 22, 0.06)', border: '1px solid rgba(249, 115, 22, 0.25)', borderRadius: '12px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '12px', color: '#a1a1aa' }}>Ratio de Sharpe</span>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fb923c" strokeWidth="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
        </div>
        <div style={{ fontSize: '24px', fontWeight: 'bold', color: '#fb923c' }}>{kpis.sharpeRatio.value}</div>
        <div style={{ fontSize: '12px', color: '#71717a' }}>{kpis.sharpeRatio.subtitle}</div>
      </div>
    </div>
  );
}