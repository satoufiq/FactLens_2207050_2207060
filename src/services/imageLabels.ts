/**
 * What an image result is called, in one place.
 *
 * A detector cannot prove a photo is genuine, so no label says "real" or
 * "authentic". LIKELY_AUTHENTIC only exists on scans made before ImageAuth.
 */

export interface ImageLabel {
  en: string;
  bn: string;
  /** Short form for badges and lists. */
  shortEn: string;
  shortBn: string;
  tone: 'purple' | 'amber' | 'blue' | 'slate';
}

const UNABLE: ImageLabel = {
  en: 'Unable to analyze',
  bn: 'বিশ্লেষণ করা যায়নি',
  shortEn: 'Unable to analyze',
  shortBn: 'বিশ্লেষণ করা যায়নি',
  tone: 'slate',
};

const LABELS: Record<string, ImageLabel> = {
  LIKELY_AI_GENERATED: {
    en: 'Likely AI-generated',
    bn: 'সম্ভবত এআই দিয়ে তৈরি',
    shortEn: 'Likely AI',
    shortBn: 'সম্ভবত এআই',
    tone: 'purple',
  },
  UNCERTAIN: {
    en: "Can't tell with confidence",
    bn: 'নিশ্চিতভাবে বলা যাচ্ছে না',
    shortEn: "Can't tell",
    shortBn: 'অনিশ্চিত',
    tone: 'amber',
  },
  NO_AI_SIGNS: {
    en: 'No signs of AI generation found',
    bn: 'এআই দিয়ে তৈরির কোনো লক্ষণ পাওয়া যায়নি',
    shortEn: 'No AI signs found',
    shortBn: 'এআই লক্ষণ নেই',
    tone: 'blue',
  },
  POSSIBLE_MANIPULATION: {
    en: 'Possible editing',
    bn: 'সম্ভাব্য সম্পাদনা',
    shortEn: 'Possible editing',
    shortBn: 'সম্ভাব্য সম্পাদনা',
    tone: 'amber',
  },
  LIKELY_AUTHENTIC: {
    en: 'Nothing flagged (older check, without the AI detector)',
    bn: 'কিছু চিহ্নিত হয়নি (পুরোনো যাচাই, এআই ডিটেক্টর ছাড়া)',
    shortEn: 'Nothing flagged (older check)',
    shortBn: 'কিছু চিহ্নিত হয়নি (পুরোনো)',
    tone: 'slate',
  },
  UNABLE_TO_ANALYZE: UNABLE,
};

export function imageLabel(assessment: string | null | undefined): ImageLabel {
  return (assessment && LABELS[assessment]) || UNABLE;
}

export function isImageAssessment(value: string): boolean {
  return value in LABELS && value !== 'UNABLE_TO_ANALYZE';
}
