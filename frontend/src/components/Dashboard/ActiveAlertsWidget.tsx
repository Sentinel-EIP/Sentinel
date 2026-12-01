import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

type AlertStatus = 'warning' | 'info' | 'success';

export default function ActiveAlertsWidget() {
  const [isExpanded, setIsExpanded] = useState(true);
  const activeAlerts = useAppStore((state) => state.activeAlerts);
  const dismissActiveAlert = useAppStore((state) => state.dismissActiveAlert);

  const getStatusColor = (status: AlertStatus) => {
    switch (status) {
      case 'warning': return '#f97316';
      case 'info': return '#3b82f6';
      case 'success': return '#4ade80';
      default: return '#a1a1aa';
    }
  };

  const getStatusIcon = (status: AlertStatus) => {
    const color = getStatusColor(status);
    switch (status) {
      case 'warning':
        return (
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>
          </svg>
        );
      case 'info':
        return (
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>
          </svg>
        );
      case 'success':
        return (
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>
          </svg>
        );
      default: return null;
    }
  };

  return (
    <div style={{
      backgroundColor: '#18181b',
      border: '1px solid #27272a',
      borderRadius: '12px',
      overflow: 'hidden',
      flexShrink: 0, /* Empêche Flexbox d'écraser le bloc dans la colonne gauche */
    }}>
      <div
        onClick={() => setIsExpanded(!isExpanded)}
        style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          padding: '16px 24px', cursor: 'pointer', backgroundColor: '#18181b'
        }}
      >
        <span style={{ fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>Alertes actives</span>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <span style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            backgroundColor: '#27272a', color: '#a1a1aa',
            fontSize: '12px', fontWeight: 'bold',
            width: '24px', height: '24px', borderRadius: '6px'
          }}>
            {activeAlerts.length}
          </span>
          <svg
            width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#a1a1aa" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
            style={{ transform: isExpanded ? 'rotate(180deg)' : 'rotate(0deg)', transition: 'transform 0.2s' }}
          >
            <polyline points="6 9 12 15 18 9"/>
          </svg>
        </div>
      </div>

      {isExpanded && (
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          {activeAlerts.map((alert) => (
            <div
              key={alert.id}
              onClick={() => dismissActiveAlert(alert.id)}
              style={{
                display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                padding: '16px 24px', borderTop: '1px solid #27272a', cursor: 'pointer'
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                <div style={{ width: '8px', height: '8px', borderRadius: '50%', backgroundColor: getStatusColor(alert.status) }} />
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  {getStatusIcon(alert.status)}
                  <span style={{ fontSize: '13px', fontWeight: '500', color: getStatusColor(alert.status) }}>
                    {alert.message}
                  </span>
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '12px', color: '#71717a' }}>{alert.time}</span>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#71717a" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="6 9 12 15 18 9"/>
                </svg>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}