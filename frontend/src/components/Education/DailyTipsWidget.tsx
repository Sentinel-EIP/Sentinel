import { useAppStore } from '../../store/useAppStore';

export default function DailyTipsWidget() {
  const tips = useAppStore((state) => state.education?.dailyTips ?? []);
  const toggleTipBookmark = useAppStore((state) => state.toggleTipBookmark);

  const getTipIcon = (category: string) => {
    switch (category) {
      case 'risk':
        return { bg: 'rgba(37, 99, 235, 0.12)', color: '#3b82f6', icon: <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/> };
      case 'journal':
        return { bg: 'rgba(168, 85, 247, 0.12)', color: '#c084fc', icon: <path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/> };
      case 'patience':
        return { bg: 'rgba(234, 179, 8, 0.12)', color: '#eab308', icon: <><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></> };
      case 'stoploss':
        return { bg: 'rgba(239, 68, 68, 0.12)', color: '#f87171', icon: <><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></> };
      default:
        return { bg: 'rgba(34, 197, 94, 0.12)', color: '#4ade80', icon: <><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></> };
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
      <span style={{ fontSize: '11px', fontWeight: 'bold', letterSpacing: '1px', color: '#a1a1aa', textTransform: 'uppercase' }}>
        Conseils de trading du jour
      </span>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {tips.map((tip) => {
          const st = getTipIcon(tip.category);
          return (
            <div
              key={tip.id}
              style={{
                backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '10px',
                padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center'
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '14px' }}>
                <div style={{ width: '32px', height: '32px', borderRadius: '8px', backgroundColor: st.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke={st.color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    {st.icon}
                  </svg>
                </div>
                <span style={{ fontSize: '13px', color: '#fafafa', fontWeight: 500 }}>{tip.text}</span>
              </div>

              <button
                onClick={() => toggleTipBookmark(tip.id)}
                style={{ background: 'transparent', border: 'none', cursor: 'pointer', padding: '4px' }}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill={tip.isBookmarked ? '#eab308' : 'none'} stroke={tip.isBookmarked ? '#eab308' : '#71717a'} strokeWidth="2">
                  <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>
                </svg>
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}