import { useAppStore } from '../../store/useAppStore';

export default function ConnectionsSettingsTab() {
  const connections = useAppStore((state) => state.settings.connections);
  const toggleExchange = useAppStore((state) => state.toggleExchangeConnection);
  const toggleFeed = useAppStore((state) => state.toggleDataFeedStatus);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '520px' }}>
      <div>
        <h2 style={{ margin: '0 0 4px 0', fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>Connexions</h2>
        <p style={{ margin: 0, fontSize: '13px', color: '#71717a' }}>Gérez vos intégrations d'échanges et de flux de données</p>
      </div>

      {/* Liste des Exchanges */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
        {connections.exchanges.map((ex) => (
          <div
            key={ex.id}
            style={{
              backgroundColor: '#18181b',
              border: '1px solid #27272a',
              borderRadius: '12px',
              padding: '16px 20px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
              <div style={{
                width: '38px', height: '38px', borderRadius: '10px',
                backgroundColor: '#27272a', color: '#fafafa',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: '13px', fontWeight: 'bold'
              }}>
                {ex.shortLabel}
              </div>
              <div>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: '#fafafa' }}>{ex.name}</div>
                <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>{ex.subtitle}</div>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              {ex.connected && (
                <span style={{ fontSize: '11px', fontWeight: 'bold', color: '#4ade80', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <span style={{ width: '6px', height: '6px', borderRadius: '50%', backgroundColor: '#22c55e' }} />
                  Connecté
                </span>
              )}
              <button
                onClick={() => toggleExchange(ex.id)}
                style={{
                  padding: '7px 14px',
                  borderRadius: '8px',
                  fontSize: '12px',
                  fontWeight: 'bold',
                  backgroundColor: ex.connected ? '#27272a' : '#2563eb',
                  color: ex.connected ? '#a1a1aa' : '#fafafa',
                  border: 'none',
                  cursor: 'pointer',
                }}
              >
                {ex.connected ? 'Déconnecter' : 'Connecter'}
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Flux de données */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Flux de données
        </div>

        {connections.dataFeeds.map((feed, idx) => (
          <div
            key={feed.id}
            onClick={() => toggleFeed(feed.id)}
            style={{
              padding: '14px 20px',
              borderBottom: idx < connections.dataFeeds.length - 1 ? '1px solid #27272a' : 'none',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              cursor: 'pointer',
            }}
          >
            <div>
              <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>{feed.name}</div>
              <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>{feed.description}</div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              {feed.status && (
                <span style={{
                  padding: '3px 8px', borderRadius: '4px', fontSize: '10px', fontWeight: 'bold',
                  backgroundColor: '#27272a',
                  color: feed.status === 'Active' ? '#e4e4e7' : '#71717a'
                }}>
                  {feed.status}
                </span>
              )}
              <span style={{ color: '#71717a', fontSize: '15px' }}>›</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}