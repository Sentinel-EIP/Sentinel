import { useAppStore } from '../../store/useAppStore';

export default function SignalsKpiGrid() {
  const kpis = useAppStore((state) => state.aiSignals?.kpis);
  if (!kpis) return null;

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px' }}>
      {/* Signaux aujourd'hui */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '18px 20px', display: 'flex', alignItems: 'center', gap: '16px' }}>
        <div style={{ width: '40px', height: '40px', borderRadius: '10px', backgroundColor: 'rgba(37, 99, 235, 0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" strokeWidth="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>
        </div>
        <div>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '2px' }}>Signaux aujourd'hui</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#3b82f6' }}>{kpis.signalsToday}</div>
        </div>
      </div>

      {/* Actifs */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '18px 20px', display: 'flex', alignItems: 'center', gap: '16px' }}>
        <div style={{ width: '40px', height: '40px', borderRadius: '10px', backgroundColor: 'rgba(234, 179, 8, 0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#eab308" strokeWidth="2"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
        </div>
        <div>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '2px' }}>Actifs</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#eab308' }}>{kpis.activeSignals}</div>
        </div>
      </div>

      {/* Taux réussite (30j) */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '18px 20px', display: 'flex', alignItems: 'center', gap: '16px' }}>
        <div style={{ width: '40px', height: '40px', borderRadius: '10px', backgroundColor: 'rgba(34, 197, 94, 0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#22c55e" strokeWidth="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>
        </div>
        <div>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '2px' }}>Taux réussite (30j)</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#22c55e' }}>{kpis.winRate30d}%</div>
        </div>
      </div>

      {/* Rendement moy. */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '18px 20px', display: 'flex', alignItems: 'center', gap: '16px' }}>
        <div style={{ width: '40px', height: '40px', borderRadius: '10px', backgroundColor: 'rgba(34, 197, 94, 0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#22c55e" strokeWidth="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>
        </div>
        <div>
          <div style={{ fontSize: '12px', color: '#a1a1aa', marginBottom: '2px' }}>Rendement moy.</div>
          <div style={{ fontSize: '20px', fontWeight: 'bold', color: '#22c55e' }}>+{kpis.avgReturn}%</div>
        </div>
      </div>
    </div>
  );
}