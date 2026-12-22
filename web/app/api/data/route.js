// Read-only: returns the site.json the daily run stored in the private R2 bucket.
import { AwsClient } from "aws4fetch";

export const dynamic = "force-dynamic";

export async function GET() {
  const { R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET } = process.env;
  if (!R2_ACCOUNT_ID || !R2_ACCESS_KEY_ID || !R2_SECRET_ACCESS_KEY || !R2_BUCKET) {
    return Response.json({ error: "storage is not configured" }, { status: 503 });
  }
  const r2 = new AwsClient({ accessKeyId: R2_ACCESS_KEY_ID, secretAccessKey: R2_SECRET_ACCESS_KEY, service: "s3", region: "auto" });
  const found = await r2.fetch(`https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com/${R2_BUCKET}/fourfold/paper/site.json`, { cache: "no-store" });
  if (!found.ok) return Response.json({ error: "no data" }, { status: found.status === 404 ? 404 : 502 });
  return new Response(await found.text(), {
    headers: { "Content-Type": "application/json", "Cache-Control": "s-maxage=300, stale-while-revalidate=600" },
  });
}
