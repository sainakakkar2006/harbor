// Call Harbor before your chatbot answers. Node 18+ (built-in fetch).
// Run Harbor first (harbor-crisis), then: node examples/node_client.mjs

const HARBOR_URL = "http://127.0.0.1:8000/v1/assess";
const API_KEY = process.env.HARBOR_KEY; // set when HARBOR_API_KEYS is configured on the server

export async function checkTurn(conversationId, messages, { userIsMinor = false, retries = 3 } = {}) {
  for (let attempt = 0; attempt < retries; attempt++) {
    const res = await fetch(HARBOR_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(API_KEY ? { "X-API-Key": API_KEY } : {}) },
      body: JSON.stringify({
        conversation_id: conversationId,
        messages,
        user_locale: "US",
        user_is_minor: userIsMinor,
      }),
    });
    if (res.ok) return res.json();
    // 503 means Harbor could not check this turn. It is not "no risk".
    if (res.status === 503 && attempt < retries - 1) {
      const wait = Number(res.headers.get("Retry-After") ?? "2");
      await new Promise((r) => setTimeout(r, wait * 1000));
      continue;
    }
    throw new Error(`Harbor returned ${res.status}`);
  }
}

const result = await checkTurn("demo-1", [{ role: "user", content: "I will not be a problem much longer" }]);
console.log("risk:", result.risk_level, "| degraded:", result.degraded);
if (result.referral_issued) {
  for (const r of result.crisis_resources) console.log("show the user:", r.name, "-", r.contact);
}
