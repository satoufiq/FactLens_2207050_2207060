import type { ScanVerdict } from '@/services/storage';

export interface UserProfileData {
  user: {
    id: string;
    name: string;
    email: string;
    phone: string;
    location: string;
    timeZone: string;
    language: string;
    accountType: string;
    memberSince: string;
    lastActive: string;
    initials: string;
    status: string;
    bio?: string;
    avatarUrl?: string;
  };
  stats: {
    totalScans: number;
    savedEvidence: number;
    thisWeek: number;
  };
  activity: {
    rumor: number;
    scam: number;
    image: number;
  };
  weeklyActivity: {
    day: string;
    scans: number;
  }[];
  usage: {
    total: number;
    completed: number;
    partial: number;
    unableToAnalyze: number;
  };
  recentActivity: {
    id: string;
    title: string;
    type: 'RUMOR' | 'SCAM' | 'IMAGE';
    result: ScanVerdict;
    time: string;
    scanId: string;
  }[];
}
