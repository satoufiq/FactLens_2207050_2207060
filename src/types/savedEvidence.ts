export type SavedEvidenceType = 'CLAIM_EVIDENCE' | 'SCAM_SIGNAL' | 'IMAGE_SIGNAL';

export type EvidenceRelationship =
  | 'SUPPORTING'
  | 'CONTRADICTING'
  | 'INSUFFICIENT'
  | 'RISK_INDICATOR'
  | 'DETECTED'
  | 'AUTHENTIC';

export interface SavedEvidenceItem {
  id: string;
  type: SavedEvidenceType;
  title: string;
  titleBn?: string;
  description: string;
  descriptionBn?: string;
  relationship: EvidenceRelationship;
  source: string;
  sourceType?: string;
  scanId: string;
  savedAt: string;
  timestampRaw?: string;
  collection: string;
  url?: string;
  imageThumbnail?: string;
  fullExplanation?: string;
  fullExplanationBn?: string;
  confidenceScore?: number;
}

export interface CollectionItem {
  id: string;
  name: string;
  nameBn?: string;
  count: number;
  color: string;
  bgClass: string;
  iconBg: string;
}
