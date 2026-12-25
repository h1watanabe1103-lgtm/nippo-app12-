const FASTAPI_INTERNAL_URL = (
  process.env.FASTAPI_INTERNAL_URL ??
  process.env.NEXT_PUBLIC_FASTAPI_URL ??
  "http://127.0.0.1:8000"
).replace(/\/$/, "");

export async function getFastApiData<T>(path: string): Promise<T> {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const response = await fetch(FASTAPI_INTERNAL_URL + normalizedPath, {
    cache: "no-store",
  });

  if (!response.ok) {
    throw new Error(`FastAPIへの接続に失敗しました（HTTP ${response.status}）。`);
  }

  return await response.json() as T;
}
