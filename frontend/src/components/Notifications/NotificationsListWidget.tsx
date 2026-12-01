import { useNavigate } from 'react-router-dom';
import { useAppStore, NotificationItem } from '../../store/useAppStore';

export default function NotificationsListWidget() {
  const notifications = useAppStore((state) => state.notifications);
  const activeFilter = useAppStore((state) => state.notificationCategoryFilter);
  const markAsRead = useAppStore((state) => state.markNotificationAsRead);
  const setActiveTickerId = useAppStore((state) => state.setActiveTickerId);
  const navigate = useNavigate();

  const filtered = notifications.filter(
    (n) => activeFilter === 'all' || n.category === activeFilter
  );

  const unreadList = filtered.filter((n) => !n.isRead);
  const readList = filtered.filter((n) => n.isRead);

  const handleCardClick = (item: NotificationItem) => {
    if (!item.isRead) {
      markAsRead(item.id);
    }
    if (item.assetId) {
      setActiveTickerId(item.assetId);
      navigate('/dashboard');
    }
  };

  const getCategoryIcon = (category: NotificationItem['category'], isRead: boolean) => {
    const opacity = isRead ? 0.55 : 1;
    switch (category) {
      case 'signals':
        return (
          <div style={{ width: '36px', height: '36px', borderRadius: '50%', backgroundColor: 'rgba(37, 99, 235, 0.14)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, opacity }}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" strokeWidth="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>
          </div>
        );
      case 'alerts':
        return (
          <div style={{ width: '36px', height: '36px', borderRadius: '50%', backgroundColor: 'rgba(249, 115, 22, 0.14)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, opacity }}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#f97316" strokeWidth="2"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>
          </div>
        );
      case 'ai':
        return (
          <div style={{ width: '36px', height: '36px', borderRadius: '50%', backgroundColor: 'rgba(168, 85, 247, 0.14)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, opacity }}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#c084fc" strokeWidth="2"><path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/></svg>
          </div>
        );
      default:
        return (
          <div style={{ width: '36px', height: '36px', borderRadius: '50%', backgroundColor: 'rgba(161, 161, 170, 0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0, opacity }}>
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#a1a1aa" strokeWidth="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>
          </div>
        );
    }
  };

  const renderCard = (item: NotificationItem) => (
    <div
      key={item.id}
      onClick={() => handleCardClick(item)}
      style={{
        backgroundColor: '#18181b',
        border: '1px solid #27272a',
        borderRadius: '12px',
        padding: '16px 20px',
        display: 'flex',
        alignItems: 'flex-start',
        gap: '14px',
        cursor: !item.isRead || item.assetId ? 'pointer' : 'default',
        transition: 'border-color 0.2s',
      }}
      onMouseEnter={(e) => { if (!item.isRead || item.assetId) e.currentTarget.style.borderColor = '#3f3f46'; }}
      onMouseLeave={(e) => { e.currentTarget.style.borderColor = '#27272a'; }}
    >
      {getCategoryIcon(item.category, item.isRead)}

      <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          {!item.isRead && (
            <span style={{
              width: '7px', height: '7px', borderRadius: '50%',
              backgroundColor: item.dotColor === 'orange' ? '#f97316' : '#ef4444',
              flexShrink: 0
            }} />
          )}
          <span style={{
            fontSize: '13px',
            fontWeight: 'bold',
            color: item.isRead ? '#a1a1aa' : '#fafafa'
          }}>
            {item.title}
          </span>
        </div>

        <p style={{
          margin: 0,
          fontSize: '12px',
          color: item.isRead ? '#71717a' : '#a1a1aa',
          lineHeight: 1.5
        }}>
          {item.description}
        </p>

        <span style={{ fontSize: '11px', color: '#52525b', marginTop: '2px' }}>
          {item.timeAgo}
        </span>
      </div>
    </div>
  );

  if (filtered.length === 0) {
    return (
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '32px', textAlign: 'center', color: '#71717a', fontSize: '13px' }}>
        Aucune notification dans cette catégorie.
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      {unreadList.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <span style={{ fontSize: '10px', fontWeight: 'bold', letterSpacing: '1px', color: '#71717a', textTransform: 'uppercase' }}>
            Nouvelles {unreadList.length}
          </span>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {unreadList.map(renderCard)}
          </div>
        </div>
      )}

      {readList.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
          <span style={{ fontSize: '10px', fontWeight: 'bold', letterSpacing: '1px', color: '#71717a', textTransform: 'uppercase' }}>
            Précédentes
          </span>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {readList.map(renderCard)}
          </div>
        </div>
      )}
    </div>
  );
}