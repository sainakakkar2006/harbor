// Copyright (c) Meta Platforms, Inc. and affiliates.
// Started from the Astryx blank page template.

import type {ReactNode} from 'react';
import {Layout, LayoutContent} from '@astryxdesign/core/Layout';
import {VStack} from '@astryxdesign/core/Stack';
import {Text, Heading} from '@astryxdesign/core/Text';
import {List, ListItem} from '@astryxdesign/core/List';
import {Banner} from '@astryxdesign/core/Banner';
import {Link} from '@astryxdesign/core/Link';
import type {Config} from '../api';

function Section({title, children}: {title: string; children: ReactNode}) {
  return (
    <VStack gap={2}>
      <Heading level={2}>{title}</Heading>
      {children}
    </VStack>
  );
}

function P({children}: {children: ReactNode}) {
  return (
    <Text as="p" type="body" display="block">
      {children}
    </Text>
  );
}

function contact(config: Config): ReactNode {
  return config.contact_email ? (
    <Link href={`mailto:${config.contact_email}`}>{config.contact_email}</Link>
  ) : (
    'the contact address the operator gives you'
  );
}

function Terms({config}: {config: Config}) {
  return (
    <>
      <Section title="Who runs this">
        <P>This Harbor server is run by {config.operator}. Questions go to {contact(config)}.</P>
      </Section>
      <Section title="What you get">
        <P>
          A free beta of the Harbor API: a risk check for messages in your chat app, crisis referrals to show, and
          counts for your yearly SB 243 report. There is no fee and no paid plan. The service can change, pause or stop
          at any time. There is no uptime promise.
        </P>
      </Section>
      <Section title="Harbor is not an emergency or medical service">
        <List density="compact" listStyle="disc">
          <ListItem label={<>Harbor does not contact your users, emergency services or anyone else.</>} />
          <ListItem label={<>It can miss real risk, and it can flag messages that are not risky. It is not a clinical tool and has not been reviewed by clinicians.</>} />
          <ListItem label={<>You decide how your app responds, and you stay responsible for your own legal duties, including under SB 243. Harbor is not legal advice.</>} />
        </List>
      </Section>
      <Section title="What you agree to">
        <List density="compact" listStyle="disc">
          <ListItem label={<>Keep your API keys on your server and secret. Revoke a key if it leaks.</>} />
          <ListItem label={<>Do not put names, emails, phone numbers or other identifiers in conversation_id. Use a random or internal id.</>} />
          <ListItem label={<>Tell your own users, in your privacy notice, that a third-party safety check reads their messages.</>} />
          <ListItem label={<>Do not use Harbor's results to deny service to people, to report users to authorities, or to build profiles of people.</>} />
          <ListItem label={<>Do not try to break, overload or get around the limits of the service.</>} />
        </List>
        <P>The operator can suspend an account that breaks these rules or puts the service at risk.</P>
      </Section>
      <Section title="No warranty">
        <P>
          The service is provided as is, without warranties of any kind. As far as the law allows, the operator is not
          liable for any loss that comes from using it or from it being unavailable. The source code is available under
          the MIT license.
        </P>
      </Section>
      <Section title="Ending">
        <P>
          You can delete your account at any time from the dashboard. If the service shuts down, the operator will try
          to tell account holders by email first.
        </P>
      </Section>
      <Section title="Changes">
        <P>
          These terms are version {config.terms_version}. If they change, the new version and date appear here. Using
          the service after a change means you accept the new version.
        </P>
      </Section>
    </>
  );
}

function Privacy({config}: {config: Config}) {
  return (
    <>
      <Section title="Who runs this">
        <P>This Harbor server is run by {config.operator}. Privacy questions go to {contact(config)}.</P>
      </Section>
      <Section title="About you, the account holder">
        <List density="compact" listStyle="disc">
          <ListItem label={<>Your email address, when you signed up and last logged in, and which terms version you accepted.</>} />
          <ListItem label={<>Your password as a scrypt hash. Nobody can read the password itself.</>} />
          <ListItem label={<>Your API keys and login sessions as SHA-256 hashes, plus the key names you choose.</>} />
        </List>
      </Section>
      <Section title="About your users">
        <P>
          Harbor never stores the text of messages. For each check it stores only: the time, your account, a salted hash
          of the conversation id, the risk level, the risk categories, the recommended action, whether a referral was
          issued, which engine answered and how long it took.
        </P>
        <P>
          {config.model_provider
            ? `To make a check, the messages you send are passed to the ${config.model_provider} and processed under Google's terms for that API. Harbor does not keep them after the check.`
            : 'On this server, checks run on the server itself with a keyword screen. Message text is not sent to any other company and is not kept after the check.'}
        </P>
        <P>The hosting provider's request logs may record IP addresses for a short time.</P>
      </Section>
      <Section title="Sharing">
        <P>
          Harbor does not sell data and shows no ads. The only other companies involved are the hosting and database
          providers{config.model_provider ? ' and the model provider named above' : ''}.
        </P>
      </Section>
      <Section title="How long and how to delete">
        <P>
          Your account and your check records are kept until you delete your account, because the records are your SB 243
          evidence. Delete account on the dashboard erases your account, keys, sessions and every check record for your
          account at once. Copies in the database provider's backups, if any, expire on that provider's schedule.
        </P>
      </Section>
      <Section title="Changes">
        <P>This notice is version {config.terms_version}. Changes will appear on this page with a new date.</P>
      </Section>
    </>
  );
}

export default function Legal({kind, config}: {kind: 'terms' | 'privacy'; config: Config}) {
  return (
    <Layout
      height="auto"
      contentWidth={760}
      content={
        <LayoutContent role="main" padding={8}>
          <VStack gap={6}>
            <VStack gap={2}>
              <Text as="h1" type="display-2">{kind === 'terms' ? 'Terms of use' : 'Privacy notice'}</Text>
              <Text type="supporting" color="secondary">Version {config.terms_version}</Text>
            </VStack>
            <Banner
              status="info"
              title="If you or someone you know is struggling, call or text 988 in the US."
              collapsible={false}
            />
            {kind === 'terms' ? <Terms config={config} /> : <Privacy config={config} />}
          </VStack>
        </LayoutContent>
      }
    />
  );
}
