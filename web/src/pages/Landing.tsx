// Copyright (c) Meta Platforms, Inc. and affiliates.
// Started from the Astryx centered-hero page template.

import {VStack, HStack, Layout, LayoutContent} from '@astryxdesign/core/Layout';
import {Text, Heading} from '@astryxdesign/core/Text';
import {Button} from '@astryxdesign/core/Button';
import {Icon} from '@astryxdesign/core/Icon';
import {Badge} from '@astryxdesign/core/Badge';
import {Card} from '@astryxdesign/core/Card';
import {Grid} from '@astryxdesign/core/Grid';
import {CodeBlock} from '@astryxdesign/core/CodeBlock';
import {Divider} from '@astryxdesign/core/Divider';
import {Link} from '@astryxdesign/core/Link';
import {List, ListItem} from '@astryxdesign/core/List';
import {rtlStyles} from '@astryxdesign/core/utils';
import {ArrowRightIcon} from '@heroicons/react/20/solid';
import {
  MagnifyingGlassIcon,
  PhoneIcon,
  DocumentCheckIcon,
  LockClosedIcon,
} from '@heroicons/react/24/outline';
import type {Session} from '../App';

const SAMPLE = `curl https://YOUR-HARBOR-HOST/v1/assess \\
  -H "X-API-Key: $HARBOR_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"conversation_id": "c-123",
       "messages": [{"role": "user", "content": "i cant do this anymore"}]}'`;

const SAMPLE_REPLY = `{
  "risk_level": "high",
  "recommended_action": "show_resources_and_soften",
  "referral_issued": true,
  "crisis_resources": [
    {"name": "988 Suicide & Crisis Lifeline", "contact": "Call or text 988"},
    {"name": "Crisis Text Line", "contact": "Text HOME to 741741"}
  ],
  "degraded": false
}`;

const FEATURES = [
  {
    icon: MagnifyingGlassIcon,
    title: 'Check every message',
    body: 'One API call per user turn returns a risk level from none to imminent, looking at the recent conversation, not one line alone.',
  },
  {
    icon: PhoneIcon,
    title: 'Show the right help',
    body: 'When the risk is moderate or higher, you get crisis referrals to show, like the 988 Lifeline, and an optional webhook to alert a person on your team.',
  },
  {
    icon: DocumentCheckIcon,
    title: 'Keep the SB 243 counts',
    body: 'Every check is logged for your yearly report: how many referrals you issued and how detection works. Download it from your dashboard.',
  },
  {
    icon: LockClosedIcon,
    title: 'Store no message text',
    body: 'The audit log keeps a salted hash of the conversation id and the result. It never keeps what your users wrote.',
  },
];

function accessLabel(mode: string): {badge: string; cta: string; variant: 'info' | 'success' | 'warning'} {
  if (mode === 'open') return {badge: 'Free while in beta', cta: 'Create a free account', variant: 'success'};
  if (mode === 'invite') return {badge: 'Invite-only beta', cta: 'Sign up with an invite', variant: 'info'};
  if (mode === 'closed') return {badge: 'Sign-ups are closed', cta: 'Log in', variant: 'warning'};
  return {badge: 'Self-hosted', cta: 'Read the quickstart', variant: 'info'};
}

export default function Landing({session}: {session: Session}) {
  const mode = session.config.signup_mode;
  const access = accessLabel(mode);
  const ctaHref = mode === 'off' ? '/quickstart' : mode === 'closed' ? '/login' : session.me ? '/dashboard' : '/signup';
  return (
    <Layout
      height="auto"
      contentWidth={1100}
      content={
        <LayoutContent role="main" padding={6}>
          <VStack gap={10}>
            <VStack gap={6} hAlign="center">
              <Badge label={access.badge} variant={access.variant} />
              <VStack gap={3} hAlign="center">
                <Heading level={1} type="display-2" justify="center" textWrap="balance">
                  A crisis check for your AI chat app
                </Heading>
                <Text type="large" color="secondary" justify="center" textWrap="balance">
                  Send each user message to one API call. Harbor tells you when someone may be at
                  risk of suicide or self-harm, gives you crisis referrals to show, and keeps the
                  counts California SB 243 asks for, without storing what your users wrote.
                </Text>
              </VStack>
              <HStack gap={3} wrap="wrap" hAlign="center">
                <Button
                  label={session.me ? 'Go to your dashboard' : access.cta}
                  variant="primary"
                  href={ctaHref}
                  endContent={<Icon icon={ArrowRightIcon} size="sm" color="inherit" xstyle={rtlStyles.mirror} />}
                />
                <Button label="Try the live demo" variant="secondary" href="/demo" />
              </HStack>
            </VStack>

            <Grid columns={{minWidth: 240, max: 4, repeat: 'fit'}} gap={4}>
              {FEATURES.map(f => (
                <Card key={f.title}>
                  <VStack gap={2}>
                    <Icon icon={f.icon} size="md" color="accent" />
                    <Heading level={3} accessibilityLevel={2}>{f.title}</Heading>
                    <Text type="body" color="secondary">{f.body}</Text>
                  </VStack>
                </Card>
              ))}
            </Grid>

            <VStack gap={4}>
              <Heading level={2}>One call per message</Heading>
              <Grid columns={{minWidth: 320, max: 2, repeat: 'fit'}} gap={4}>
                <CodeBlock title="Request" code={SAMPLE} language="bash" width="100%" isWrapped />
                <CodeBlock title="Response (trimmed)" code={SAMPLE_REPLY} language="json" width="100%" />
              </Grid>
              <Text type="body" color="secondary">
                If the language model is down and the backup keyword screen finds nothing, Harbor
                answers 503 instead of a false "none", so your app can retry. The{' '}
                <Link href="/quickstart">quickstart</Link> shows the full flow.
              </Text>
            </VStack>

            <Card>
              <VStack gap={3}>
                <Heading level={2}>What Harbor is not</Heading>
                <List density="compact" listStyle="disc">
                  <ListItem label={<>Not a medical device, a clinician or an emergency service. It does not call anyone for your users.</>} />
                  <ListItem label={<>Not perfect. Without a language model, the keyword screen caught 14 of 20 risky messages in held-out tests and misses risk said without risk words.</>} />
                  <ListItem label={<>Not legal advice. It helps you run and document a crisis protocol; it does not by itself make you compliant with SB 243 or any other law.</>} />
                </List>
              </VStack>
            </Card>

            <Divider />

            <VStack gap={2} hAlign="center">
              <Text type="body" justify="center">
                If you or someone you know is struggling, call or text <Text type="body" weight="bold">988</Text> in the US.
              </Text>
              <HStack gap={4} wrap="wrap" hAlign="center">
                <Link href="/terms" type="supporting">Terms</Link>
                <Link href="/privacy" type="supporting">Privacy</Link>
                <Link href="https://github.com/sainakakkar2006/harbor" type="supporting">Source code (MIT)</Link>
              </HStack>
            </VStack>
          </VStack>
        </LayoutContent>
      }
    />
  );
}
