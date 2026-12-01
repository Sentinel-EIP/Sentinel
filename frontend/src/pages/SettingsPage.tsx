import { useAppStore } from '../store/useAppStore';
import SettingsSidebar from '../components/Settings/SettingsSidebar';
import ProfileSettingsTab from '../components/Settings/ProfileSettingsTab';
import NotificationsSettingsTab from '../components/Settings/NotificationsSettingsTab';
import RiskLimitsSettingsTab from '../components/Settings/RiskLimitsSettingsTab';
import AppearanceSettingsTab from '../components/Settings/AppearanceSettingsTab';
import ConnectionsSettingsTab from '../components/Settings/ConnectionsSettingsTab';
import SecuritySettingsTab from '../components/Settings/SecuritySettingsTab';

export default function SettingsPage() {
  const activeTab = useAppStore((state) => state.activeSettingsTab);

  const renderActiveTab = () => {
    switch (activeTab) {
      case 'profile':
        return <ProfileSettingsTab />;
      case 'notifications':
        return <NotificationsSettingsTab />;
      case 'risk':
        return <RiskLimitsSettingsTab />;
      case 'appearance':
        return <AppearanceSettingsTab />;
      case 'connections':
        return <ConnectionsSettingsTab />;
      case 'security':
        return <SecuritySettingsTab />;
      default:
        return <ProfileSettingsTab />;
    }
  };

  return (
    <div style={{
      display: 'flex',
      width: '100%',
      minHeight: '100%',
      margin: '-24px',
      boxSizing: 'border-box',
    }}>
      <SettingsSidebar />
      <div style={{ flex: 1, padding: '28px 36px', overflowY: 'auto' }}>
        {renderActiveTab()}
      </div>
    </div>
  );
}