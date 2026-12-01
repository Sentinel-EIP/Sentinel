import { useState } from 'react';
import { useAppStore, EducationArticleCategory, EducationArticle } from '../../store/useAppStore';

export default function ArticlesGuidesWidget() {
  const articles = useAppStore((state) => state.education?.articles ?? []);
  const categoryFilter = useAppStore((state) => state.educationCategoryFilter);
  const setCategoryFilter = useAppStore((state) => state.setEducationCategoryFilter);
  const [selectedArticle, setSelectedArticle] = useState<EducationArticle | null>(null);

  const categories: { id: EducationArticleCategory; label: string }[] = [
    { id: 'all', label: 'Tous' },
    { id: 'Gestion du risque', label: 'Gestion du risque' },
    { id: 'Analyse technique', label: 'Analyse technique' },
    { id: 'Psychologie du trading', label: 'Psychologie du trading' },
  ];

  const filtered = articles.filter((a) => categoryFilter === 'all' || a.category === categoryFilter);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
        <span style={{ fontSize: '11px', fontWeight: 'bold', letterSpacing: '1px', color: '#a1a1aa', textTransform: 'uppercase' }}>
          Articles & Guides
        </span>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {categories.map((cat) => (
            <button
              key={cat.id}
              onClick={() => setCategoryFilter(cat.id)}
              style={{
                padding: '6px 14px', fontSize: '12px', fontWeight: 'bold', borderRadius: '8px',
                backgroundColor: categoryFilter === cat.id ? '#2563eb' : '#18181b',
                color: categoryFilter === cat.id ? '#fafafa' : '#a1a1aa',
                border: `1px solid ${categoryFilter === cat.id ? '#2563eb' : '#27272a'}`,
                cursor: 'pointer', transition: 'all 0.2s'
              }}
            >
              {cat.label}
            </button>
          ))}
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '16px' }}>
        {filtered.map((art) => {
          const isBeginner = art.level === 'Débutant';
          return (
            <div
              key={art.id}
              onClick={() => setSelectedArticle(art)}
              style={{
                backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '12px',
                padding: '20px 24px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between',
                gap: '14px', cursor: 'pointer', transition: 'border-color 0.2s'
              }}
              onMouseEnter={(e) => e.currentTarget.style.borderColor = '#3f3f46'}
              onMouseLeave={(e) => e.currentTarget.style.borderColor = '#27272a'}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <div style={{ width: '28px', height: '28px', borderRadius: '6px', backgroundColor: '#27272a', display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#60a5fa', fontSize: '13px' }}>
                    {art.category === 'Gestion du risque' ? '🛡' : art.category === 'Analyse technique' ? '📈' : '⚡'}
                  </div>
                  <span style={{
                    padding: '3px 8px', borderRadius: '4px', fontSize: '11px', fontWeight: 'bold',
                    backgroundColor: isBeginner ? 'rgba(34, 197, 94, 0.14)' : 'rgba(234, 179, 8, 0.14)',
                    color: isBeginner ? '#4ade80' : '#eab308'
                  }}>
                    {art.level}
                  </span>
                </div>
                <span style={{ color: '#71717a', fontSize: '14px' }}>›</span>
              </div>

              <div>
                <h4 style={{ margin: '0 0 6px 0', fontSize: '15px', fontWeight: 'bold', color: '#fafafa' }}>{art.title}</h4>
                <p style={{ margin: 0, fontSize: '12px', color: '#a1a1aa', lineHeight: 1.5 }}>{art.summary}</p>
              </div>

              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: '8px' }}>
                <span style={{ padding: '4px 10px', borderRadius: '4px', fontSize: '11px', backgroundColor: '#27272a', color: '#a1a1aa' }}>
                  {art.category}
                </span>
                <span style={{ fontSize: '11px', color: '#71717a' }}>◷ {art.readTime}</span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Modale de lecture d'article */}
      {selectedArticle && (
        <div
          onClick={() => setSelectedArticle(null)}
          style={{ position: 'fixed', inset: 0, backgroundColor: 'rgba(0,0,0,0.75)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 200 }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            style={{ backgroundColor: '#18181b', border: '1px solid #27272a', borderRadius: '16px', padding: '28px', width: '520px', maxWidth: '92vw', display: 'flex', flexDirection: 'column', gap: '16px' }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '12px', color: '#60a5fa', fontWeight: 'bold' }}>{selectedArticle.category} · {selectedArticle.readTime}</span>
              <button onClick={() => setSelectedArticle(null)} style={{ background: 'transparent', border: 'none', color: '#a1a1aa', fontSize: '18px', cursor: 'pointer' }}>×</button>
            </div>
            <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 'bold', color: '#fafafa' }}>{selectedArticle.title}</h3>
            <p style={{ margin: 0, fontSize: '14px', color: '#e4e4e7', lineHeight: 1.6 }}>{selectedArticle.summary}</p>
          </div>
        </div>
      )}
    </div>
  );
}