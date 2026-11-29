/**
 * translator.ts — translation utility for Indian languages (LLM call is made by the backend).
 * Translates legal text while preserving names, case numbers, and legal terms.
 */

import { postJson } from "../api/http";

// ─── Single field translation (via the authenticated backend; no key in the browser) ──────────────
export async function translateText(
  text: string,
  targetLanguage: string,
  targetLanguageName: string,
): Promise<string> {
  // Skip if already English or text is a default placeholder
  if (targetLanguage === "en") return text;
  if (!text || text === "Not available" || text === "Not identified") return text;

  try {
    const data = await postJson<{ translated_text: string }>("/api/ai/translate", {
      text,
      target_language: targetLanguage,
      target_language_name: targetLanguageName,
    });
    return data.translated_text?.trim() || text;
  } catch {
    return text; // Return original if translation fails
  }
}

// ─── Translated details shape ─────────────────────────────────────────────────
export interface TranslatableDetails {
  whatHappened:    string;
  crimeOrIssue:    string;
  judgment:        string;
  penaltyOrRelief: string;
}

// ─── Batch translation with progress callback ─────────────────────────────────
export async function translateCaseDetails(
  details: TranslatableDetails,
  targetLanguage: string,
  targetLanguageName: string,
  onProgress?: (field: string) => void,
): Promise<TranslatableDetails> {
  if (targetLanguage === "en") return details;

  const translated = { ...details };

  onProgress?.("What Happened");
  translated.whatHappened = await translateText(
    details.whatHappened, targetLanguage, targetLanguageName,
  );

  onProgress?.("Crime / Issue");
  translated.crimeOrIssue = await translateText(
    details.crimeOrIssue, targetLanguage, targetLanguageName,
  );

  onProgress?.("Judgment");
  translated.judgment = await translateText(
    details.judgment, targetLanguage, targetLanguageName,
  );

  onProgress?.("Penalty / Relief");
  translated.penaltyOrRelief = await translateText(
    details.penaltyOrRelief, targetLanguage, targetLanguageName,
  );

  return translated;
}
