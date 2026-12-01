import { useAppStore } from "../../store/useAppStore";
import { useAuth } from "../../store/useAuth";

interface UserProfileWidgetProps {
  isOpen: boolean;
  onToggle: () => void;
}

export default function UserProfileWidget({ isOpen, onToggle }: UserProfileWidgetProps) {
  const profile = useAppStore((state) => state.profile);
  const { username, logout } = useAuth();

  if (!profile) return null;

  const displayUsername = username ?? profile.username;
  const displayInitials = username
    ? username.slice(0, 2).toUpperCase()
    : profile.initials;

  return (
    <div style={{ position: 'relative', display: 'flex', alignItems: 'center', gap: '12px' }}>
      <button
        type="button"
        onClick={onToggle}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
          height: '44px',
          padding: '4px 6px 4px 14px',
          borderRadius: '8px',
          backgroundColor: isOpen ? '#18181b' : 'transparent',
          border: isOpen ? '1px solid #3f3f46' : '1px solid #27272a',
          cursor: 'pointer',
          outline: 'none',
          transition: 'all 0.2s',
          boxSizing: 'border-box',
        }}
        onMouseEnter={(e) => {
          if (!isOpen) e.currentTarget.style.backgroundColor = '#18181b';
        }}
        onMouseLeave={(e) => {
          if (!isOpen) e.currentTarget.style.backgroundColor = 'transparent';
        }}
      >
        <span style={{ fontSize: '13px', fontWeight: 600, color: '#fafafa' }}>
          {displayUsername}
        </span>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px', width: '72px', textAlign: 'left' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '11px', fontWeight: 'bold', color: '#a1a1aa' }}>
            <span>Niv. {profile.level}</span>
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="8" r="6" />
              <path d="M15.477 12.89 17 22l-5-3-5 3 1.523-9.11" />
            </svg>
          </div>
          <div style={{ height: '4px', width: '100%', borderRadius: '99px', backgroundColor: '#27272a', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${profile.xpPercentage}%`, backgroundColor: '#2563eb', borderRadius: '99px' }} />
          </div>
        </div>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontWeight: 'bold',
            height: '32px',
            width: '32px',
            borderRadius: '50%',
            backgroundColor: '#27272a',
            color: '#fafafa',
            fontSize: '12px',
          }}
        >
          {displayInitials}
        </div>
      </button>

      <button
        type="button"
        onClick={logout}
        style={{
          height: '44px',
          padding: '0 12px',
          borderRadius: '8px',
          backgroundColor: '#18181b',
          border: '1px solid #27272a',
          color: '#a1a1aa',
          fontSize: '12px',
          fontWeight: 600,
          cursor: 'pointer',
          transition: 'all 0.2s',
        }}
        onMouseEnter={(e) => {
          e.currentTarget.style.color = '#fafafa';
          e.currentTarget.style.borderColor = '#3f3f46';
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.color = '#a1a1aa';
          e.currentTarget.style.borderColor = '#27272a';
        }}
      >
        Deconnexion
      </button>

      {isOpen && (
        <div
          style={{
            position: 'absolute',
            top: 'calc(100% + 12px)',
            right: '0px',
            width: '400px',
            backgroundColor: '#18181b',
            border: '1px solid #3f3f46',
            borderRadius: '12px',
            zIndex: 100,
            display: 'flex',
            flexDirection: 'column',
            padding: '24px',
            gap: '24px',
            boxSizing: 'border-box',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0,
                width: '48px',
                height: '48px',
                borderRadius: '12px',
                backgroundColor: 'rgba(37,99,235,0.05)',
                border: '1px solid rgba(37,99,235,0.2)',
              }}
            >
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 15v5s-2 2-4 0v-5" />
                <path d="M12 15v5s2 2 4 0v-5" />
                <circle cx="12" cy="9" r="6" />
              </svg>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', flex: 1, gap: '4px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontWeight: 'bold', textTransform: 'uppercase', fontSize: '10px', letterSpacing: '1px', color: '#a1a1aa' }}>
                  Progression du Trader
                </span>
                <span style={{ fontWeight: 'bold', cursor: 'pointer', fontSize: '12px', color: '#2563eb' }}>
                  {profile.badgeLabel}
                </span>
              </div>
              <div style={{ fontWeight: 'bold', fontSize: '20px', color: '#fafafa' }}>
                Niveau {profile.level} <span style={{ fontSize: '14px', fontWeight: 'normal', color: '#71717a' }}>/ {profile.maxLevel}</span>
              </div>
            </div>
          </div>

          <div style={{ height: '6px', width: '100%', borderRadius: '99px', backgroundColor: '#27272a', overflow: 'hidden', marginTop: '-8px' }}>
            <div style={{ height: '100%', width: `${profile.xpPercentage}%`, backgroundColor: '#2563eb', borderRadius: '99px' }} />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column' }}>
            <div style={{ fontWeight: 'bold', textTransform: 'uppercase', marginBottom: '12px', fontSize: '10px', letterSpacing: '1px', color: '#a1a1aa' }}>
              Points gagnés récemment
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
              {profile.recentPoints.map((point) => (
                <div
                  key={point.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '16px',
                    padding: '12px 16px',
                    backgroundColor: '#27272a',
                    borderRadius: '10px',
                  }}
                >
                  <span style={{ fontWeight: 'bold', fontSize: '14px', color: '#60a5fa' }}>+{point.points}</span>
                  <span style={{ fontWeight: 500, fontSize: '13px', color: '#fafafa', whiteSpace: 'normal', wordWrap: 'break-word' }}>
                    {point.reason}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: '12px',
              padding: '16px',
              backgroundColor: '#18181b',
              border: '1px solid rgba(37,99,235,0.2)',
              borderRadius: '12px',
            }}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#60a5fa" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ marginTop: '2px', flexShrink: 0 }}>
              <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
              <path d="m9 12 2 2 4-4" />
            </svg>
            <span style={{ fontSize: '13px', lineHeight: '1.5', color: '#fafafa', whiteSpace: 'normal', wordWrap: 'break-word' }}>
              {profile.ruleQuote}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}