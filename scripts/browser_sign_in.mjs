import assert from "node:assert/strict";
import { createHash, X509Certificate } from "node:crypto";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";

const [modulePath, fixturePath, browserPort, keycloakPort] = process.argv.slice(2);
const { chromium, expect } = createRequire(import.meta.url)(modulePath);
const fixture = JSON.parse(await readFile(fixturePath, "utf8"));
const { origin, issuer, outcome, username, password } = fixture;
const leaf = new X509Certificate(await readFile(fixture.certificate));
const spki = createHash("sha256")
  .update(leaf.publicKey.export({ type: "spki", format: "der" }))
  .digest("base64");
const browser = await chromium.launch({
  args: [
    "--no-proxy-server",
    `--ignore-certificate-errors-spki-list=${spki}`,
    `--host-resolver-rules=MAP browser-proof.test:8443 127.0.0.1:${browserPort},MAP keycloak-proof.test:9443 127.0.0.1:${keycloakPort}`,
  ],
});
let stage = "open signed UI";
const statuses = {};
const tracedRoutes = new Set([
  "/research", "/browser/v1/session/sign-in", "/browser/v1/session/callback",
  "/browser/v1/session/sign-out",
  `/browser/v1/research-requests/${outcome.request_id}/outcome`,
]);
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(12000);
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (url.origin === origin && tracedRoutes.has(url.pathname)) statuses[url.pathname] = response.status();
  });
  await page.goto(`${origin}/research`);
  const signIn = page.getByRole("link", { name: "Sign in" });
  const reader = page.getByRole("button", { name: "Read outcome" });
  const published = page.getByRole("heading", { name: "Published artifact" });
  await expect(signIn).toBeVisible();
  await expect(reader).toBeDisabled();

  stage = "authenticate with isolated Keycloak";
  await Promise.all([
    page.waitForURL((url) => url.origin === new URL(issuer).origin),
    signIn.click(),
  ]);
  await page.locator("#username").fill(username);
  await page.locator("#password").fill(password);
  await Promise.all([
    page.waitForURL(`${origin}/research`),
    page.locator("#kc-login").click(),
  ]);
  await expect(reader).toBeEnabled();
  const context = page.context();
  const cookie = (await context.cookies(origin)).find(({ name }) => name === "__Host-edgeagent_session");
  assert.ok(cookie?.secure && cookie.httpOnly);
  assert.equal(cookie.path, "/");
  assert.equal(cookie.sameSite, "Lax");
  assert.ok(!(await context.cookies(issuer)).some(({ name }) => name === cookie.name));

  stage = "read authorized synthetic Research";
  const request = `${origin}/browser/v1/research-requests/${outcome.request_id}/outcome`;
  await page.getByRole("textbox", { name: "Request ID" }).fill(outcome.request_id);
  const [response] = await Promise.all([
    page.waitForResponse((response) => response.url() === request),
    reader.click(),
  ]);
  assert.equal(response.status(), 200);
  assert.equal(response.headers()["cache-control"], "no-store");
  const artifact = await response.json();
  assert.equal(artifact.status, "artifact");
  assert.equal(artifact.request_id, outcome.request_id);
  assert.deepEqual(artifact.ranking, outcome.ranking);
  await expect(published).toBeVisible();
  await expect(page.getByRole("cell", { name: String(outcome.ranking[0].score_ppm), exact: true })).toBeVisible();

  stage = "sign out locally";
  const [signOut] = await Promise.all([
    page.waitForResponse((response) => response.url() === `${origin}/browser/v1/session/sign-out`),
    page.getByRole("button", { name: "Sign out of EdgeAgent" }).click(),
  ]);
  assert.equal(signOut.status(), 204);
  await expect(signIn).toBeVisible();
  await expect(published).toBeHidden();
  const anonymous = await page.evaluate(async (url) => (await fetch(url, { cache: "no-store" })).status, request);
  assert.equal(anonymous, 401);
  console.log(JSON.stringify({
    chromium: browser.version(), signIn: "authenticated", researchStatus: response.status(),
    outcome: { requestId: artifact.request_id, ranking: artifact.ranking },
    signOutStatus: signOut.status(), readAfterSignOut: anonymous,
  }));
} catch (error) {
  console.error(`Browser qualification failed during ${stage} (${error.name}).`);
  console.error(JSON.stringify(statuses));
  process.exitCode = 1;
} finally {
  await browser.close();
}
