// All LLM calls go through the authenticated backend (/api/ai/*, /api/rag/*). No LLM API key is ever
// read, bundled or sent from the browser. (VITE_GROQ_API_KEY is no longer used - remove it from your
// Vercel/Netlify environment settings and rotate any key that was ever set there.)
export const API_BASE = (
  import.meta.env.VITE_API_URL || "https://lexanalyze-backend.onrender.com"
).replace(/\/+$/, "");

const config = {
  apiUrl: API_BASE,
};

export default config;
