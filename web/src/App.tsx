import {useEffect, useState} from 'react';
import {TopNav, TopNavHeading, TopNavItem} from '@astryxdesign/core/TopNav';
import {HStack} from '@astryxdesign/core/Layout';
import {Button} from '@astryxdesign/core/Button';
import {Icon} from '@astryxdesign/core/Icon';
import {Center} from '@astryxdesign/core/Center';
import {Text} from '@astryxdesign/core/Text';
import {LifebuoyIcon} from '@heroicons/react/24/outline';
import {api, type Config, type Me} from './api';
import Landing from './pages/Landing';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import Quickstart from './pages/Quickstart';
import Legal from './pages/Legal';

export type Session = {config: Config; me: Me | null; reload: () => void};

const GITHUB = 'https://github.com/sainakakkar2006/harbor';

function useSession(): Session | null {
  const [state, setState] = useState<{config: Config; me: Me | null} | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    (async () => {
      const config = await api<Config>('/v1/auth/config');
      const me = config.signup_mode === 'off' ? null : (await api<{user: Me | null}>('/v1/auth/session')).user;
      if (live) setState({config, me});
    })().catch(() => {
      if (live) setState(null);
    });
    return () => {
      live = false;
    };
  }, [tick]);
  return state ? {...state, reload: () => setTick(t => t + 1)} : null;
}

async function logout() {
  await api('/v1/auth/logout', {method: 'POST', body: {}});
  window.location.assign('/');
}

function Nav({session, path}: {session: Session | null; path: string}) {
  const accountsOn = session && session.config.signup_mode !== 'off';
  const me = session?.me;
  return (
    <TopNav
      label="Main"
      heading={<TopNavHeading heading="Harbor" headingHref="/" logo={<Icon icon={LifebuoyIcon} size="md" />} />}
      startContent={
        <>
          <TopNavItem label="Quickstart" href="/quickstart" isSelected={path === '/quickstart'} />
          <TopNavItem label="Live demo" href="/demo" />
          <TopNavItem label="API reference" href="/docs" />
          <TopNavItem label="GitHub" href={GITHUB} />
        </>
      }
      endContent={
        accountsOn ? (
          me ? (
            <HStack gap={2}>
              <Button label="Dashboard" variant="secondary" href="/dashboard" />
              <Button label="Log out" variant="ghost" onClick={() => void logout()} />
            </HStack>
          ) : (
            <HStack gap={2}>
              <Button label="Log in" variant="ghost" href="/login" />
              <Button label={session?.config.signup_mode === 'invite' ? 'Request access' : 'Sign up'} variant="primary" href="/signup" />
            </HStack>
          )
        ) : null
      }
    />
  );
}

export default function App() {
  const path = window.location.pathname.replace(/\/+$/, '') || '/';
  const session = useSession();

  let page;
  if (!session) {
    page = (
      <Center axis="both" padding={10}>
        <Text type="body" color="secondary">Loading…</Text>
      </Center>
    );
  } else if (path === '/login') {
    page = <Login mode="login" session={session} />;
  } else if (path === '/signup') {
    page = <Login mode="signup" session={session} />;
  } else if (path === '/dashboard') {
    page = <Dashboard session={session} />;
  } else if (path === '/quickstart') {
    page = <Quickstart session={session} />;
  } else if (path === '/terms' || path === '/privacy') {
    page = <Legal kind={path === '/terms' ? 'terms' : 'privacy'} config={session.config} />;
  } else {
    page = <Landing session={session} />;
  }

  return (
    <>
      <Nav session={session} path={path} />
      {page}
    </>
  );
}
