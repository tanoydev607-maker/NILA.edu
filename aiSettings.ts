export type VideoLengthPreset = 'short' | 'standard' | 'long' | 'extended';

export interface PresetModelOption {
  id: string;
  label: string;
  tier: string;
}

export const PRESET_MODELS: PresetModelOption[] = [
  { id: 'gemini-3.1-flash-lite', label: 'Gemini 3.1 Flash Lite (Free)', tier: 'free' },
  { id: 'gemini-flash-lite-latest', label: 'Gemini Flash Lite Latest (Free)', tier: 'free' },
  { id: 'gemini-3-flash-preview', label: 'Gemini 3 Flash Preview (Free)', tier: 'free' },
  { id: 'gemini-2.5-flash', label: 'Gemini 2.5 Flash', tier: 'standard' },
  { id: 'gemini-2.5-pro', label: 'Gemini 2.5 Pro', tier: 'pro' },
];

export const VIDEO_LENGTH_OPTIONS: Array<{ id: VideoLengthPreset; label: string; hint: string }> = [
  { id: 'short', label: 'Short (3–5 scenes)', hint: 'Quick visual summary' },
  { id: 'standard', label: 'Standard (5–8 scenes)', hint: 'Balanced lesson explainer' },
  { id: 'long', label: 'Long (10–16 scenes)', hint: 'Deep-dive walkthrough' },
  { id: 'extended', label: 'Extended (18–30 scenes • No Render Limit)', hint: 'Full lecture, unlimited render time' },
];

const MODEL_KEY = 'nilaedu_gemini_model';
const API_KEY_KEY = 'nilaedu_gemini_api_key';
const LENGTH_KEY = 'nilaedu_video_length';

export interface AiSettings {
  model: string;
  apiKey: string;
  videoLength: VideoLengthPreset;
}

export function getAiSettings(): AiSettings {
  if (typeof window === 'undefined' || typeof localStorage === 'undefined') {
    return { model: 'gemini-3.1-flash-lite', apiKey: '', videoLength: 'standard' };
  }
  const model = localStorage.getItem(MODEL_KEY)?.trim() || 'gemini-3.1-flash-lite';
  const apiKey = localStorage.getItem(API_KEY_KEY)?.trim() || '';
  const rawLen = localStorage.getItem(LENGTH_KEY);
  const videoLength: VideoLengthPreset =
    rawLen === 'short' || rawLen === 'standard' || rawLen === 'long' || rawLen === 'extended'
      ? rawLen
      : 'standard';
  return { model, apiKey, videoLength };
}

export function saveAiSettings(partial: Partial<AiSettings>): AiSettings {
  const cur = getAiSettings();
  const next: AiSettings = {
    model: partial.model !== undefined ? partial.model.trim() || 'gemini-3.1-flash-lite' : cur.model,
    apiKey: partial.apiKey !== undefined ? partial.apiKey.trim() : cur.apiKey,
    videoLength: partial.videoLength ?? cur.videoLength,
  };
  if (typeof localStorage !== 'undefined') {
    localStorage.setItem(MODEL_KEY, next.model);
    if (next.apiKey) {
      localStorage.setItem(API_KEY_KEY, next.apiKey);
    } else {
      localStorage.removeItem(API_KEY_KEY);
    }
    localStorage.setItem(LENGTH_KEY, next.videoLength);
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event('nila-ai-settings-changed'));
  }
  return next;
}
