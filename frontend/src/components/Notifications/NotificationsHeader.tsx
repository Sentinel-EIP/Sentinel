import { useAppStore } from '../../store/useAppStore';

export default function NotificationsHeader() {
  const notifications = useAppStore((state) => state.notifications);
  const markAllAsRead = useAppStore((state) => state.markAllNotificationsAsRead);
  const clearRead = useAppStore((state) => state.clearReadNotifications);

  const unreadCount = notifications.filter((n) => !n.isRead).length;
  const readCount = notifications.filter((n) => n.isRead).length;

  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: '12px' }}>
        <div style={{ marginTop: '4px', color: '#3b82f6' }}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/>
            <path d="M13.73 21a2 2 0 0 1-3.46 0"/>
          </svg>
        </div>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <h1 style={{ fontSize: '22px', fontWeight: 'bold', color: '#fafafa', margin: 0 }}>Notifications</h1>
            {unreadCount > 0 && (
              <span style={{
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                minWidth: '22px', height: '22px', padding: '0 6px', borderRadius: '99px',
                backgroundColor: '#ef4444', color: '#ffffff', fontSize: '12px', fontWeight: 'bold'
              }}>
                {unreadCount}
              </span>
            )}
          </div>
          <p style={{ fontSize: '13px', color: '#71717a', margin: '4px 0 0 0' }}>
            {unreadCount} non lue(s)
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: '16px', marginTop: '4px' }}>
        <button
          onClick={markAllAsRead}
          disabled={unreadCount === 0}
          style={{
            background: 'transparent', border: 'none', padding: 0,
            fontSize: '12px', fontWeight: 600,
            color: unreadCount > 0 ? '#3b82f6' : '#52525b',
            cursor: unreadCount > 0 ? 'pointer' : 'default'
          }}
        >
          Tout marquer comme lu
        </button>

        <button
          onClick={clearRead}
          disabled={readCount === 0}
          style={{
            background: 'transparent', border: 'none', padding: 0,
            fontSize: '12px', fontWeight: 500,
            color: readCount > 0 ? '#71717a' : '#3f3f46',
            cursor: readCount > 0 ? 'pointer' : 'default'
          }}
        >
          Effacer les lues
        </button>
      </div>
    </div>
  );
}