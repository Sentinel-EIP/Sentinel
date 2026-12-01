import { useAppStore } from "../../store/useAppStore";

export default function MarketStatsWidget() {
  const stats = useAppStore((state) => state.stats);

  if (!stats) return null;

  return (
    // Gap global réduit (gap-6 -> gap-4)
    <div className="flex items-center gap-4 text-[13px] font-medium whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
      {/* Gaps internes réduits (gap-2 -> gap-1.5) */}
      <div className="flex items-center gap-1.5">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" style={{ color: `var(--${stats.scoreValue})` }} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12" /></svg>
        <span>Score de marché</span>
        <span className="border" style={{ backgroundColor: `var(--${stats.scoreValue}-soft)`, color: `var(--${stats.scoreValue})`, borderColor: `rgba(217, 179, 108, 0.2)`, padding: '2px 10px', borderRadius: '12px' }}>{stats.scoreLabel}</span>
      </div>
      <div className="flex items-center gap-1.5">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" style={{ color: 'var(--value-positive)' }} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17" /><polyline points="16 7 22 7 22 13" /></svg>
        <span>Haussier : <span style={{ color: 'var(--text-primary)' }}>{stats.bullishPercent}%</span></span>
      </div>
      <div className="flex items-center gap-1.5">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" style={{ color: 'var(--risk-critical)' }} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="22 17 13.5 8.5 8.5 13.5 2 7" /><polyline points="16 17 22 17 22 11" /></svg>
        <span>Baissier : <span style={{ color: 'var(--text-primary)' }}>{stats.bearishPercent}%</span></span>
      </div>
      <div className="flex items-center gap-1.5 pl-3 border-l" style={{ borderColor: 'var(--border-strong)' }}>
        <span>Volatilité : <span style={{ color: stats.volatilityLevel === 'high' ? 'var(--risk-critical)' : 'var(--warning)' }}>{stats.volatilityLabel}</span></span>
      </div>
    </div>
  );
}