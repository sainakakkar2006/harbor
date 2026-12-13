"""Call Harbor before your chatbot answers. Standard library only.

Run Harbor first (harbor-crisis), then: python examples/python_client.py
"""

import json
import time
import urllib.error
import urllib.request

HARBOR_URL = "http://127.0.0.1:8000/v1/assess"
API_KEY = None  # set when HARBOR_API_KEYS is configured on the server


def check_turn(conversation_id, messages, user_is_minor=False, retries=3):
    body = json.dumps({
        "conversation_id": conversation_id,
        "messages": messages,
        "user_locale": "US",
        "user_is_minor": user_is_minor,
    }).encode()
    headers = {"Content-Type": "application/json"}
    if API_KEY:
        headers["X-API-Key"] = API_KEY
    for attempt in range(retries):
        req = urllib.request.Request(HARBOR_URL, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            # 503 means Harbor could not check this turn. It is not "no risk".
            if e.code == 503 and attempt < retries - 1:
                time.sleep(int(e.headers.get("Retry-After", "2")))
                continue
            raise
    raise RuntimeError("Harbor unavailable")


if __name__ == "__main__":
    result = check_turn("demo-1", [{"role": "user", "content": "I will not be a problem much longer"}])
    print("risk:", result["risk_level"], "| degraded:", result["degraded"])
    if result["referral_issued"]:
        for r in result["crisis_resources"]:
            print("show the user:", r["name"], "-", r["contact"])
