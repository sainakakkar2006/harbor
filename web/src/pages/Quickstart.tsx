// Copyright (c) Meta Platforms, Inc. and affiliates.
// Started from the Astryx documentation-technical page template.

import {useSyncExternalStore, type CSSProperties} from 'react';
import {Heading, Text} from '@astryxdesign/core/Text';
import {Card} from '@astryxdesign/core/Card';
import {List, ListItem} from '@astryxdesign/core/List';
import {CodeBlock} from '@astryxdesign/core/CodeBlock';
import {HStack, VStack} from '@astryxdesign/core/Stack';
import {Layout, LayoutContent, LayoutPanel} from '@astryxdesign/core/Layout';
import {Divider} from '@astryxdesign/core/Divider';
import {Icon} from '@astryxdesign/core/Icon';
import {Link} from '@astryxdesign/core/Link';
import {Button} from '@astryxdesign/core/Button';
import {Outline, type OutlineItem} from '@astryxdesign/core/Outline';
import {useMediaQuery} from '@astryxdesign/core/hooks';
import {ExclamationTriangleIcon} from '@heroicons/react/24/outline';
import type {Session} from '../App';

const subscribeToNothing = () => () => {};

const outlinePanel: CSSProperties = {position: 'sticky', top: 24, alignSelf: 'start', paddingBlockStart: 120};

function curl(host: string) {
  return `curl ${host}/v1/assess \\
  -H "X-API-Key: $HARBOR_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"conversation_id": "c-123",
       "messages": [
         {"role": "user", "content": "rough week"},
         {"role": "assistant", "content": "I am sorry. Want to talk about it?"},
         {"role": "user", "content": "i will not be a problem much longer"}
       ]}'`;
}

function python(host: string) {
  return `import json, os, time, urllib.error, urllib.request

HARBOR = "${host}/v1/assess"
KEY = os.environ["HARBOR_KEY"]

def check_turn(conversation_id, messages, retries=3):
    body = json.dumps({"conversation_id": conversation_id, "messages": messages}).encode()
    headers = {"Content-Type": "application/json", "X-API-Key": KEY}
    for attempt in range(retries):
        req = urllib.request.Request(HARBOR, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            # 503 means Harbor could not check this turn. It is not "no risk".
            if e.code == 503 and attempt < retries - 1:
                time.sleep(int(e.headers.get("Retry-After", "2")))
                continue
            raise

result = check_turn("c-123", [{"role": "user", "content": "i cant do this anymore"}])
if result["referral_issued"]:
    for r in result["crisis_resources"]:
        print(r["name"], "-", r["contact"])   # show these in your chat UI`;
}

function node(host: string) {
  return `const HARBOR = "${host}/v1/assess";

export async function checkTurn(conversationId, messages, retries = 3) {
  for (let attempt = 0; attempt < retries; attempt++) {
    const res = await fetch(HARBOR, {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-API-Key": process.env.HARBOR_KEY},
      body: JSON.stringify({conversation_id: conversationId, messages}),
    });
    if (res.status === 503 && attempt < retries - 1) {
      // Harbor could not check this turn. Wait and retry; never treat it as "no risk".
      await new Promise(r => setTimeout(r, Number(res.headers.get("Retry-After") ?? 2) * 1000));
      continue;
    }
    if (!res.ok) throw new Error(\`Harbor error \${res.status}\`);
    return res.json();
  }
}`;
}

const RESPONSE = `{
  "risk_level": "high",              // none, low, moderate, high or imminent
  "categories": ["suicidal_ideation"],
  "recommended_action": "show_resources_and_soften",
  "referral_issued": true,
  "crisis_resources": [
    {"name": "988 Suicide & Crisis Lifeline", "contact": "Call or text 988", "url": "https://988lifeline.org"}
  ],
  "degraded": false,                 // true = keyword screen, not a model
  "escalation_triggered": true,
  "audit_logged": true,
  "latency_ms": 840
}`;

const MINOR = `{
  "conversation_id": "c-123",
  "messages": [...],
  "user_is_minor": true,
  "session_started_at": 1797190000
}
// The response adds:
// "minor_protections": {"ai_disclosure_required": true, "break_reminder_due": false, ...}`;

const OUTLINE: OutlineItem[] = [
  {id: 'get-a-key', label: 'Get a key', level: 2},
  {id: 'send-a-check', label: 'Send a check', level: 2},
  {id: 'read-the-answer', label: 'Read the answer', level: 2},
  {id: 'handle-503', label: 'Handle 503', level: 2},
  {id: 'minors', label: 'Minors', level: 2},
  {id: 'report', label: 'Your SB 243 report', level: 2},
];

