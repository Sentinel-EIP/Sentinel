import { useAppStore } from '../../store/useAppStore';

export default function MasterclassBannerWidget() {
  const masterclass = useAppStore((state) => state.education?.masterclass);
  const startMasterclass = useAppStore((state) => state.startMasterclass);

  if (!masterclass) return null;

  return (
    <div style={{
      backgroundColor: 'rgba(37, 99, 235, 0.08)',
      border: '1px solid rgba(37, 99, 235, 0.3)',
      borderRadius: '12px',
      padding: '24px 28px',
      display: 'flex',
      justifyContent: 'space-between',
      alignItems: 'center',
      gap: '24px'
    }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
        <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 'bold', color: '#fafafa' }}>{masterclass.title}</h3>
        <p style={{ margin: 0, fontSize: '13px', color: '#a1a1aa' }}>{masterclass.description}</p>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '12px', color: '#71717a', marginTop: '4px' }}>
          <span>{masterclass.videosCount} vidéos</span>
          <span>•</span>
          <span>{masterclass.totalDuration}</span>
          <span>•</span>
          <span style={{ color: '#4ade80', fontWeight: 'bold' }}>{masterclass.priceLabel}</span>
        </div>
      </div>

      <button
        onClick={startMasterclass}
        style={{
          display: 'flex', alignItems: 'center', gap: '8px',
          padding: '10px 20px', backgroundColor: '#2563eb', color: '#fafafa',
          border: 'none', borderRadius: '8px', fontSize: '13px', fontWeight: 'bold',
          cursor: 'pointer', flexShrink: 0
        }}
      >
        <span>▷</span>
        {masterclass.started ? 'Continuer' : 'Commencer'}
      </button>
    </div>
  );
}