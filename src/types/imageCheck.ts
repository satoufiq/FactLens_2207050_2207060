export interface ImageCheckData {
  fileName: string;
  fileType: string;
  fileSize: string;
  dimensions: string;
  colorMode: string;
  status: 'IDLE' | 'CHECKING' | 'READY' | 'INVALID_FORMAT' | 'OVERSIZED';
  supportedFormats: string[];
}
