import NotificationsHeader from '../components/Notifications/NotificationsHeader';
import NotificationsFilterBar from '../components/Notifications/NotificationsFilterBar';
import NotificationsListWidget from '../components/Notifications/NotificationsListWidget';

export default function NotificationsPage() {
  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      gap: '20px',
      width: '100%',
      maxWidth: '580px',
      paddingBottom: '28px',
      boxSizing: 'border-box',
    }}>
      <NotificationsHeader />
      <NotificationsFilterBar />
      <NotificationsListWidget />
    </div>
  );
}