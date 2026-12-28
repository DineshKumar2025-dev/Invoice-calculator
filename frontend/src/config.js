const configuredApiUrl = import.meta.env.VITE_API_URL?.trim();

if (!configuredApiUrl) {
  throw new Error("VITE_API_URL is missing. Set it in frontend/.env.");
}

export const API_BASE_URL = configuredApiUrl.replace(/\/+$/, "");
