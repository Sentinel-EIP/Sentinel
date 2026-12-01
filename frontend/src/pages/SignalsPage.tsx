import SignalsKpiGrid from '../components/Signals/SignalsKpiGrid';
import SignalsFilterBar from '../components/Signals/SignalsFilterBar';
import SignalsListWidget from '../components/Signals/SignalsListWidget';

export default function SignalsPage() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px', width: '100%', maxWidth: '1400px', margin: '0 auto', paddingBottom: '24px', boxSizing: 'border-box' }}>
      
      {/* En-tête */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '6px' }}>
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" strokeWidth="2"><path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/><path d="M15 13a4.5 4.5 0 0 1-3-4 4.5 4.5 0 0 1-3 4"/></svg>
            <h1 style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa', margin: 0 }}>Signaux IA</h1>
          </div>
          <p style={{ fontSize: '14px', color: '#a1a1aa', margin: 0 }}>Signaux de trading par apprentissage automatique</p>
        </div>

        <div style={{
          display: 'flex', alignItems: 'center', gap: '8px',
          padding: '8px 14px', borderRadius: '8px',
          backgroundColor: 'rgba(34, 197, 94, 0.1)', border: '1px solid rgba(34, 197, 94, 0.3)',
          color: '#4ade80', fontSize: '12px', fontWeight: 'bold'
        }}>
          <span style={{ width: '8px', height: '8px', borderRadius: '50%', backgroundColor: '#22c55e' }} />
          En direct
        </div>
      </div>

      {/* Bloc 1 : KPI */}
      <SignalsKpiGrid />

      {/* Bloc 2 : Barre de filtres */}
      <SignalsFilterBar />

      {/* Bloc 3 : Liste des signaux */}
      <SignalsListWidget />
    </div>
  );
}