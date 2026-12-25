const FASTAPI_BASE_URL = (
  process.env.NEXT_PUBLIC_FASTAPI_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

export function fastApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return FASTAPI_BASE_URL + normalizedPath;
}
