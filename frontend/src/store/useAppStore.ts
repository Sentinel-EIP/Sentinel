import { create } from 'zustand';
import { apiFetch } from '../api/client';
import { useAuth } from './useAuth';

// Récupère dynamiquement le jeton JWT courant depuis le store d'authentification
function getAuthToken(): string | null {
  return useAuth.getState().token;
}

// --- TYPES & INTERFACES ---
export type Timeframe = '5M' | '15M' | '1H' | '4H' | '1D' | '1W';
export type AnalyticsPeriod = '1M' | '3M' | '6M' | '1Y' | 'All';
export type SignalStatusFilter = 'all' | 'active' | 'closed';
export type SignalTypeFilter = 'all' | 'ACHAT' | 'VENTE' | 'ATTENTE';
export type EducationArticleCategory = 'all' | 'Gestion du risque' | 'Analyse technique' | 'Psychologie du trading';
export type NotificationCategoryFilter = 'all' | 'signals' | 'alerts' | 'ai' | 'system';
export type SettingsTabId = 'profile' | 'notifications' | 'risk' | 'appearance' | 'connections' | 'security';
export type CandleColorScheme = 'classic' | 'monochrome' | 'blueRed';
export type InterfaceLevel = 'beginner' | 'intermediate' | 'expert';

export interface MarketStatsData {
  scoreLabel: string;
  scoreValue: 'neutral' | 'warning' | 'danger' | 'success';
  bullishPercent: number;
  bearishPercent: number;
  volatilityLabel: string;
  volatilityLevel: 'low' | 'medium' | 'high';
}

export interface TickerData {
  id: string;
  pair: string;
  fullName: string;
  tradingViewSymbol: string;
  price: number;
  change24h: number;
}

