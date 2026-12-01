import { useState } from 'react';
import { useAppStore } from '../../store/useAppStore';

const avatarPalette = ['#2563eb', '#8b5cf6', '#10b981', '#f59e0b', '#ec4899'];

export default function ProfileSettingsTab() {
  const profile = useAppStore((state) => state.settings.profile);
  const updateProfile = useAppStore((state) => state.updateProfileSettings);
  const saveSection = useAppStore((state) => state.saveSettingsSection);
  const fullState = useAppStore();
  const [savedToast, setSavedToast] = useState(false);

  const handleCycleAvatar = () => {
    const idx = avatarPalette.indexOf(profile.avatarColor);
    const nextColor = avatarPalette[(idx + 1) % avatarPalette.length];
    updateProfile({ avatarColor: nextColor });
  };

  const handleExportData = () => {
    const payload = JSON.stringify(
      { profile, portfolio: fullState.portfolio, analytics: fullState.analytics },
      null,
      2
    );
    const blob = new Blob([payload], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `sentinel-export-${profile.username}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleSave = async () => {
    await saveSection('profile');
    setSavedToast(true);
    setTimeout(() => setSavedToast(false), 2000);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px', maxWidth: '520px' }}>
      <div>
        <h2 style={{ margin: '0 0 4px 0', fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>Profil</h2>
        <p style={{ margin: 0, fontSize: '13px', color: '#71717a' }}>Gérez les informations de votre compte</p>
      </div>

      {/* Carte Avatar */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', padding: '18px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
          <div style={{
            width: '48px', height: '48px', borderRadius: '12px',
            backgroundColor: profile.avatarColor, color: '#ffffff',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: '18px', fontWeight: 'bold'
          }}>
            {profile.username.charAt(0).toUpperCase() || 'T'}
          </div>
          <div>
            <div style={{ fontSize: '14px', fontWeight: 'bold', color: '#fafafa' }}>@{profile.username}</div>
            <div style={{ fontSize: '12px', color: '#71717a', marginTop: '2px' }}>{profile.email}</div>
          </div>
        </div>
        <button
          onClick={handleCycleAvatar}
          style={{ background: 'transparent', border: 'none', color: '#3b82f6', fontSize: '12px', fontWeight: 600, cursor: 'pointer' }}
        >
          Changer la photo
        </button>
      </div>

      {/* Détails du compte */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Détails du compte
        </div>

        <div style={{ padding: '16px 20px', borderBottom: '1px solid #27272a', display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <label style={{ fontSize: '11px', color: '#71717a' }}>Nom d'utilisateur</label>
          <input
            type="text"
            value={profile.username}
            onChange={(e) => updateProfile({ username: e.target.value })}
            style={{ width: '100%', boxSizing: 'border-box', padding: '10px 14px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '13px', outline: 'none' }}
          />
        </div>

        <div style={{ padding: '16px 20px', borderBottom: '1px solid #27272a', display: 'flex', flexDirection: 'column', gap: '8px' }}>
          <label style={{ fontSize: '11px', color: '#71717a' }}>Adresse e-mail</label>
          <input
            type="email"
            value={profile.email}
            onChange={(e) => updateProfile({ email: e.target.value })}
            style={{ width: '100%', boxSizing: 'border-box', padding: '10px 14px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '13px', outline: 'none' }}
          />
        </div>

        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', fontWeight: 500, color: '#fafafa' }}>Devise d'affichage</span>
          <select
            value={profile.currency}
            onChange={(e) => updateProfile({ currency: e.target.value as any })}
            style={{ padding: '6px 12px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '12px', outline: 'none' }}
          >
            <option value="USD">USD</option>
            <option value="EUR">EUR</option>
            <option value="GBP">GBP</option>
          </select>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', fontWeight: 500, color: '#fafafa' }}>Fuseau horaire</span>
          <select
            value={profile.timezone}
            onChange={(e) => updateProfile({ timezone: e.target.value as any })}
            style={{ padding: '6px 12px', backgroundColor: '#27272a', border: '1px solid #3f3f46', borderRadius: '8px', color: '#fafafa', fontSize: '12px', outline: 'none' }}
          >
            <option value="UTC+0">UTC+0</option>
            <option value="UTC+1">UTC+1</option>
            <option value="UTC+2">UTC+2</option>
            <option value="UTC-5">UTC-5</option>
          </select>
        </div>
      </div>

      {/* Zone de danger */}
      <div style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px', overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', fontSize: '12px', fontWeight: 'bold', color: '#e4e4e7' }}>
          Zone de danger
        </div>

        <div
          onClick={handleExportData}
          style={{ padding: '14px 20px', borderBottom: '1px solid #27272a', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer' }}
        >
          <div>
            <div style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>Exporter les données du compte</div>
            <div style={{ fontSize: '11px', color: '#71717a', marginTop: '2px' }}>Téléchargez tous vos trades et paramètres</div>
          </div>
          <span style={{ color: '#71717a', fontSize: '16px' }}>›</span>
        </div>

        <div style={{ padding: '14px 20px', display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', color: '#e4e4e7', fontSize: '13px', fontWeight: 500 }}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>
          <span>Supprimer le compte</span>
        </div>
      </div>

      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
        <button
          onClick={handleSave}
          style={{ padding: '10px 22px', backgroundColor: '#2563eb', color: '#fafafa', border: 'none', borderRadius: '8px', fontSize: '13px', fontWeight: 'bold', cursor: 'pointer' }}
        >
          {savedToast ? 'Enregistré ✓' : 'Enregistrer'}
        </button>
      </div>
    </div>
  );
}