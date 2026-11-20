/**
 * The three models, as recorded in models/registry.json. Every number shown on
 * an informational page comes from here, so there is one place to update.
 */

export interface ModelFacts {
  module: string;
  moduleBn: string;
  route: string;
  color: string;
  name: string;
  base: string;
  answers: string;
  answersBn: string;
  decides: string;
  decidesBn: string;
  evaluation: string;
  weakness: string;
  alsoShown: string;
}

export const MODELS: ModelFacts[] = [
  {
    module: 'Rumor / Claim Scanner',
    moduleBn: 'গুজব ও দাবি যাচাই',
    route: '/app/rumor',
    color: '#00E599',
    name: 'BanglaVerify v2',
    base: 'csebuetnlp/banglabert, fine-tuned',
    answers: 'Does this text read like fake news or genuine reporting?',
    answersBn: 'লেখাটি ভুয়া খবর, না প্রকৃত সংবাদের মতো?',
    decides:
      'News articles that clearly support or deny the claim decide. Without them the model decides when it is at least 80% confident (90% for claims tied to a date such as "today"). With neither, the claim is Unverified.',
    decidesBn:
      'যেসব সংবাদ দাবিকে স্পষ্টভাবে সমর্থন বা অস্বীকার করে, সেগুলোই সিদ্ধান্ত দেয়। তেমন সংবাদ না থাকলে ৮০% বা তার বেশি আস্থায় মডেল সিদ্ধান্ত দেয় ("আজ" এর মতো সময়-নির্ভর দাবিতে ৯০%)। কোনোটিই না থাকলে দাবি অযাচাইকৃত।',
    evaluation: '86.2% accuracy on an external set of 3,987 articles (headline and body), macro F1 0.862.',
    weakness: 'A headline on its own is much harder: macro F1 0.643.',
    alsoShown: 'News articles found for the claim, with their source and what they say.',
  },
  {
    module: 'Scam Alert',
    moduleBn: 'স্ক্যাম সতর্কতা',
    route: '/app/scam',
    color: '#F97316',
    name: 'ScamNet-BN',
    base: 'XLM-RoBERTa-large with a character CNN and structural features',
    answers: 'Is this message a scam, a promotion or an ordinary message?',
    answersBn: 'বার্তাটি স্ক্যাম, প্রচারমূলক, নাকি সাধারণ?',
    decides:
      'The risk level is the model\'s alone. If it cannot answer, the result is "Unable to analyze"; nothing guesses in its place.',
    decidesBn:
      'ঝুঁকির মাত্রা কেবল মডেলই ঠিক করে। মডেল উত্তর দিতে না পারলে ফলাফল "বিশ্লেষণ করা যায়নি"; অন্য কিছু তার বদলে অনুমান করে না।',
    evaluation: 'Macro F1 0.991 and 99.5% scam recall on its own test set of 1,506 messages.',
    weakness: 'Not yet measured on an independent set of real messages.',
    alsoShown: 'Signals the model found, and checks on any link. Neither changes the risk level.',
  },
  {
    module: 'Image Check',
    moduleBn: 'ছবি যাচাই',
    route: '/app/image',
    color: '#8B5CF6',
    name: 'ImageAuth',
    base: 'DINOv3 ViT-L with LoRA',
    answers: 'Does this image carry traces of an AI image generator?',
    answersBn: 'ছবিটিতে এআই জেনারেটরের লক্ষণ আছে কি?',
    decides:
      'The model\'s band is the result: Likely AI-generated, Can\'t tell, or No signs of AI generation found. It never calls a photo genuine.',
    decidesBn:
      'মডেলের ফলাফলই চূড়ান্ত: সম্ভবত এআই, নিশ্চিত নয়, অথবা এআই লক্ষণ পাওয়া যায়নি। এটি কোনো ছবিকে আসল বলে না।',
    evaluation:
      'AUC 0.948 on generators it never saw in training; 87.6% accuracy with the calibrated threshold (82.8% with the threshold chosen before calibration).',
    weakness: 'Heavily compressed images: 78% accuracy. It does not detect manual editing.',
    alsoShown: 'File metadata and noise, compression and frequency checks, as separate evidence.',
  },
];
