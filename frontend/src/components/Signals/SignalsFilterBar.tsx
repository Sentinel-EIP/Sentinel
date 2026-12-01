import { useAppStore, SignalStatusFilter, SignalTypeFilter } from '../../store/useAppStore';

export default function SignalsFilterBar() {
  const statusFilter = useAppStore((state) => state.signalStatusFilter);
  const typeFilter = useAppStore((state) => state.signalTypeFilter);
  const setStatusFilter = useAppStore((state) => state.setSignalStatusFilter);
  const setTypeFilter = useAppStore((state) => state.setSignalTypeFilter);

  const statusOptions: { id: SignalStatusFilter; label: string }[] = [
    { id: 'all', label: 'Tous' },
    { id: 'active', label: 'Actifs' },
    { id: 'closed', label: 'Fermés' },
  ];

  const typeOptions: { id: SignalTypeFilter; label: string }[] = [
    { id: 'all', label: 'Tous' },
    { id: 'ACHAT', label: 'ACHAT' },
    { id: 'VENTE', label: 'VENTE' },
    { id: 'ATTENTE', label: 'ATTENTE' },
  ];

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
      {/* Filtre Statut */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#71717a', marginRight: '4px' }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/></svg>
          <span>Statut</span>
        </div>
        {statusOptions.map((opt) => (
          <button
            key={opt.id}
            onClick={() => setStatusFilter(opt.id)}
            style={{
              padding: '6px 14px', fontSize: '12px', fontWeight: 'bold', borderRadius: '8px',
              backgroundColor: statusFilter === opt.id ? '#2563eb' : '#18181b',
              color: statusFilter === opt.id ? '#fafafa' : '#a1a1aa',
              border: `1px solid ${statusFilter === opt.id ? '#2563eb' : '#27272a'}`,
              cursor: 'pointer', transition: 'all 0.2s'
            }}
          >
            {opt.label}
          </button>
        ))}
      </div>

      <div style={{ width: '1px', height: '20px', backgroundColor: '#27272a' }} />

      {/* Filtre Type */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
        <span style={{ fontSize: '12px', color: '#71717a', marginRight: '4px' }}>Type</span>
        {typeOptions.map((opt) => (
          <button
            key={opt.id}
            onClick={() => setTypeFilter(opt.id)}
            style={{
              padding: '6px 14px', fontSize: '12px', fontWeight: 'bold', borderRadius: '8px',
              backgroundColor: typeFilter === opt.id ? '#2563eb' : '#18181b',
              color: typeFilter === opt.id ? '#fafafa' : '#a1a1aa',
              border: `1px solid ${typeFilter === opt.id ? '#2563eb' : '#27272a'}`,
              cursor: 'pointer', transition: 'all 0.2s'
            }}
          >
            {opt.label}
          </button>
        ))}
      </div>
    </div>
  );
}