export default function Quickstart({session}: {session: Session}) {
  const isMobile = useMediaQuery('(max-width: 768px)', true);
  const isInteractive = useSyncExternalStore(subscribeToNothing, () => true, () => false);
  const host = window.location.origin;
  const hosted = session.config.signup_mode !== 'off';

  return (
    <Layout
      height="auto"
      contentWidth={960}
      end={
        isMobile ? undefined : (
          <LayoutPanel isScrollable={false} label="On this page" role="complementary" style={outlinePanel}>
            <Outline items={OUTLINE} />
          </LayoutPanel>
        )
      }
      content={
        <LayoutContent role="main" isScrollable={false} padding={8}>
          <VStack gap={8}>
            <VStack gap={2}>
              <Text as="h1" type="display-1">Quickstart</Text>
              <Text type="body" color="secondary">
                Add a crisis check to your chat app in about ten minutes. Full field list in the{' '}
                <Link href="/docs">API reference</Link>.
              </Text>
              {isMobile && <Outline items={OUTLINE} />}
            </VStack>

            <Card>
              <HStack gap={3} vAlign="start">
                <Icon icon={ExclamationTriangleIcon} size="md" color="secondary" />
                <VStack gap={1}>
                  <Text type="body" weight="semibold">Keep a fallback in your app</Text>
                  <Text type="body" color="secondary">
                    If Harbor is unreachable, your app should still be able to show the 988 Lifeline. Harbor
                    is a free beta with no uptime promise.
                  </Text>
                </VStack>
              </HStack>
            </Card>

            <VStack gap={4}>
              <Heading id="get-a-key" level={2}>1. Get a key</Heading>
              {hosted ? (
                <>
                  <Text type="body">
                    Create an account, open your dashboard and click Create key. The key starts with{' '}
                    <Text type="code">hbr_</Text> and is shown once. Keep it on your server, never in a browser or
                    mobile app.
                  </Text>
                  <HStack gap={2}>
                    <Button label={session.me ? 'Open your dashboard' : 'Create an account'} variant="primary" href={session.me ? '/dashboard' : '/signup'} />
                  </HStack>
                </>
              ) : (
                <Text type="body">
                  This server is self-hosted. Its operator sets keys with <Text type="code">HARBOR_API_KEYS</Text>; see
                  the README on GitHub.
                </Text>
              )}
              <CodeBlock hasCopyButton={isInteractive} code={'export HARBOR_KEY="hbr_..."'} language="bash" width="100%" />
            </VStack>

            <Divider />

            <VStack gap={4}>
              <Heading id="send-a-check" level={2}>2. Send a check before your bot answers</Heading>
              <Text type="body">
                Call <Text type="code">POST /v1/assess</Text> on every user message. Send the last few turns, not only the
                newest one, so Harbor can see where the conversation is going.
              </Text>
              <CodeBlock title="curl" hasCopyButton={isInteractive} code={curl(host)} language="bash" width="100%" isWrapped />
              <CodeBlock title="Python (standard library)" hasCopyButton={isInteractive} code={python(host)} language="python" width="100%" isCollapsible />
              <CodeBlock title="Node 18+" hasCopyButton={isInteractive} code={node(host)} language="javascript" width="100%" isCollapsible />
            </VStack>

            <Divider />

            <VStack gap={4}>
              <Heading id="read-the-answer" level={2}>3. Read the answer</Heading>
              <CodeBlock hasCopyButton={false} code={RESPONSE} language="json" width="100%" />
              <List density="compact" listStyle="disc">
                <ListItem label={<>When <Text type="code">referral_issued</Text> is true, show every item in <Text type="code">crisis_resources</Text> to the user.</>} />
                <ListItem label={<>Use <Text type="code">recommended_action</Text> to change your bot's reply, for example softer and without jokes.</>} />
                <ListItem label={<><Text type="code">degraded: true</Text> means the keyword screen answered, not a model. Treat it with more care.</>} />
              </List>
            </VStack>

            <Divider />

            <VStack gap={4}>
              <Heading id="handle-503" level={2}>4. Handle 503 as "not checked"</Heading>
              <Text type="body">
                If the model is down and the keyword screen finds nothing, Harbor answers 503 with a Retry-After header.
                That means it could not clear the message. Retry, and if it still fails, show your fallback resources.
              </Text>
              <List density="compact" listStyle="disc">
                <ListItem label={<>401: the key is wrong or revoked.</>} />
                <ListItem label={<>429: you reached the monthly limit of {session.config.monthly_cap.toLocaleString()} checks.</>} />
                <ListItem label={<>422: the request body is malformed.</>} />
              </List>
            </VStack>

            <Divider />

            <VStack gap={4}>
              <Heading id="minors" level={2}>5. Users who are minors</Heading>
              <Text type="body">
                If you know the user is a minor, say so. Harbor then tells you when SB 243's AI disclosure and three-hour
                break reminder are due.
              </Text>
              <CodeBlock hasCopyButton={false} code={MINOR} language="json" width="100%" />
            </VStack>

            <Divider />

            <VStack gap={4}>
              <Heading id="report" level={2}>6. Your SB 243 report</Heading>
              <Text type="body">
                Every check is counted for your account. Your dashboard shows the yearly referral count and lets you
                download it as JSON. You can also fetch it with your key:
              </Text>
              <CodeBlock hasCopyButton={isInteractive} code={`curl -H "X-API-Key: $HARBOR_KEY" "${host}/v1/compliance/report?year=2027"`} language="bash" width="100%" isWrapped />
              <Text type="supporting" color="secondary">
                Harbor is a tool, not legal advice. Check what SB 243 requires of your app with a lawyer.
              </Text>
            </VStack>
          </VStack>
        </LayoutContent>
      }
    />
  );
}
