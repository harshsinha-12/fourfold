// Read-only: returns the site.json the daily run stored in the private R2 bucket.
import { AwsClient } from "aws4fetch";

export default async function handler(request, response) {
  const { R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET } = process.env;
  if (!R2_ACCOUNT_ID || !R2_ACCESS_KEY_ID || !R2_SECRET_ACCESS_KEY || !R2_BUCKET) {
    return response.status(503).json({ error: "storage is not configured" });
  }
  const r2 = new AwsClient({ accessKeyId: R2_ACCESS_KEY_ID, secretAccessKey: R2_SECRET_ACCESS_KEY, service: "s3", region: "auto" });
  const found = await r2.fetch(`https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com/${R2_BUCKET}/fourfold/paper/site.json`);
  if (!found.ok) return response.status(found.status === 404 ? 404 : 502).json({ error: "no data" });
  response.setHeader("Cache-Control", "s-maxage=300, stale-while-revalidate=600");
  response.setHeader("Content-Type", "application/json");
  return response.status(200).send(await found.text());
}
