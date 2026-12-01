import DailyTipsWidget from '../components/Education/DailyTipsWidget';
import PositionCalculatorWidget from '../components/Education/PositionCalculatorWidget';
import ArticlesGuidesWidget from '../components/Education/ArticlesGuidesWidget';
import MasterclassBannerWidget from '../components/Education/MasterclassBannerWidget';

export default function EducationPage() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '28px', width: '100%', maxWidth: '1400px', margin: '0 auto', paddingBottom: '28px', boxSizing: 'border-box' }}>
      
      {/* En-tête */}
      <div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '6px' }}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#3b82f6" strokeWidth="2"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>
          <h1 style={{ fontSize: '24px', fontWeight: 'bold', color: '#fafafa', margin: 0 }}>Formation</h1>
        </div>
        <p style={{ fontSize: '14px', color: '#a1a1aa', margin: 0 }}>Améliorez vos compétences en trading et en gestion du risque</p>
      </div>

      {/* Bloc 1 : Conseils de trading du jour */}
      <DailyTipsWidget />

      {/* Bloc 2 : Calculateur de taille de position */}
      <PositionCalculatorWidget />

      {/* Bloc 3 : Articles & Guides */}
      <ArticlesGuidesWidget />

      {/* Bloc 4 : Bannière Masterclass */}
      <MasterclassBannerWidget />
    </div>
  );
}