export interface CandleData {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface AlertData {
  id: string;
  assetId: string;
  pair: string;
  confidence: number;
  title: string;
  time: string;
  type: 'setup' | 'warning' | 'info';
  isRead: boolean;
}

export interface UserProfileData {
  username: string;
  initials: string;
  level: number;
  maxLevel: number;
  xpPercentage: number;
  badgeLabel: string;
  ruleQuote: string;
  recentPoints: { id: string; points: number; reason: string }[];
}

export interface ActiveAlert {
  id: string;
  status: 'warning' | 'info' | 'success';
  message: string;
  time: string;
}

export interface AIAssistantData {
  tradeStatus: { label: string; riskLevel: string; description: string };
  analysis: {
    id: string;
    type: 'bearish' | 'bullish' | 'volatility' | 'support' | 'resistance';
    title: string;
    subtitle: string;
  }[];
  suggestedAction: string;
  confidenceScore: number;
}

export interface RiskIndicatorsData {
  volatility: { value: number; label: string };
  sentiment: { value: number; label: string };
  trendStrength: { value: number; label: string };
  globalScore: { value: number; label: string };
}

export interface MarketAsset {
  id: string;
  symbol: string;
  name: string;
  price: number;
  change24h: number;
  volume24h: string;
  marketCap: string;
  isFavorite: boolean;
  category: 'crypto' | 'defi';
  sparkline7d: number[];
}

export interface TradingBehaviorData {
  overtradingAlert: { active: boolean; title: string; badge: string; message: string };
  riskExposure: { amountUSD: number; percentage: number; label: string };
  stats: { tradesToday: number; tradesStatus: string; winRate: number; winRateStatus: string };
  suggestion: string;
}

export interface TradeAssistantData {
  entryPrice: number;
  stopLoss: { price: number; percentage: number; label: string };
  takeProfit: { price: number; percentage: number; label: string };
  riskRewardRatio: string;
  riskWeight: number;
  rewardWeight: number;
  positionSize: { amountAsset: number; symbol: string; amountUSD: number; label: string };
}

export interface SessionVolatilityData {
  timezoneLabel: string;
  currentTime: string;
  currentHourDecimal: number;
  peakNote: string;
  currentLevelLabel: string;
  sessions: { name: string; isOpen: boolean; ranges: [number, number][] }[];
  hourlyCurve: number[];
}

export interface MarketOverviewData {
  totalCap: { value: string; change: number };
  volume24h: { value: string; change: number };
  btcDominance: { value: string; change: number };
  fearAndGreed: { value: number; label: string; status: 'greed' | 'fear' | 'neutral' };
}

export interface UserPreferences {
  language: 'FR' | 'EN';
  displayedTickersCount: number;
  maxDailyTrades: number;
  maxDailyLossPercent: number;
  notificationsEnabled: boolean;
}

export interface AnalyticsData {
  kpis: {
    totalPnl: { value: string; isPositive: boolean; subtitle: string };
    winRate: { value: string; subtitle: string };
    avgProfit: { value: string; isPositive: boolean; subtitle: string };
    sharpeRatio: { value: string; subtitle: string };
  };
  cumulativePnl: { month: string; value: number }[];
  monthlyPnl: { month: string; value: number }[];
  assetPerformance: { symbol: string; percentage: number }[];
  weeklyVolume: { day: string; volume: number; trades: number }[];
  recentTrades: {
    id: string;
    assetId: string;
    pair: string;
    type: 'Long' | 'Short';
    entry: string;
    exit: string;
    size: string;
    pnl: number;
    date: string;
    status: 'fermé' | 'ouvert';
  }[];
}

export interface OpenPositionItem {
  id: string;
  assetId: string;
  pair: string;
  side: 'Long' | 'Short';
  investedUSD: number;
  entryPrice: number;
  currentPrice: number;
  stopLoss: number;
  takeProfit: number;
  pnlUSD: number;
  pnlPercent: number;
}

export interface PortfolioHoldingItem {
  id: string;
  symbol: string;
  name: string;
  color: string;
  quantity: number;
  avgCost: number;
  currentPrice: number;
  valueUSD: number;
  pnlUSD: number;
  pnlPercent: number;
  allocationPercent: number;
}

export interface PortfolioData {
  summary: {
    totalValueUSD: number;
    totalPnlUSD: number;
    totalPnlPercent: number;
    change24hUSD: number;
    change24hPercent: number;
  };
  history: { month: string; value: number }[];
  openPositions: OpenPositionItem[];
  holdings: PortfolioHoldingItem[];
}

export interface AISignalItem {
  id: string;
  assetId: string;
  pair: string;
  action: 'ACHAT' | 'VENTE' | 'ATTENTE';
  timeframe: Timeframe;
  statusLabel: string;
  statusType: 'active' | 'triggered' | 'expired' | 'tp_hit' | 'sl_hit';
  isActiveGroup: boolean;
  description: string;
  entry: string;
  stop: string;
  target: string;
  pnl?: number;
  confidence: number;
  strength: 'Fort' | 'Modéré' | 'Faible';
  riskReward: string;
  timeAgo: string;
}

export interface AISignalsData {
  kpis: { signalsToday: number; activeSignals: number; winRate30d: number; avgReturn: number };
  items: AISignalItem[];
}

export interface EducationArticle {
  id: string;
  level: 'Débutant' | 'Intermédiaire';
  title: string;
  summary: string;
  category: Exclude<EducationArticleCategory, 'all'>;
  readTime: string;
}

export interface EducationData {
  dailyTips: { id: string; category: 'risk' | 'journal' | 'patience' | 'stoploss' | 'orders'; text: string; isBookmarked: boolean }[];
  calculator: { accountCapital: number; riskPercent: number; entryPrice: number; stopLossPrice: number };
  articles: EducationArticle[];
  masterclass: { title: string; description: string; videosCount: number; totalDuration: string; priceLabel: string; started: boolean };
}

export interface NotificationItem {
  id: string;
  category: Exclude<NotificationCategoryFilter, 'all'>;
  title: string;
  description: string;
  timeAgo: string;
  isRead: boolean;
  dotColor?: 'red' | 'orange';
  assetId?: string;
}

export interface SettingsData {
  profile: {
    username: string;
    email: string;
    currency: 'USD' | 'EUR' | 'GBP';
    timezone: 'UTC+0' | 'UTC+1' | 'UTC+2' | 'UTC-5';
    avatarColor: string;
  };
  notifications: {
    pushEnabled: boolean;
    emailEnabled: boolean;
    soundEnabled: boolean;
    aiSignalsEnabled: boolean;
    priceAlertsEnabled: boolean;
    riskWarningsEnabled: boolean;
    dailySummaryEnabled: boolean;
    minConfidence: number;
    signalTimeframes: '1H + 4H' | '15M + 1H' | '4H + 1D' | 'Toutes';
    hiddenAssetSetups: boolean;
  };
  riskLimits: {
    maxRiskPerTrade: number;
    defaultStopLoss: number;
    autoStopLoss: boolean;
    maxDailyTrades: number;
    maxDailyLoss: number;
    overtradingDetection: boolean;
    tradeConfirmation: boolean;
    aiRiskSensitivity: 'Conservatrice' | 'Modérée' | 'Agressive';
  };
  appearance: {
    compactMode: boolean;
    animations: boolean;
    defaultTimeframe: Timeframe;
    priceDecimals: '2' | '4' | 'Auto';
    interfaceLevel: InterfaceLevel;
    candleScheme: CandleColorScheme;
  };
  connections: {
    exchanges: {
      id: string;
      shortLabel: string;
      name: string;
      subtitle: string;
      connected: boolean;
    }[];
    dataFeeds: {
      id: string;
      name: string;
      description: string;
      status?: 'Active' | 'Inactive';
    }[];
  };
  security: {
    passwordLastChanged: string;
    twoFactorEnabled: boolean;
    activeDevicesCount: number;
    apiKeys: {
      id: string;
      name: string;
      subtitle: string;
      status: 'active' | 'revoked';
    }[];
    auditLog: {
      id: string;
      action: string;
      detail: string;
      timeAgo: string;
    }[];
  };
}

// --- MOTEUR DE SÉRIES TEMPORELLES RÉALISTES ---
function seededRandom(seed: number) {
  let t = seed + 0x6D2B79F5;
  return () => {
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function buildRealisticCandles(
  tickerId: string,
  timeframe: Timeframe,
  targetEndPrice: number,
  change24h: number,
  count = 80
): CandleData[] {
  const stepMap: Record<Timeframe, number> = {
    '5M': 300,
    '15M': 900,
    '1H': 3600,
    '4H': 14400,
    '1D': 86400,
    '1W': 604800,
  };
  const stepSeconds = stepMap[timeframe];
  const decimals = targetEndPrice < 1 ? 4 : 2;
  const seedBase = tickerId.split('').reduce((acc, c, i) => acc + c.charCodeAt(0) * (i + 17) * 31, 0) + stepSeconds;
  const rand = seededRandom(seedBase);

  const rawCloses: number[] = [100];
  let regimeDrift = (rand() - 0.48) * 0.6;

  for (let i = 1; i < count; i++) {
    if (i % 11 === 0) {
      regimeDrift = (rand() - 0.48) * 0.9;
    }
    const shock = (rand() - 0.5) * 2.2 + (rand() - 0.5) * 1.4;
    const stepPct = (regimeDrift + shock) * 0.0045;
    rawCloses.push(rawCloses[i - 1] * (1 + stepPct));
  }

  const desiredTotalReturn = (change24h / 100) * 1.8;
  const targetStartPrice = targetEndPrice / (1 + desiredTotalReturn);
  const rawStart = rawCloses[0];
  const rawEnd = rawCloses[rawCloses.length - 1];

  const scaledCloses = rawCloses.map((val, idx) => {
    const progress = idx / (count - 1);
    const baseline = targetStartPrice + (targetEndPrice - targetStartPrice) * progress;
    const rawLinear = rawStart + (rawEnd - rawStart) * progress;
    const deviationRatio = (val - rawLinear) / rawStart;
    return Math.max(targetEndPrice * 0.4, baseline + targetEndPrice * deviationRatio * 1.6);
  });
  scaledCloses[scaledCloses.length - 1] = targetEndPrice;

  const nowUnix = Math.floor(new Date('2026-11-18T14:00:00Z').getTime() / 1000);
  const startTime = nowUnix - count * stepSeconds;

  const candles: CandleData[] = [];
  for (let i = 0; i < count; i++) {
    const open = i === 0 ? scaledCloses[0] * (1 - (rand() - 0.5) * 0.004) : candles[i - 1].close;
    const close = scaledCloses[i];
    const bodySize = Math.abs(close - open);
    const minVol = targetEndPrice * 0.0022;
    const upperWick = (bodySize * 0.6 + minVol) * rand() * 1.4;
    const lowerWick = (bodySize * 0.6 + minVol) * rand() * 1.4;

    candles.push({
      time: startTime + i * stepSeconds,
      open: Number(open.toFixed(decimals)),
      high: Number((Math.max(open, close) + upperWick).toFixed(decimals)),
      low: Number((Math.min(open, close) - lowerWick).toFixed(decimals)),
      close: Number(close.toFixed(decimals)),
    });
  }

  return candles;
}

function build7dSparkline(tickerId: string, price: number, change24h: number): number[] {
  const candles4h = buildRealisticCandles(tickerId, '4H', price, change24h, 42);
  return candles4h.map((c) => c.close);
}

export function computeTradeAssistant(
  ticker: TickerData,
  riskLimits: SettingsData['riskLimits'],
  portfolioTotalValueUSD: number
): TradeAssistantData {
  const decimals = ticker.price < 1 ? 4 : 2;
  const slPct = Math.max(0.5, riskLimits.defaultStopLoss);
  const rewardMultiple =
    riskLimits.aiRiskSensitivity === 'Conservatrice'
      ? 1.52
      : riskLimits.aiRiskSensitivity === 'Agressive'
        ? 2.2
        : 1.9;
  const tpPct = Number((slPct * rewardMultiple).toFixed(2));

  const stopLossPrice = Number((ticker.price * (1 - slPct / 100)).toFixed(decimals));
  const takeProfitPrice = Number((ticker.price * (1 + tpPct / 100)).toFixed(decimals));
  const symbol = ticker.pair.split('/')[0];

  const capital = portfolioTotalValueUSD > 0 ? portfolioTotalValueUSD : 108080.82;
  const maxRiskUSD = capital * (riskLimits.maxRiskPerTrade / 100);
  const positionUSD = Math.round(maxRiskUSD / (slPct / 100));
  const amountAsset = Number((positionUSD / ticker.price).toFixed(ticker.price < 10 ? 2 : 4));

  return {
    entryPrice: ticker.price,
    stopLoss: {
      price: stopLossPrice,
      percentage: -slPct,
      label: riskLimits.autoStopLoss ? 'Stop-Loss auto actif' : 'Protection conservatrice',
    },
    takeProfit: {
      price: takeProfitPrice,
      percentage: tpPct,
      label: 'Objectif de résistance',
    },
    riskRewardRatio: `1:${rewardMultiple.toFixed(2)}`,
    riskWeight: 1,
    rewardWeight: rewardMultiple,
    positionSize: {
      amountAsset,
      symbol,
      amountUSD: positionUSD,
      label: `Basé sur la règle des ${riskLimits.maxRiskPerTrade} % de risque`,
    },
  };
}

// Recalcule la synthèse ET la répartition de l'allocation
function recalculatePortfolioSummary(
  holdings: PortfolioHoldingItem[],
  openPositions: OpenPositionItem[],
  prevSummary: PortfolioData['summary']
): { summary: PortfolioData['summary'], holdings: PortfolioHoldingItem[] } {
  const holdingsValue = holdings.reduce((acc, h) => acc + (h.valueUSD || 0), 0);
  const holdingsPnl = holdings.reduce((acc, h) => acc + (h.pnlUSD || 0), 0);
  const openPnl = openPositions.reduce((acc, p) => acc + (p.pnlUSD || 0), 0);

  const totalPnlUSD = Number((holdingsPnl + openPnl).toFixed(2));
  const totalValueUSD = Number((holdingsValue + openPnl).toFixed(2));
  
  // Prévenir la division par zéro ou NaN
  const costBasis = Math.max(1, totalValueUSD - totalPnlUSD);
  const totalPnlPercent = costBasis > 0 ? Number(((totalPnlUSD / costBasis) * 100).toFixed(2)) : 0;

  // Recalcul des allocations
  const updatedHoldings = holdings.map(h => ({
    ...h,
    allocationPercent: holdingsValue > 0 ? Number(((h.valueUSD / holdingsValue) * 100).toFixed(2)) : 0
  }));

  return {
    summary: {
      ...prevSummary,
      totalValueUSD: isNaN(totalValueUSD) ? 0 : totalValueUSD,
      totalPnlUSD: isNaN(totalPnlUSD) ? 0 : totalPnlUSD,
      totalPnlPercent: isNaN(totalPnlPercent) ? 0 : totalPnlPercent,
    },
    holdings: updatedHoldings
  };
}

// --- DONNÉES INITIALES (FALLBACK API) ---
export const mockPreferences: UserPreferences = {
  language: 'FR',
  displayedTickersCount: 4, // 4 maximum comme demandé
  maxDailyTrades: 8,
  maxDailyLossPercent: 3,
  notificationsEnabled: true,
};

export const mockMarketOverview: MarketOverviewData = {
  totalCap: { value: '$2.67T', change: 1.4 },
  volume24h: { value: '$89.4B', change: -3.2 },
  btcDominance: { value: '49.8%', change: 0.3 },
  fearAndGreed: { value: 62, label: 'Avidité', status: 'greed' },
};

export const mockMarketStats: MarketStatsData = {
  scoreLabel: 'Neutre - Risque modéré',
  scoreValue: 'warning',
  bullishPercent: 42,
  bearishPercent: 35,
  volatilityLabel: 'Élevée',
  volatilityLevel: 'high',
};

export const mockTickers: TickerData[] = [
  { id: 'btc', pair: 'BTC/USD', fullName: 'Bitcoin / Dollar américain', tradingViewSymbol: 'BINANCE:BTCUSDT', price: 67845.32, change24h: 2.34 },
  { id: 'eth', pair: 'ETH/USD', fullName: 'Ethereum / Dollar américain', tradingViewSymbol: 'BINANCE:ETHUSDT', price: 3812.45, change24h: 1.87 },
  { id: 'sol', pair: 'SOL/USD', fullName: 'Solana / Dollar américain', tradingViewSymbol: 'BINANCE:SOLUSDT', price: 142.67, change24h: 4.12 },
  { id: 'bnb', pair: 'BNB/USD', fullName: 'BNB / Dollar américain', tradingViewSymbol: 'BINANCE:BNBUSDT', price: 398.21, change24h: -0.53 },
  { id: 'ada', pair: 'ADA/USD', fullName: 'Cardano / Dollar américain', tradingViewSymbol: 'BINANCE:ADAUSDT', price: 0.4823, change24h: 3.21 },
  { id: 'xrp', pair: 'XRP/USD', fullName: 'XRP / Dollar américain', tradingViewSymbol: 'BINANCE:XRPUSDT', price: 0.5812, change24h: -3.45 },
  { id: 'avax', pair: 'AVAX/USD', fullName: 'Avalanche / Dollar américain', tradingViewSymbol: 'BINANCE:AVAXUSDT', price: 38.92, change24h: 4.11 },
  { id: 'link', pair: 'LINK/USD', fullName: 'Chainlink / Dollar américain', tradingViewSymbol: 'BINANCE:LINKUSDT', price: 14.72, change24h: 2.89 },
];

export const mockMarketAssets: MarketAsset[] = [
  { id: 'btc', symbol: 'BTC', name: 'Bitcoin', price: 67845.32, change24h: 2.34, volume24h: '$28.4B', marketCap: '$1.33T', isFavorite: true, category: 'crypto', sparkline7d: build7dSparkline('btc', 67845.32, 2.34) },
  { id: 'eth', symbol: 'ETH', name: 'Ethereum', price: 3512.88, change24h: -1.12, volume24h: '$14.2B', marketCap: '$421B', isFavorite: true, category: 'crypto', sparkline7d: build7dSparkline('eth', 3512.88, -1.12) },
  { id: 'bnb', symbol: 'BNB', name: 'BNB', price: 612.30, change24h: 0.88, volume24h: '$2.1B', marketCap: '$91B', isFavorite: false, category: 'crypto', sparkline7d: build7dSparkline('bnb', 612.30, 0.88) },
  { id: 'sol', symbol: 'SOL', name: 'Solana', price: 178.45, change24h: 5.67, volume24h: '$4.8B', marketCap: '$84B', isFavorite: false, category: 'crypto', sparkline7d: build7dSparkline('sol', 178.45, 5.67) },
  { id: 'xrp', symbol: 'XRP', name: 'XRP', price: 0.5812, change24h: -3.45, volume24h: '$3.2B', marketCap: '$65B', isFavorite: false, category: 'crypto', sparkline7d: build7dSparkline('xrp', 0.5812, -3.45) },
  { id: 'ada', symbol: 'ADA', name: 'Cardano', price: 0.4521, change24h: 1.23, volume24h: '$0.9B', marketCap: '$16B', isFavorite: false, category: 'crypto', sparkline7d: build7dSparkline('ada', 0.4521, 1.23) },
  { id: 'avax', symbol: 'AVAX', name: 'Avalanche', price: 38.92, change24h: 4.11, volume24h: '$0.7B', marketCap: '$16B', isFavorite: false, category: 'crypto', sparkline7d: build7dSparkline('avax', 38.92, 4.11) },
  { id: 'link', symbol: 'LINK', name: 'Chainlink', price: 14.72, change24h: 2.89, volume24h: '$0.6B', marketCap: '$9B', isFavorite: false, category: 'defi', sparkline7d: build7dSparkline('link', 14.72, 2.89) },
];

export const mockAlerts: AlertData[] = [
  { id: 'a1', assetId: 'eth', pair: 'ETH/USD', confidence: 82, title: 'Cassure de résistance, volume en hausse', time: '14:23', type: 'setup', isRead: false },
  { id: 'a2', assetId: 'sol', pair: 'SOL/USD', confidence: 74, title: 'Retest de support, RSI survendu', time: '13:47', type: 'setup', isRead: false },
];

export const mockUserProfile: UserProfileData = {
  username: 'trader_pro',
  initials: 'TP',
  level: 24,
  maxLevel: 100,
  xpPercentage: 35,
  badgeLabel: 'Discipline',
  ruleQuote: 'Ton niveau monte quand tu respectes tes propres règles, pas quand tu trades plus.',
  recentPoints: [
    { id: 'p1', points: 3, reason: 'Daily loss limit respected' },
    { id: 'p2', points: 2, reason: 'Stop-loss defined and respected' },
    { id: 'p3', points: 1, reason: 'Daily trade limit respected' },
  ],
};

export const mockActiveAlerts: ActiveAlert[] = [
  { id: '1', status: 'warning', message: 'Forte volatilité détectée', time: '2 min' },
  { id: '2', status: 'info', message: 'Alerte de prix déclenchée', time: '15 min' },
  { id: '3', status: 'success', message: 'Nouvelle opportunité de trading', time: '1 h' },
];

export const mockSettingsData: SettingsData = {
  profile: {
    username: 'trader_pro',
    email: 'user@example.com',
    currency: 'USD',
    timezone: 'UTC+0',
    avatarColor: '#2563eb',
  },
  notifications: {
    pushEnabled: true,
    emailEnabled: false,
    soundEnabled: true,
    aiSignalsEnabled: true,
    priceAlertsEnabled: true,
    riskWarningsEnabled: true,
    dailySummaryEnabled: true,
    minConfidence: 70,
    signalTimeframes: '1H + 4H',
    hiddenAssetSetups: false,
  },
  riskLimits: {
    maxRiskPerTrade: 1,
    defaultStopLoss: 2,
    autoStopLoss: false,
    maxDailyTrades: 8,
    maxDailyLoss: 3,
    overtradingDetection: true,
    tradeConfirmation: true,
    aiRiskSensitivity: 'Modérée',
  },
  appearance: {
    compactMode: false,
    animations: true,
    defaultTimeframe: '1H',
    priceDecimals: '2',
    interfaceLevel: 'intermediate',
    candleScheme: 'classic', // Remis en classique (Vert/Rouge)
  },
  connections: {
    exchanges: [
      { id: 'binance', shortLabel: 'Bi', name: 'Binance', subtitle: 'Spot & Futures • API lecture seule', connected: true },
      { id: 'coinbase', shortLabel: 'Co', name: 'Coinbase', subtitle: 'Non connecté', connected: false },
      { id: 'kraken', shortLabel: 'Kr', name: 'Kraken', subtitle: 'Non connecté', connected: false },
      { id: 'bybit', shortLabel: 'By', name: 'Bybit', subtitle: 'Non connecté', connected: false },
    ],
    dataFeeds: [
      { id: 'coingecko', name: 'CoinGecko', description: 'Fournisseur de données de marché • Version gratuite', status: 'Active' },
      { id: 'cryptocompare', name: 'CryptoCompare', description: 'Données d\'actualités et de sentiment', status: 'Inactive' },
      { id: 'tradingview', name: 'TradingView Webhooks', description: 'Recevoir des signaux depuis les alertes TradingView' },
    ],
  },
  security: {
    passwordLastChanged: 'Modifié il y a 30 jours',
    twoFactorEnabled: false,
    activeDevicesCount: 2,
    apiKeys: [
      { id: 'key-1', name: 'Binance Main', subtitle: 'Créée le 12 Juin 2025 • Lecture seule', status: 'active' },
      { id: 'key-2', name: 'TradingView', subtitle: 'Créée le 3 Août 2025 • Webhook', status: 'active' },
    ],
    auditLog: [
      { id: 'aud-1', action: 'Connexion', detail: 'Chrome • Paris, FR', timeAgo: 'il y a 2 min' },
      { id: 'aud-2', action: 'Clé API créée', detail: 'TradingView webhook', timeAgo: '3 Août' },
      { id: 'aud-3', action: 'Mot de passe modifié', detail: 'Application Web', timeAgo: '1 Août' },
      { id: 'aud-4', action: 'Connexion', detail: 'Mobile • Paris, FR', timeAgo: '28 Juil.' },
    ],
  },
};

export const mockAIAssistant: AIAssistantData = {
  tradeStatus: {
    label: 'Trade Déconseillé',
    riskLevel: 'Risque élevé',
    description: "Conditions de marché défavorables. Plusieurs indicateurs de risque suggèrent d'attendre une meilleure entrée.",
  },
  analysis: [
    { id: 'an1', type: 'bearish', title: 'Momentum baissier détecté sur les 4 dernières heures', subtitle: 'Confiance : 78 %' },
    { id: 'an2', type: 'volatility', title: 'Forte volatilité attendue dans les 2 prochaines heures', subtitle: 'Basé sur les actualités' },
    { id: 'an3', type: 'support', title: 'Support identifié à 66 500 $', subtitle: 'Support historique solide' },
  ],
  suggestedAction: "Attendre que le prix se stabilise près du support (66 500 $) ou que la volatilité diminue avant d'ouvrir une position.",
  confidenceScore: 78,
};

export const mockRiskIndicators: RiskIndicatorsData = {
  volatility: { value: 82, label: 'Élevée' },
  sentiment: { value: 65, label: 'Baissier' },
  trendStrength: { value: 58, label: 'Modérée' },
  globalScore: { value: 68, label: 'Modéré-Élevé' },
};

export const mockTradingBehavior: TradingBehaviorData = {
  overtradingAlert: {
    active: true,
    title: 'Alerte de surtrading',
    badge: 'Avertissement',
    message: "Vous avez effectué 12 trades aujourd'hui. Envisagez une pause pour éviter les décisions émotionnelles.",
  },
  riskExposure: {
    amountUSD: 12450,
    percentage: 75,
    label: 'Vous utilisez 75 % de votre limite de risque recommandée',
  },
  stats: {
    tradesToday: 12,
    tradesStatus: 'Au-dessus de la moy.',
    winRate: 58,
    winRateStatus: 'Bien',
  },
  suggestion: "Réduisez la taille des positions jusqu'à ce que l'exposition au risque soit en dessous de 50 %",
};

export const mockSessionVolatility: SessionVolatilityData = {
  timezoneLabel: 'Heure de Vilnius',
  currentTime: '05:13',
  currentHourDecimal: 5.21,
  peakNote: 'Londres / New York · Pic de volatilité de la journée',
  currentLevelLabel: 'Volatilité faible',
  sessions: [
    { name: 'Sydney', isOpen: true, ranges: [[0, 8], [23, 24]] },
    { name: 'Tokyo', isOpen: true, ranges: [[2, 11]] },
    { name: 'Londres', isOpen: false, ranges: [[10, 19]] },
    { name: 'New York', isOpen: false, ranges: [[15, 24]] },
  ],
  hourlyCurve: [22, 18, 17, 19, 21, 24, 30, 42, 48, 41, 38, 45, 62, 78, 74, 65, 52, 40, 28, 22],
};

export const mockAnalyticsData: AnalyticsData = {
  kpis: {
    totalPnl: { value: '+$15,690', isPositive: true, subtitle: 'Tout le temps' },
    winRate: { value: '68.4%', subtitle: '90 derniers trades' },
    avgProfit: { value: '+$892', isPositive: true, subtitle: 'Par trade gagnant' },
    sharpeRatio: { value: '1.84', subtitle: 'Rendement ajusté au risque' },
  },
  cumulativePnl: [
    { month: 'Jan', value: 1200 }, { month: 'Feb', value: 950 }, { month: 'Mar', value: 3100 },
    { month: 'Apr', value: 3900 }, { month: 'May', value: 3400 }, { month: 'Jun', value: 6600 },
    { month: 'Jul', value: 5500 }, { month: 'Aug', value: 10300 }, { month: 'Sep', value: 11050 },
    { month: 'Oct', value: 10630 }, { month: 'Nov', value: 12550 }, { month: 'Dec', value: 15690 },
  ],
  monthlyPnl: [
    { month: 'Jan', value: 1200 }, { month: 'Feb', value: -350 }, { month: 'Mar', value: 2150 },
    { month: 'Apr', value: 900 }, { month: 'May', value: -600 }, { month: 'Jun', value: 3200 },
    { month: 'Jul', value: -1100 }, { month: 'Aug', value: 4800 }, { month: 'Sep', value: 750 },
    { month: 'Oct', value: -250 }, { month: 'Nov', value: 1920 }, { month: 'Dec', value: 3140 },
  ],
  assetPerformance: [
    { symbol: 'BTC', percentage: 34.2 }, { symbol: 'ETH', percentage: 18.7 },
    { symbol: 'SOL', percentage: 62.1 }, { symbol: 'BNB', percentage: -8.3 },
    { symbol: 'ADA', percentage: -14.6 }, { symbol: 'LINK', percentage: 28.9 },
  ],
  weeklyVolume: [
    { day: 'Mon', volume: 24500, trades: 8 }, { day: 'Tue', volume: 18200, trades: 6 },
    { day: 'Wed', volume: 31400, trades: 11 }, { day: 'Thu', volume: 22800, trades: 7 },
    { day: 'Fri', volume: 41200, trades: 14 }, { day: 'Sat', volume: 13500, trades: 4 },
    { day: 'Sun', volume: 8900, trades: 3 },
  ],
  recentTrades: [
    { id: 't1', assetId: 'btc', pair: 'BTC/USD', type: 'Long', entry: '$63 200', exit: '$67 845', size: '0.5 BTC', pnl: 2322.5, date: 'Aug 28', status: 'fermé' },
    { id: 't2', assetId: 'eth', pair: 'ETH/USD', type: 'Short', entry: '$3 620', exit: '$3 512', size: '2.0 ETH', pnl: 216.0, date: 'Aug 27', status: 'fermé' },
    { id: 't3', assetId: 'sol', pair: 'SOL/USD', type: 'Long', entry: '$165', exit: '$178,45', size: '10 SOL', pnl: 134.5, date: 'Aug 25', status: 'fermé' },
    { id: 't4', assetId: 'bnb', pair: 'BNB/USD', type: 'Long', entry: '$635', exit: '$612', size: '1.5 BNB', pnl: -34.5, date: 'Aug 24', status: 'fermé' },
    { id: 't5', assetId: 'btc', pair: 'BTC/USD', type: 'Long', entry: '$64 800', exit: '—', size: '0.3 BTC', pnl: 914.0, date: 'Aug 30', status: 'ouvert' },
  ],
};

export const mockPortfolioData: PortfolioData = {
  summary: {
    totalValueUSD: 108080.82,
    totalPnlUSD: 13129.82,
    totalPnlPercent: 13.83,
    change24hUSD: 1842,
    change24hPercent: 1.73,
  },
  history: [
    { month: 'Jan', value: 82000 },
    { month: 'Feb', value: 79400 },
    { month: 'Mar', value: 91200 },
    { month: 'Apr', value: 95800 },
    { month: 'May', value: 89100 },
    { month: 'Jun', value: 102400 },
    { month: 'Jul', value: 97600 },
    { month: 'Aug', value: 108080.82 },
  ],
  openPositions: [
    { id: 'pos-1', assetId: 'btc', pair: 'BTC/USD', side: 'Long', investedUSD: 19436, entryPrice: 64800, currentPrice: 67845, stopLoss: 63000, takeProfit: 72000, pnlUSD: 913.50, pnlPercent: 4.7 },
    { id: 'pos-2', assetId: 'sol', pair: 'SOL/USD', side: 'Long', investedUSD: 3225, entryPrice: 162, currentPrice: 178.45, stopLoss: 155, takeProfit: 200, pnlUSD: 329.00, pnlPercent: 10.2 },
  ],
  holdings: [
    { id: 'btc', symbol: 'BTC', name: 'Bitcoin', color: '#3b82f6', quantity: 0.845, avgCost: 58200, currentPrice: 67845.32, valueUSD: 57329.00, pnlUSD: 8150.00, pnlPercent: 16.57, allocationPercent: 53.0 },
    { id: 'eth', symbol: 'ETH', name: 'Ethereum', color: '#8b5cf6', quantity: 8.2, avgCost: 3200, currentPrice: 3512.88, valueUSD: 28805.62, pnlUSD: 2565.62, pnlPercent: 9.78, allocationPercent: 26.7 },
    { id: 'sol', symbol: 'SOL', name: 'Solana', color: '#22c55e', quantity: 45, avgCost: 142, currentPrice: 178.45, valueUSD: 8030.25, pnlUSD: 1640.25, pnlPercent: 25.67, allocationPercent: 7.4 },
    { id: 'bnb', symbol: 'BNB', name: 'BNB', color: '#f59e0b', quantity: 12.5, avgCost: 580, currentPrice: 612.30, valueUSD: 7653.75, pnlUSD: 403.75, pnlPercent: 5.57, allocationPercent: 7.1 },
    { id: 'link', symbol: 'LINK', name: 'Chainlink', color: '#ef4444', quantity: 280, avgCost: 12.4, currentPrice: 14.72, valueUSD: 4121.60, pnlUSD: 649.60, pnlPercent: 18.71, allocationPercent: 3.8 },
    { id: 'avax', symbol: 'AVAX', name: 'Avalanche', color: '#06b6d4', quantity: 55, avgCost: 44, currentPrice: 38.92, valueUSD: 2140.60, pnlUSD: -279.40, pnlPercent: -11.55, allocationPercent: 2.0 },
  ],
};

export const mockAISignalsData: AISignalsData = {
  kpis: { signalsToday: 7, activeSignals: 3, winRate30d: 72, avgReturn: 8.4 },
  items: [
    { id: 'sig-1', assetId: 'btc', pair: 'BTC/USD', action: 'ACHAT', timeframe: '4H', statusLabel: 'Actif', statusType: 'active', isActiveGroup: true, description: 'Forte confluence de support à 66 500 $ avec rebond du RSI survendu. Augmentation du volume.', entry: '66 500 $', stop: '64 200 $', target: '72 000 $', confidence: 84, strength: 'Fort', riskReward: '1:2.4', timeAgo: 'il y a 2 min' },
    { id: 'sig-2', assetId: 'eth', pair: 'ETH/USD', action: 'VENTE', timeframe: '1H', statusLabel: 'Actif', statusType: 'active', isActiveGroup: true, description: 'Divergence baissière sur le RSI. Rejet du prix sur la résistance. Perte d\'élan.', entry: '3 580 $', stop: '3 700 $', target: '3 200 $', confidence: 71, strength: 'Modéré', riskReward: '1:3.2', timeAgo: 'il y a 18 min' },
    { id: 'sig-3', assetId: 'sol', pair: 'SOL/USD', action: 'ACHAT', timeframe: '1D', statusLabel: 'Déclenché', statusType: 'triggered', isActiveGroup: true, description: 'Cassure confirmée au-dessus de la MM 50 jours avec un volume élevé. Catalyseur d\'actualités de l\'écosystème.', entry: '172 $', stop: '165 $', target: '195 $', pnl: 329, confidence: 88, strength: 'Fort', riskReward: '1:3.3', timeAgo: 'il y a 1h' },
    { id: 'sig-4', assetId: 'bnb', pair: 'BNB/USD', action: 'ATTENTE', timeframe: '1H', statusLabel: 'Actif', statusType: 'active', isActiveGroup: true, description: 'Phase de consolidation. Pas de biais directionnel clair. Attendre la confirmation de cassure.', entry: '600 $', stop: '585 $', target: '640 $', confidence: 52, strength: 'Faible', riskReward: '1:2.7', timeAgo: 'il y a 2h' },
    { id: 'sig-5', assetId: 'avax', pair: 'AVAX/USD', action: 'ACHAT', timeframe: '4H', statusLabel: 'Expiré', statusType: 'expired', isActiveGroup: false, description: 'Configuration d\'accumulation identifiée. Formation de creux plus élevés. Configuration de cassure potentielle.', entry: '36 $', stop: '33 $', target: '44 $', confidence: 67, strength: 'Modéré', riskReward: '1:2.7', timeAgo: 'il y a 3h' },
    { id: 'sig-6', assetId: 'link', pair: 'LINK/USD', action: 'ACHAT', timeframe: '1D', statusLabel: 'TP atteint ✓', statusType: 'tp_hit', isActiveGroup: false, description: 'Cassure technique + fondamentaux : nouvelles intégrations. Fort potentiel haussier.', entry: '13,5 $', stop: '12 $', target: '17 $', pnl: 462, confidence: 79, strength: 'Fort', riskReward: '1:2.3', timeAgo: 'il y a 5h' },
    { id: 'sig-7', assetId: 'xrp', pair: 'XRP/USD', action: 'VENTE', timeframe: '4H', statusLabel: 'SL atteint ✗', statusType: 'sl_hit', isActiveGroup: false, description: 'Rejet de la résistance à 0,60 $. Le sentiment devient négatif. Environnement de réduction des risques.', entry: '0,59 $', stop: '0,64 $', target: '0,49 $', pnl: -85, confidence: 63, strength: 'Modéré', riskReward: '1:2.0', timeAgo: 'il y a 8h' },
  ],
};

export const mockEducationData: EducationData = {
  dailyTips: [
    { id: 'tip-1', category: 'risk', text: 'Ne risque jamais plus de 1 à 2 % de ton portefeuille sur un seul trade.', isBookmarked: false },
    { id: 'tip-2', category: 'journal', text: 'Un journal de trading est ton outil le plus précieux — analyse chaque trade, gagné ou perdu.', isBookmarked: false },
    { id: 'tip-3', category: 'patience', text: 'Le meilleur trade est parfois de ne pas trader. Le cash est une position.', isBookmarked: false },
    { id: 'tip-4', category: 'stoploss', text: "Place toujours ton stop loss avant d'entrer en position, jamais après.", isBookmarked: false },
    { id: 'tip-5', category: 'orders', text: 'Utilise des ordres à cours limité, pas des ordres au marché. Le slippage détruit silencieusement tes profits.', isBookmarked: false },
  ],
  calculator: { accountCapital: 10000, riskPercent: 1, entryPrice: 67845, stopLossPrice: 65000 },
  articles: [
    { id: 'art-1', level: 'Débutant', title: 'La règle des 1 % : comment dimensionner tes positions', summary: 'Découvre pourquoi les traders professionnels ne risquent jamais plus de 1 % de leur capital sur un seul trade — et comment l\'appliquer.', category: 'Gestion du risque', readTime: '5 min de lecture' },
    { id: 'art-2', level: 'Intermédiaire', title: 'Les stratégies de Stop Loss qui fonctionnent vraiment', summary: 'Des stops à pourcentage fixe aux stops basés sur l\'ATR et aux sorties basées sur la structure. Un guide complet.', category: 'Gestion du risque', readTime: '8 min de lecture' },
    { id: 'art-3', level: 'Débutant', title: 'Comprendre les configurations de chandeliers', summary: 'Maîtrise les 10 figures de chandeliers les plus fiables avec des exemples réels issus des marchés crypto.', category: 'Analyse technique', readTime: '12 min de lecture' },
    { id: 'art-4', level: 'Intermédiaire', title: 'Surtrading : reconnaître et briser l\'habitude', summary: 'Pourquoi le surtrading est le tueur de compte n°1 et les techniques pratiques pour trader moins mais mieux.', category: 'Psychologie du trading', readTime: '6 min de lecture' },
    { id: 'art-5', level: 'Débutant', title: 'Les ratios Risque/Rendement expliqués', summary: 'Pourquoi un ratio R/R de 1:2 te permet d\'avoir tort 60 % du temps tout en restant rentable. Les mathématiques que tout trader doit connaître.', category: 'Gestion du risque', readTime: '4 min de lecture' },
    { id: 'art-6', level: 'Intermédiaire', title: 'Utiliser les niveaux de support et de résistance', summary: 'Comment identifier les niveaux de prix clés, les zones de confluence, et les utiliser pour chronométrer les entrées et les sorties.', category: 'Analyse technique', readTime: '10 min de lecture' },
  ],
  masterclass: {
    title: 'Masterclass Gestion du Risque',
    description: 'Série de 8 vidéos sur les techniques professionnelles de gestion du risque utilisées par les traders institutionnels.',
    videosCount: 8,
    totalDuration: '~4 heures au total',
    priceLabel: 'Gratuit',
    started: false,
  },
};

export const mockNotificationsList: NotificationItem[] = [
  { id: 'n1', category: 'signals', title: 'Nouveau signal d\'ACHAT — BTC/USD', description: 'Fort signal d\'achat détecté à 66 500 $. Confluence du RSI survendu + support clé. Confiance : 84 %.', timeAgo: 'il y a 2 min', isRead: false, dotColor: 'red', assetId: 'btc' },
  { id: 'n2', category: 'alerts', title: 'Alerte de prix déclenchée — ETH/USD', description: 'ETH/USD a franchi ton niveau d\'alerte à 3 500 $. Prix actuel : 3 512 $.', timeAgo: 'il y a 8 min', isRead: false, dotColor: 'red', assetId: 'eth' },
  { id: 'n3', category: 'ai', title: 'Avertissement de risque : Surtrading détecté', description: 'Tu as placé 12 trades au cours des 4 dernières heures. C\'est au-dessus de ta limite quotidienne de 8. Envisage de faire une pause.', timeAgo: 'il y a 15 min', isRead: false, dotColor: 'red' },
  { id: 'n4', category: 'signals', title: 'Signal de VENTE — ETH/USD', description: 'Divergence baissière sur le RSI 1H. Prix rejeté à la résistance de 3 620 $. Confiance : 71 %.', timeAgo: 'il y a 32 min', isRead: false, dotColor: 'orange', assetId: 'eth' },
  { id: 'n5', category: 'alerts', title: 'Pic de volatilité — BTC/USD', description: 'La volatilité 1H du BTC a dépassé ton seuil de 3 %. Lecture actuelle : 4.2 %.', timeAgo: 'il y a 1h', isRead: true, assetId: 'btc' },
  { id: 'n6', category: 'ai', title: 'Mise à jour du marché par l\'IA', description: 'Les conditions du marché sont passées à Risque Modéré. Le momentum baissier sur le BTC s\'affaiblit. Surveille un renversement.', timeAgo: 'il y a 2h', isRead: true },
  { id: 'n7', category: 'signals', title: 'Take Profit atteint — SOL/USD ✓', description: 'Ta position longue sur SOL/USD a atteint l\'objectif de take-profit à 195 $. Trade clôturé avec +329 $ de profit.', timeAgo: 'il y a 3h', isRead: true, assetId: 'sol' },
  { id: 'n8', category: 'system', title: 'Résumé quotidien', description: "Performance du jour : 3 trades, 2 gagnants, 1 perdant. P&L net : +445 $. Taux de réussite : 66.7 %.", timeAgo: 'il y a 5h', isRead: true },
  { id: 'n9', category: 'alerts', title: 'Stop Loss mis à jour — BTC/USD', description: 'Ton stop loss suiveur pour BTC/USD a été ajusté à 65 200 $ suite au mouvement des prix.', timeAgo: 'il y a 6h', isRead: true, assetId: 'btc' },
  { id: 'n10', category: 'system', title: 'Connexion API restaurée', description: 'Le flux de données de marché s\'est reconnecté après une interruption de 2 minutes. Toutes les données sont maintenant à jour.', timeAgo: 'il y a 8h', isRead: true },
];

export const mockTradeAssistant: TradeAssistantData = computeTradeAssistant(
  mockTickers[0],
  mockSettingsData.riskLimits,
  mockPortfolioData.summary.totalValueUSD
);

// --- STORE ZUSTAND ---
interface AppState {
  preferences: UserPreferences | null;
  marketOverview: MarketOverviewData | null;
  stats: MarketStatsData | null;
  tickers: TickerData[];
  alerts: AlertData[];
  profile: UserProfileData | null;
  activeAlerts: ActiveAlert[];
  aiAssistant: AIAssistantData | null;
  riskIndicators: RiskIndicatorsData | null;
  marketAssets: MarketAsset[];
  tradingBehavior: TradingBehaviorData | null;
  tradeAssistant: TradeAssistantData | null;
  sessionVolatility: SessionVolatilityData | null;
  analytics: AnalyticsData | null;
  analyticsPeriod: AnalyticsPeriod;
  portfolio: PortfolioData | null;
  aiSignals: AISignalsData | null;
  signalStatusFilter: SignalStatusFilter;
  signalTypeFilter: SignalTypeFilter;
  education: EducationData | null;
  educationCategoryFilter: EducationArticleCategory;
  notifications: NotificationItem[];
  notificationCategoryFilter: NotificationCategoryFilter;
  settings: SettingsData;
  activeSettingsTab: SettingsTabId;

  activeTickerId: string;
  activeTimeframe: Timeframe;
  candles: CandleData[];

  loadData: () => Promise<void>;
  setActiveTickerId: (id: string) => Promise<void>;
  setActiveTimeframe: (tf: Timeframe) => Promise<void>;
  setAnalyticsPeriod: (period: AnalyticsPeriod) => Promise<void>;
  updatePreferences: (prefs: Partial<UserPreferences>) => Promise<void>;
  toggleFavorite: (id: string) => Promise<void>;
  markAllAlertsAsRead: () => Promise<void>;
  markAlertAsRead: (alertId: string) => Promise<void>;
  closePortfolioPosition: (positionId: string) => Promise<void>;
  addPortfolioPosition: (pos: Omit<OpenPositionItem, 'id' | 'currentPrice' | 'pnlUSD' | 'pnlPercent'>) => Promise<void>;
  setSignalStatusFilter: (filter: SignalStatusFilter) => void;
  setSignalTypeFilter: (filter: SignalTypeFilter) => void;
  setEducationCategoryFilter: (cat: EducationArticleCategory) => void;
  toggleTipBookmark: (tipId: string) => Promise<void>;
  updatePositionCalculator: (patch: Partial<EducationData['calculator']>) => void;
  startMasterclass: () => Promise<void>;
  dismissActiveAlert: (alertId: string) => Promise<void>;
  applyTradeAssistantToPortfolio: () => Promise<void>;
  syncCalculatorFromAssistant: () => void;
  setNotificationCategoryFilter: (cat: NotificationCategoryFilter) => void;
  markNotificationAsRead: (id: string) => Promise<void>;
  markAllNotificationsAsRead: () => Promise<void>;
  clearReadNotifications: () => Promise<void>;

  // Actions Paramètres
  setActiveSettingsTab: (tab: SettingsTabId) => void;
  updateProfileSettings: (patch: Partial<SettingsData['profile']>) => void;
  updateNotificationSettings: (patch: Partial<SettingsData['notifications']>) => void;
  updateRiskLimitsSettings: (patch: Partial<SettingsData['riskLimits']>) => void;
  updateAppearanceSettings: (patch: Partial<SettingsData['appearance']>) => void;
  moveTickerOrder: (index: number, direction: 'up' | 'down') => Promise<void>;
  toggleExchangeConnection: (exchangeId: string) => Promise<void>;
  toggleDataFeedStatus: (feedId: string) => Promise<void>;
  toggleTwoFactorAuth: () => Promise<void>;
  revokeApiKey: (keyId: string) => Promise<void>;
  addApiKey: (name: string, permission: string) => Promise<void>;
  saveSettingsSection: (section: SettingsTabId) => Promise<void>;
}

export const useAppStore = create<AppState>((set, get) => ({
  preferences: mockPreferences,
  marketOverview: mockMarketOverview,
  stats: mockMarketStats,
  tickers: mockTickers,
  alerts: mockAlerts,
  profile: mockUserProfile,
  activeAlerts: mockActiveAlerts,
  aiAssistant: mockAIAssistant,
  riskIndicators: mockRiskIndicators,
  marketAssets: mockMarketAssets,
  tradingBehavior: mockTradingBehavior,
  tradeAssistant: mockTradeAssistant,
  sessionVolatility: mockSessionVolatility,
  analytics: mockAnalyticsData,
  analyticsPeriod: '1Y',
  portfolio: mockPortfolioData,
  aiSignals: mockAISignalsData,
  signalStatusFilter: 'all',
  signalTypeFilter: 'all',
  education: mockEducationData,
  educationCategoryFilter: 'all',
  notifications: mockNotificationsList,
  notificationCategoryFilter: 'all',
  settings: mockSettingsData,
  activeSettingsTab: 'profile',

  activeTickerId: 'btc',
  activeTimeframe: '1H',
  candles: buildRealisticCandles('btc', '1H', 67845.32, 2.34),

  loadData: async () => {
    try {
      const data = await apiFetch<Partial<AppState>>('/dashboard/overview', {
        token: getAuthToken(),
      });
      if (data && typeof data === 'object') {
        set((state) => ({ ...state, ...data }));
      }
    } catch {
      // Fallback silencieux sur nos données mockées
    }
  },

  setActiveTickerId: async (id) => {
    const state = get();
    const ticker = state.tickers.find((t) => t.id === id) ?? state.tickers[0];
    const tf = state.activeTimeframe;
    const totalValueUSD = state.portfolio?.summary.totalValueUSD ?? 108080.82;
    const nextTradeAssistant = computeTradeAssistant(ticker, state.settings.riskLimits, totalValueUSD);

    set({
      activeTickerId: id,
      candles: buildRealisticCandles(id, tf, ticker.price, ticker.change24h),
      tradeAssistant: nextTradeAssistant,
    });

    try {
      const candles = await apiFetch<CandleData[]>(`/markets/${id}/candles?tf=${tf}`, {
        token: getAuthToken(),
      });
      if (Array.isArray(candles) && candles.length > 0) {
        set({ candles });
      }
    } catch {}
  },

  setActiveTimeframe: async (tf) => {
    const id = get().activeTickerId;
    const ticker = get().tickers.find((t) => t.id === id) ?? get().tickers[0];
    set({
      activeTimeframe: tf,
      candles: buildRealisticCandles(id, tf, ticker.price, ticker.change24h),
    });

    try {
      const candles = await apiFetch<CandleData[]>(`/markets/${id}/candles?tf=${tf}`, {
        token: getAuthToken(),
      });
      if (Array.isArray(candles) && candles.length > 0) {
        set({ candles });
      }
    } catch {}
  },

  setAnalyticsPeriod: async (period) => {
    const multiplierMap: Record<AnalyticsPeriod, number> = {
      '1M': 0.18,
      '3M': 0.42,
      '6M': 0.68,
      '1Y': 1,
      'All': 1.45,
    };
    const pointsMap: Record<AnalyticsPeriod, number> = {
      '1M': 1,
      '3M': 3,
      '6M': 6,
      '1Y': 12,
      'All': 12,
    };
    
    const factor = multiplierMap[period];
    const totalVal = Math.round(15690 * factor);
    const avgVal = Math.round(892 * (0.85 + factor * 0.15));
    const sliceCount = pointsMap[period];

    set({
      analyticsPeriod: period,
      analytics: {
        ...mockAnalyticsData,
        kpis: {
          ...mockAnalyticsData.kpis,
          totalPnl: { value: `+$${totalVal.toLocaleString('en-US')}`, isPositive: true, subtitle: period === 'All' ? 'Tout le temps' : `Période ${period}` },
          avgProfit: { value: `+$${avgVal.toLocaleString('en-US')}`, isPositive: true, subtitle: 'Par trade gagnant' },
        },
        cumulativePnl: mockAnalyticsData.cumulativePnl.slice(-sliceCount).map((p) => ({
          month: p.month,
          value: Math.round(p.value * factor),
        })),
        monthlyPnl: mockAnalyticsData.monthlyPnl.slice(-sliceCount).map((p) => ({
          month: p.month,
          value: Math.round(p.value * factor),
        })),
      },
    });

    try {
      const analytics = await apiFetch<AnalyticsData>(`/analytics?period=${period}`, {
        token: getAuthToken(),
      });
      if (analytics && analytics.kpis) {
        set({ analytics });
      }
    } catch {}
  },

  updatePreferences: async (prefs) => {
    set((state) => ({
      preferences: state.preferences ? { ...state.preferences, ...prefs } : null,
    }));
    try {
      await apiFetch('/user/preferences', {
        method: 'POST',
        body: prefs,
        token: getAuthToken(),
      });
    } catch {}
  },

  toggleFavorite: async (id) => {
    set((state) => ({
      marketAssets: state.marketAssets.map((asset) =>
        asset.id === id ? { ...asset, isFavorite: !asset.isFavorite } : asset
      ),
    }));
    try {
      await apiFetch(`/markets/${id}/favorite`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  markAllAlertsAsRead: async () => {
    set((state) => ({
      alerts: state.alerts.map((alert) => ({ ...alert, isRead: true })),
    }));
    try {
      await apiFetch('/alerts/read-all', {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  markAlertAsRead: async (alertId) => {
    set((state) => ({
      alerts: state.alerts.map((alert) =>
        alert.id === alertId ? { ...alert, isRead: true } : alert
      ),
    }));
    try {
      await apiFetch(`/alerts/${alertId}/read`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  closePortfolioPosition: async (positionId) => {
    set((state) => {
      if (!state.portfolio) return state;
      const posToClose = state.portfolio.openPositions.find(p => p.id === positionId);
      if (!posToClose) return state;

      const nextOpenPositions = state.portfolio.openPositions.filter((p) => p.id !== positionId);

      // 1. Récupération du capital investi + P&L
      const cashReturned = posToClose.investedUSD + posToClose.pnlUSD;

      // 2. Ajout au solde Cash (USDT)
      let nextHoldings = [...state.portfolio.holdings];
      const usdtIdx = nextHoldings.findIndex(h => h.id === 'usdt');
      if (usdtIdx >= 0) {
        nextHoldings[usdtIdx] = {
          ...nextHoldings[usdtIdx],
          valueUSD: nextHoldings[usdtIdx].valueUSD + cashReturned,
          quantity: nextHoldings[usdtIdx].quantity + cashReturned,
        };
      } else {
        nextHoldings.push({
          id: 'usdt',
          symbol: 'USDT',
          name: 'Tether USD',
          color: '#22c55e',
          quantity: cashReturned,
          avgCost: 1,
          currentPrice: 1,
          valueUSD: cashReturned,
          pnlUSD: 0,
          pnlPercent: 0,
          allocationPercent: 0
        });
      }

      // 3. Recalcul propre de la synthèse et des allocations
      const result = recalculatePortfolioSummary(
        nextHoldings,
        nextOpenPositions,
        state.portfolio.summary
      );

      const activeTicker = state.tickers.find((t) => t.id === state.activeTickerId) ?? state.tickers[0];

      return {
        portfolio: {
          ...state.portfolio,
          openPositions: nextOpenPositions,
          summary: result.summary,
          holdings: result.holdings,
        },
        tradeAssistant: computeTradeAssistant(
          activeTicker,
          state.settings.riskLimits,
          result.summary.totalValueUSD
        ),
      };
    });

    try {
      await apiFetch(`/portfolio/positions/${positionId}/close`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  addPortfolioPosition: async (newPos) => {
    const ticker = get().tickers.find((t) => t.id === newPos.assetId) ?? get().tickers[0];
    const currentPrice = ticker.price;
    
    const diffRatio =
      newPos.side === 'Long'
        ? (currentPrice - newPos.entryPrice) / newPos.entryPrice
        : (newPos.entryPrice - currentPrice) / newPos.entryPrice;
        
    const pnlPercent = Number((diffRatio * 100).toFixed(2));
    const pnlUSD = Number((diffRatio * newPos.investedUSD).toFixed(2));

    const created: OpenPositionItem = {
      ...newPos,
      id: `pos-${Date.now()}`,
      currentPrice,
      pnlUSD,
      pnlPercent,
    };

    set((state) => {
      if (!state.portfolio) return state;

      // Déduction du cash (USDT)
      let nextHoldings = [...state.portfolio.holdings];
      const usdtIdx = nextHoldings.findIndex(h => h.id === 'usdt');
      
      if (usdtIdx >= 0) {
        nextHoldings[usdtIdx] = {
          ...nextHoldings[usdtIdx],
          valueUSD: nextHoldings[usdtIdx].valueUSD - newPos.investedUSD,
          quantity: nextHoldings[usdtIdx].quantity - newPos.investedUSD,
        };
      } else {
         nextHoldings.push({
          id: 'usdt',
          symbol: 'USDT',
          name: 'Tether USD',
          color: '#22c55e',
          quantity: -newPos.investedUSD,
          avgCost: 1,
          currentPrice: 1,
          valueUSD: -newPos.investedUSD,
          pnlUSD: 0,
          pnlPercent: 0,
          allocationPercent: 0
        });
      }

      const nextOpenPositions = [created, ...state.portfolio.openPositions];
      const result = recalculatePortfolioSummary(
        nextHoldings,
        nextOpenPositions,
        state.portfolio.summary
      );

      const activeTicker = state.tickers.find((t) => t.id === state.activeTickerId) ?? state.tickers[0];

      return {
        portfolio: {
          ...state.portfolio,
          openPositions: nextOpenPositions,
          summary: result.summary,
          holdings: result.holdings,
        },
        tradeAssistant: computeTradeAssistant(
          activeTicker,
          state.settings.riskLimits,
          result.summary.totalValueUSD
        ),
      };
    });

    try {
      await apiFetch('/portfolio/positions', {
        method: 'POST',
        body: created,
        token: getAuthToken(),
      });
    } catch {}
  },

  setSignalStatusFilter: (filter) => set({ signalStatusFilter: filter }),
  setSignalTypeFilter: (filter) => set({ signalTypeFilter: filter }),
  setEducationCategoryFilter: (cat) => set({ educationCategoryFilter: cat }),

  toggleTipBookmark: async (tipId) => {
    set((state) => {
      if (!state.education) return state;
      return {
        education: {
          ...state.education,
          dailyTips: state.education.dailyTips.map((t) =>
            t.id === tipId ? { ...t, isBookmarked: !t.isBookmarked } : t
          ),
        },
      };
    });
    try {
      await apiFetch(`/education/tips/${tipId}/bookmark`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  updatePositionCalculator: (patch) =>
    set((state) => {
      if (!state.education) return state;
      return {
        education: {
          ...state.education,
          calculator: { ...state.education.calculator, ...patch },
        },
      };
    }),

  startMasterclass: async () => {
    set((state) => {
      if (!state.education) return state;
      return {
        education: {
          ...state.education,
          masterclass: { ...state.education.masterclass, started: true },
        },
      };
    });
    try {
      await apiFetch('/education/masterclass/start', {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  dismissActiveAlert: async (alertId) => {
    set((state) => ({
      activeAlerts: state.activeAlerts.filter((a) => a.id !== alertId),
    }));
    try {
      await apiFetch(`/alerts/active/${alertId}/dismiss`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  applyTradeAssistantToPortfolio: async () => {
    const assistant = get().tradeAssistant;
    const ticker = get().tickers.find((t) => t.id === get().activeTickerId) ?? get().tickers[0];
    if (!assistant || !ticker) return;
    await get().addPortfolioPosition({
      assetId: ticker.id,
      pair: ticker.pair,
      side: 'Long',
      investedUSD: assistant.positionSize.amountUSD,
      entryPrice: assistant.entryPrice,
      stopLoss: assistant.stopLoss.price,
      takeProfit: assistant.takeProfit.price,
    });
  },

  syncCalculatorFromAssistant: () => {
    const state = get();
    const assistant = state.tradeAssistant;
    if (!assistant) return;
    state.updatePositionCalculator({
      riskPercent: state.settings.riskLimits.maxRiskPerTrade,
      entryPrice: assistant.entryPrice,
      stopLossPrice: assistant.stopLoss.price,
    });
  },

  setNotificationCategoryFilter: (cat) => set({ notificationCategoryFilter: cat }),

  markNotificationAsRead: async (id) => {
    set((state) => ({
      notifications: state.notifications.map((n) => (n.id === id ? { ...n, isRead: true } : n)),
    }));
    try {
      await apiFetch(`/notifications/${id}/read`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  markAllNotificationsAsRead: async () => {
    set((state) => ({
      notifications: state.notifications.map((n) => ({ ...n, isRead: true })),
    }));
    try {
      await apiFetch('/notifications/read-all', {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  clearReadNotifications: async () => {
    set((state) => ({
      notifications: state.notifications.filter((n) => !n.isRead),
    }));
    try {
      await apiFetch('/notifications/clear-read', {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  // --- ACTIONS PARAMÈTRES ---
  setActiveSettingsTab: (tab) => set({ activeSettingsTab: tab }),

  updateProfileSettings: (patch) =>
    set((state) => ({
      settings: {
        ...state.settings,
        profile: { ...state.settings.profile, ...patch },
      },
      profile: state.profile && patch.username
        ? {
            ...state.profile,
            username: patch.username,
            initials: patch.username.slice(0, 2).toUpperCase(),
          }
        : state.profile,
    })),

  updateNotificationSettings: (patch) =>
    set((state) => ({
      settings: {
        ...state.settings,
        notifications: { ...state.settings.notifications, ...patch },
      },
      preferences: state.preferences && patch.pushEnabled !== undefined
        ? { ...state.preferences, notificationsEnabled: patch.pushEnabled }
        : state.preferences,
    })),

  updateRiskLimitsSettings: (patch) =>
    set((state) => {
      const nextRiskLimits = { ...state.settings.riskLimits, ...patch };
      const activeTicker = state.tickers.find((t) => t.id === state.activeTickerId) ?? state.tickers[0];
      const totalValueUSD = state.portfolio?.summary.totalValueUSD ?? 108080.82;
      const nextTradeAssistant = computeTradeAssistant(activeTicker, nextRiskLimits, totalValueUSD);

      return {
        settings: {
          ...state.settings,
          riskLimits: nextRiskLimits,
        },
        tradeAssistant: nextTradeAssistant,
        preferences: state.preferences
          ? {
              ...state.preferences,
              maxDailyTrades: nextRiskLimits.maxDailyTrades,
              maxDailyLossPercent: nextRiskLimits.maxDailyLoss,
            }
          : state.preferences,
        education: state.education
          ? {
              ...state.education,
              calculator: {
                ...state.education.calculator,
                riskPercent: nextRiskLimits.maxRiskPerTrade,
                stopLossPrice: nextTradeAssistant.stopLoss.price,
              },
            }
          : state.education,
      };
    }),

  updateAppearanceSettings: (patch) =>
    set((state) => ({
      settings: {
        ...state.settings,
        appearance: { ...state.settings.appearance, ...patch },
      },
      activeTimeframe: patch.defaultTimeframe ?? state.activeTimeframe,
    })),

  moveTickerOrder: async (index, direction) => {
    const list = [...get().tickers];
    const targetIndex = direction === 'up' ? index - 1 : index + 1;
    if (targetIndex < 0 || targetIndex >= list.length) return;
    const temp = list[index];
    list[index] = list[targetIndex];
    list[targetIndex] = temp;
    set({ tickers: list });
    try {
      await apiFetch('/settings/tickers-order', {
        method: 'POST',
        body: { order: list.map((t) => t.id) },
        token: getAuthToken(),
      });
    } catch {}
  },

  toggleExchangeConnection: async (exchangeId) => {
    set((state) => ({
      settings: {
        ...state.settings,
        connections: {
          ...state.settings.connections,
          exchanges: state.settings.connections.exchanges.map((ex) =>
            ex.id === exchangeId
              ? {
                  ...ex,
                  connected: !ex.connected,
                  subtitle: !ex.connected ? 'Spot & Futures • API lecture seule' : 'Non connecté',
                }
              : ex
          ),
        },
      },
    }));
    try {
      await apiFetch(`/settings/connections/exchanges/${exchangeId}/toggle`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  toggleDataFeedStatus: async (feedId) => {
    set((state) => ({
      settings: {
        ...state.settings,
        connections: {
          ...state.settings.connections,
          dataFeeds: state.settings.connections.dataFeeds.map((f) =>
            f.id === feedId && f.status
              ? { ...f, status: f.status === 'Active' ? 'Inactive' : 'Active' }
              : f
          ),
        },
      },
    }));
    try {
      await apiFetch(`/settings/connections/feeds/${feedId}/toggle`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  toggleTwoFactorAuth: async () => {
    set((state) => ({
      settings: {
        ...state.settings,
        security: {
          ...state.settings.security,
          twoFactorEnabled: !state.settings.security.twoFactorEnabled,
        },
      },
    }));
    try {
      await apiFetch('/settings/security/2fa', {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  revokeApiKey: async (keyId) => {
    set((state) => ({
      settings: {
        ...state.settings,
        security: {
          ...state.settings.security,
          apiKeys: state.settings.security.apiKeys.filter((k) => k.id !== keyId),
        },
      },
    }));
    try {
      await apiFetch(`/settings/security/api-keys/${keyId}/revoke`, {
        method: 'POST',
        token: getAuthToken(),
      });
    } catch {}
  },

  addApiKey: async (name, permission) => {
    const newKey = {
      id: `key-${Date.now()}`,
      name,
      subtitle: `Created today • ${permission}`,
      status: 'active' as const,
    };
    const newLog = {
      id: `aud-${Date.now()}`,
      action: 'API key created',
      detail: `${name} (${permission})`,
      timeAgo: 'Just now',
    };
    set((state) => ({
      settings: {
        ...state.settings,
        security: {
          ...state.settings.security,
          apiKeys: [...state.settings.security.apiKeys, newKey],
          auditLog: [newLog, ...state.settings.security.auditLog],
        },
      },
    }));
    try {
      await apiFetch('/settings/security/api-keys', {
        method: 'POST',
        body: newKey,
        token: getAuthToken(),
      });
    } catch {}
  },

  saveSettingsSection: async (section) => {
    const payload = get().settings;
    try {
      await apiFetch(`/settings/${section}`, {
        method: 'POST',
        body: payload,
        token: getAuthToken(),
      });
    } catch {}
  },
}));