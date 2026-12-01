import React from 'react';
import { useAppStore, NotificationCategoryFilter } from '../../store/useAppStore';

export default function NotificationsFilterBar() {
  const notifications = useAppStore((state) => state.notifications);
  const activeFilter = useAppStore((state) => state.notificationCategoryFilter);
  const setFilter = useAppStore((state) => state.setNotificationCategoryFilter);

  const countUnread = (cat: NotificationCategoryFilter) =>
    notifications.filter((n) => !n.isRead && (cat === 'all' || n.category === cat)).length;

  const tabs: { id: NotificationCategoryFilter; label: string; icon: React.ReactNode }[] = [
    {
      id: 'all',
      label: 'Toutes',
      icon: <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg>,
    },
    {
      id: 'signals',
      label: 'Signaux',
      icon: <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>,
    },
    {
      id: 'alerts',
      label: 'Alertes',
      icon: <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>,
    },
    {
      id: 'ai',
      label: 'IA',
      icon: <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"/><path d="M12 5a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z"/></svg>,
    },
    {
      id: 'system',
      label: 'Système',
      icon: <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>,
    },
  ];

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
      <div style={{ color: '#71717a', marginRight: '4px', display: 'flex', alignItems: 'center' }}>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/></svg>
      </div>

      {tabs.map((tab) => {
        const isActive = activeFilter === tab.id;
        const unread = countUnread(tab.id);
        return (
          <button
            key={tab.id}
            onClick={() => setFilter(tab.id)}
            style={{
              display: 'inline-flex', alignItems: 'center', gap: '8px',
              padding: '6px 12px', borderRadius: '8px', fontSize: '12px', fontWeight: 600,
              backgroundColor: isActive ? '#2563eb' : '#18181b',
              color: isActive ? '#fafafa' : '#a1a1aa',
              border: `1px solid ${isActive ? '#2563eb' : '#27272a'}`,
              cursor: 'pointer', transition: 'all 0.2s'
            }}
          >
            {tab.icon}
            <span>{tab.label}</span>
            {unread > 0 && (
              <span style={{
                display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                minWidth: '18px', height: '18px', padding: '0 5px', borderRadius: '99px',
                fontSize: '11px', fontWeight: 'bold',
                backgroundColor: isActive ? 'rgba(255,255,255,0.22)' : '#27272a',
                color: '#fafafa'
              }}>
                {unread}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}