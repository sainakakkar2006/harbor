// Copyright (c) Meta Platforms, Inc. and affiliates.
// Started from the Astryx login-card page template (third-party sign-in removed).

import {useState, type CSSProperties} from 'react';
import {LifebuoyIcon} from '@heroicons/react/24/outline';
import {VStack} from '@astryxdesign/core/Layout';
import {Center} from '@astryxdesign/core/Center';
import {Text, Heading} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Link} from '@astryxdesign/core/Link';
import {Icon} from '@astryxdesign/core/Icon';
import {Banner} from '@astryxdesign/core/Banner';
import {CheckboxInput} from '@astryxdesign/core/CheckboxInput';
import {api, ApiError} from '../api';
import type {Session} from '../App';

const pageStyle: CSSProperties = {
  minHeight: 'calc(100dvh - 64px)',
  backgroundColor: 'var(--color-background-body)',
};
const contentStyle: CSSProperties = {width: '100%', maxWidth: 420};

type FieldError = {field: 'email' | 'password' | 'invite' | 'terms' | 'form'; message: string};

function fieldFor(code: string): FieldError['field'] {
  if (code === 'invalid_email' || code === 'email_taken') return 'email';
  if (code === 'weak_password' || code === 'bad_credentials') return 'password';
  if (code === 'invalid_invite') return 'invite';
  if (code === 'terms_required') return 'terms';
  return 'form';
}

export default function Login({mode, session}: {mode: 'login' | 'signup'; session: Session}) {
  const {config} = session;
  const params = new URLSearchParams(window.location.search);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [invite, setInvite] = useState(params.get('invite') ?? '');
  const [terms, setTerms] = useState(false);
  const [error, setError] = useState<FieldError | null>(null);
  const [busy, setBusy] = useState(false);

  if (session.me) {
    window.location.replace('/dashboard');
    return null;
  }

  const signupsOpen = config.signup_mode === 'open' || config.signup_mode === 'invite';
  const isSignup = mode === 'signup';

  const submit = async () => {
    setError(null);
    if (isSignup && !terms) {
      setError({field: 'terms', message: 'Please read and accept the terms to create an account.'});
      return;
    }
    setBusy(true);
    try {
      if (isSignup) {
        await api('/v1/auth/signup', {body: {email, password, accept_terms: terms, invite_code: invite}});
      }
      await api('/v1/auth/login', {body: {email, password}});
      window.location.assign('/dashboard');
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(0, 'error', 'Could not reach the server. Please try again.');
      setError({field: fieldFor(err.code), message: err.message});
      setBusy(false);
    }
  };

  const status = (field: FieldError['field']) =>
    error && error.field === field ? {type: 'error' as const, message: error.message} : undefined;

  return (
    <Center role="main" axis="both" padding={6} style={pageStyle}>
      <VStack gap={4} hAlign="center" style={contentStyle}>
        <VStack gap={2} hAlign="center">
          <Icon icon={LifebuoyIcon} size="lg" />
          <Text type="body" weight="bold" size="lg">Harbor</Text>
        </VStack>

        {config.signup_mode === 'off' ? (
          <Banner
            status="info"
            title="Accounts are not turned on for this server"
            description="This Harbor server is self-hosted. Use the API keys set by its operator; the quickstart shows how."
          />
        ) : isSignup && !signupsOpen ? (
          <Banner
            status="warning"
            title="Sign-ups are closed right now"
            description="If you already have an account, you can still log in."
            endContent={<Button label="Log in" variant="secondary" size="sm" href="/login" />}
          />
        ) : (
          <Card padding={8} width="100%">
            <form
              onSubmit={e => {
                e.preventDefault();
                void submit();
              }}>
              <VStack gap={4} hAlign="stretch">
                <VStack gap={1} hAlign="center">
                  <Heading level={2} accessibilityLevel={1}>
                    {isSignup ? 'Create your account' : 'Log in'}
                  </Heading>
                  <Text type="body" color="secondary" size="sm" justify="center">
                    {isSignup
                      ? config.signup_mode === 'invite'
                        ? 'Harbor is in an invite-only beta. You need an invite code.'
                        : 'Free while Harbor is in beta.'
                      : 'Use the email and password for your Harbor account.'}
                  </Text>
                </VStack>

                {error?.field === 'form' && <Banner status="error" title={error.message} />}

                <VStack gap={3}>
                  <TextInput
                    label="Email"
                    type="email"
                    placeholder="name@company.com"
                    value={email}
                    onChange={setEmail}
                    size="lg"
                    status={status('email')}
                  />
                  <TextInput
                    label="Password"
                    type="password"
                    placeholder={isSignup ? `At least ${config.min_password} characters` : 'Your password'}
                    value={password}
                    onChange={setPassword}
                    size="lg"
                    status={status('password')}
                  />
                  {isSignup && config.signup_mode === 'invite' && (
                    <TextInput
                      label="Invite code"
                      placeholder="inv_..."
                      value={invite}
                      onChange={setInvite}
                      size="lg"
                      status={status('invite')}
                    />
                  )}
                  {isSignup && (
                    <VStack gap={1}>
                      <CheckboxInput
                        label="I have read and accept the terms and the privacy notice"
                        value={terms}
                        onChange={checked => {
                          setTerms(checked);
                          if (checked && error?.field === 'terms') setError(null);
                        }}
                        status={status('terms')}
                      />
                      <Text type="supporting" color="secondary">
                        Read the <Link href="/terms" type="supporting">terms</Link> and the{' '}
                        <Link href="/privacy" type="supporting">privacy notice</Link>.
                      </Text>
                    </VStack>
                  )}
                </VStack>

                <Button
                  label={isSignup ? 'Create account' : 'Log in'}
                  variant="primary"
                  size="lg"
                  type="submit"
                  isLoading={busy}
                />

                <VStack gap={2} hAlign="center">
                  {isSignup ? (
                    <Text type="supporting" color="secondary">
                      Already have an account? <Link href="/login" type="supporting">Log in</Link>
                    </Text>
                  ) : signupsOpen ? (
                    <Text type="supporting" color="secondary">
                      New to Harbor? <Link href="/signup" type="supporting">Create an account</Link>
                    </Text>
                  ) : null}
                  {!isSignup && (
                    <Text type="supporting" color="secondary" justify="center">
                      Forgot your password? There is no email reset yet.
                      {config.contact_email
                        ? ` Write to ${config.contact_email} from your account email.`
                        : ' Contact the operator of this server.'}
                    </Text>
                  )}
                </VStack>
              </VStack>
            </form>
          </Card>
        )}
      </VStack>
    </Center>
  );
}
