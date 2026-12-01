import { useAppStore, AnalyticsPeriod } from '../store/useAppStore';
import AnalyticsKpiGrid from '../components/Analytics/AnalyticsKpiGrid';
import CumulativePnlWidget from '../components/Analytics/CumulativePnlWidget';
import MonthlyPnlWidget from '../components/Analytics/MonthlyPnlWidget';
import AssetPerformanceWidget from '../components/Analytics/AssetPerformanceWidget';
import WeeklyVolumeWidget from '../components/Analytics/WeeklyVolumeWidget';
import RecentTradesWidget from '../components/Analytics/RecentTradesWidget';

export default function AnalyticsPage() {
  const period = useAppStore((state) => state.analyticsPeriod);
  const setPeriod = useAppStore((state) => state.setAnalyticsPeriod);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px', width: '100%', maxWidth: '1400px', margin: '0 auto', paddingBottom: '24px', boxSizing: 'border-box' }}>
      
      {/* En-tête + Sélecteur de période */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa', margin: '0 0 6px 0' }}>Analytique</h1>
          <p style={{ fontSize: '14px', color: '#a1a1aa', margin: 0 }}>Analyse détaillée de vos performances de trading</p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '10px', padding: '4px', gap: '4px' }}>
          {(['1M', '3M', '6M', '1Y', 'All'] as AnalyticsPeriod[]).map((p) => (
            <button
              key={p}
              onClick={() => setPeriod(p)}
              style={{
                padding: '6px 14px', fontSize: '12px', fontWeight: 'bold', borderRadius: '6px',
                backgroundColor: period === p ? '#2563eb' : 'transparent',
                color: period === p ? '#fafafa' : '#a1a1aa',
                border: 'none', cursor: 'pointer', transition: 'all 0.2s'
              }}
            >
              {p}
            </button>
          ))}
        </div>
      </div>

      {/* Bloc 1 : Les 4 KPI */}
      <AnalyticsKpiGrid />

      {/* Bloc 2 : P&L Cumulé + P&L Mensuel */}
      <div style={{ display: 'grid', gridTemplateColumns: '1.85fr 1fr', gap: '20px' }}>
        <CumulativePnlWidget />
        <MonthlyPnlWidget />
      </div>

      {/* Bloc 3 : Performance par actif + Volume hebdomadaire */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.35fr', gap: '20px' }}>
        <AssetPerformanceWidget />
        <WeeklyVolumeWidget />
      </div>

      {/* Bloc 4 : Tableau des trades récents */}
      <RecentTradesWidget />
    </div>
  );
}