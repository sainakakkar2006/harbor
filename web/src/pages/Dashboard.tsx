// Copyright (c) Meta Platforms, Inc. and affiliates.
// Started from the Astryx dashboard page template (charts replaced by tiles and tables).

import {useCallback, useEffect, useState} from 'react';
import {VStack, HStack, Layout, LayoutContent} from '@astryxdesign/core/Layout';
import {Text, Heading} from '@astryxdesign/core/Text';
import {Card} from '@astryxdesign/core/Card';
import {Button} from '@astryxdesign/core/Button';
import {ProgressBar} from '@astryxdesign/core/ProgressBar';
import {Grid} from '@astryxdesign/core/Grid';
import {Table, proportional, pixel} from '@astryxdesign/core/Table';
import type {TableColumn} from '@astryxdesign/core/Table';
import {Badge} from '@astryxdesign/core/Badge';
import {Banner} from '@astryxdesign/core/Banner';
import {CodeBlock} from '@astryxdesign/core/CodeBlock';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Dialog, DialogHeader} from '@astryxdesign/core/Dialog';
import {Divider} from '@astryxdesign/core/Divider';
import {Icon} from '@astryxdesign/core/Icon';
import {Link} from '@astryxdesign/core/Link';
import {useToast} from '@astryxdesign/core/Toast';
import {VisuallyHidden} from '@astryxdesign/core/VisuallyHidden';
import {ArrowPathIcon as RefreshIcon, ArrowDownTrayIcon, PlusIcon} from '@heroicons/react/24/outline';
import {api, ApiError, formatDate, type ApiKey, type NewKey, type Report, type Stats} from '../api';
import type {Session} from '../App';

type DayRow = {id: string; date: string; assessments: number; referrals: number};
type KeyRow = ApiKey & Record<string, unknown> & {rowId: string};

function MetricCard({label, value, detail}: {label: string; value: string; detail: string}) {
  return (
    <Card>
      <VStack gap={2}>
        <Heading level={4} accessibilityLevel={3}>{label}</Heading>
        <Heading level={2} accessibilityLevel={4}>{value}</Heading>
        <Text type="supporting" color="secondary">{detail}</Text>
      </VStack>
    </Card>
  );
}

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : 'Could not reach the server. Please try again.';
}

function download(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function KeysCard({onChange}: {onChange: () => void}) {
  const showToast = useToast();
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [max, setMax] = useState(5);
  const [name, setName] = useState('');
  const [created, setCreated] = useState<NewKey | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const r = await api<{keys: ApiKey[]; max: number}>('/v1/account/keys');
    setKeys(r.keys);
    setMax(r.max);
  }, []);
  useEffect(() => {
    void load().catch(e => setError(errorText(e)));
  }, [load]);

  const create = async () => {
    setBusy(true);
    setError('');
    try {
      const k = await api<NewKey>('/v1/account/keys', {body: {name: name || 'default'}});
      setCreated(k);
      setName('');
      await load();
      onChange();
    } catch (e) {
      setError(errorText(e));
    }
    setBusy(false);
  };

  const revoke = async (k: ApiKey) => {
    try {
      await api(`/v1/account/keys/${k.id}`, {method: 'DELETE'});
      showToast({body: `Revoked "${k.name}". Requests with it now get 401.`, uniqueID: `revoke-${k.id}`});
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  };

  const active = (keys ?? []).filter(k => !k.revoked).length;
  const columns: TableColumn<KeyRow>[] = [
    {key: 'name', header: 'Name', width: proportional(1)},
    {
      key: 'prefix',
      header: 'Key',
      width: pixel(150),
      renderCell: (k: KeyRow) => <Text type="code">{k.prefix}…</Text>,
    },
    {key: 'created_at', header: 'Created', width: pixel(120), renderCell: (k: KeyRow) => formatDate(k.created_at)},
    {key: 'last_used_at', header: 'Last used', width: pixel(120), renderCell: (k: KeyRow) => formatDate(k.last_used_at)},
    {
      key: 'revoked',
      header: 'Status',
      width: pixel(100),
      renderCell: (k: KeyRow) => <Badge label={k.revoked ? 'Revoked' : 'Active'} variant={k.revoked ? 'neutral' : 'success'} />,
    },
    {
      key: 'id',
      header: <VisuallyHidden>Actions</VisuallyHidden>,
      width: pixel(100),
      renderCell: (k: KeyRow) =>
        k.revoked ? null : <Button label="Revoke" variant="secondary" size="sm" onClick={() => void revoke(k)} />,
    },
  ];

  return (
    <Card>
      <VStack gap={4}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={2}>
          <Heading level={3} accessibilityLevel={2}>API keys</Heading>
          <Text type="supporting" color="secondary">{active} of {max} active</Text>
        </HStack>
        {created && (
          <Banner
            status="success"
            title={`Your new key "${created.name}"`}
            description="Copy it now. Harbor stores only a hash, so it cannot show this key again."
            isDismissable
            onDismiss={() => setCreated(null)}
            collapsible={false}>
            <CodeBlock code={created.key} hasLanguageLabel={false} width="100%" isWrapped />
          </Banner>
        )}
        {error && <Banner status="error" title={error} isDismissable onDismiss={() => setError('')} />}
        <form
          onSubmit={e => {
            e.preventDefault();
            void create();
          }}>
          <HStack gap={2} vAlign="end" wrap="wrap">
            <TextInput label="New key name" placeholder="production" value={name} onChange={setName} width={260} />
            <Button
              label="Create key"
              variant="primary"
              type="submit"
              isLoading={busy}
              isDisabled={active >= max}
              icon={<Icon icon={PlusIcon} size="sm" />}
            />
          </HStack>
        </form>
        {keys && keys.length > 0 ? (
          <Table<KeyRow>
            data={keys.map(k => ({...k, rowId: String(k.id)}) as KeyRow)}
            columns={columns}
            idKey="rowId"
            density="compact"
            dividers="rows"
            hasHover
          />
        ) : (
          <Text type="body" color="secondary">
            No keys yet. Create one, then follow the <Link href="/quickstart">quickstart</Link> to send your first check.
          </Text>
        )}
      </VStack>
    </Card>
  );
}

function ReportCard() {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState('');
  const year = new Date().getUTCFullYear();
  useEffect(() => {
    api<Report>(`/v1/account/report?year=${year}`).then(setReport).catch(e => setError(errorText(e)));
  }, [year]);
  return (
    <Card>
      <VStack gap={4}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={2}>
          <Heading level={3} accessibilityLevel={2}>SB 243 report, {year}</Heading>
          <Button
            label="Download JSON"
            variant="secondary"
            size="sm"
            isDisabled={!report}
            icon={<Icon icon={ArrowDownTrayIcon} size="sm" />}
            onClick={() => report && download(`harbor-sb243-report-${year}.json`, report)}
          />
        </HStack>
        {error && <Banner status="error" title={error} />}
        {report && (
          <VStack gap={3}>
            <Grid columns={{minWidth: 180, max: 2, repeat: 'fit'}} gap={3}>
              <VStack gap={1}>
                <Text type="supporting" color="secondary">Crisis referrals issued</Text>
                <Heading level={3} accessibilityLevel={3}>{report.crisis_referral_notifications_issued.toLocaleString()}</Heading>
              </VStack>
              <VStack gap={1}>
                <Text type="supporting" color="secondary">Messages checked</Text>
                <Heading level={3} accessibilityLevel={3}>{report.total_assessments.toLocaleString()}</Heading>
              </VStack>
            </Grid>
            <Text type="body" color="secondary">{report.detection_protocol}</Text>
            <Text type="supporting" color="secondary">
              SB 243 annual reports start July 1, 2027. Check your own duties with a lawyer; this file is evidence, not a filing.
            </Text>
          </VStack>
        )}
      </VStack>
    </Card>
  );
}

function AccountCard({email}: {email: string}) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [message, setMessage] = useState<{ok: boolean; text: string} | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePw, setDeletePw] = useState('');
  const [deleteError, setDeleteError] = useState('');

  const changePassword = async () => {
    setMessage(null);
    try {
      await api('/v1/account/password', {body: {current_password: current, new_password: next}});
      window.location.assign('/login');
    } catch (e) {
      setMessage({ok: false, text: errorText(e)});
    }
  };

  const deleteAccount = async () => {
    setDeleteError('');
    try {
      await api('/v1/account/delete', {body: {password: deletePw}});
      window.location.assign('/');
    } catch (e) {
      setDeleteError(errorText(e));
    }
  };

  return (
    <Card>
      <VStack gap={4}>
        <Heading level={3} accessibilityLevel={2}>Account</Heading>
        <Text type="body" color="secondary">Logged in as {email}</Text>
        <form
          onSubmit={e => {
            e.preventDefault();
            void changePassword();
          }}>
          <VStack gap={3}>
            <Heading level={4} accessibilityLevel={3}>Change password</Heading>
            {message && <Banner status={message.ok ? 'success' : 'error'} title={message.text} />}
            <HStack gap={2} wrap="wrap" vAlign="end">
              <TextInput label="Current password" type="password" value={current} onChange={setCurrent} width={220} />
              <TextInput label="New password" type="password" value={next} onChange={setNext} width={220} />
              <Button label="Change password" variant="secondary" type="submit" />
            </HStack>
            <Text type="supporting" color="secondary">Changing it logs you out on every device.</Text>
          </VStack>
        </form>
        <Divider />
        <VStack gap={2}>
          <Heading level={4} accessibilityLevel={3}>Delete account</Heading>
          <Text type="body" color="secondary">
            Deletes your account, your API keys and every logged check for your account. This cannot be undone.
          </Text>
          <HStack>
            <Button label="Delete account" variant="secondary" onClick={() => setDeleteOpen(true)} />
          </HStack>
        </VStack>
      </VStack>
      <Dialog isOpen={deleteOpen} onOpenChange={setDeleteOpen} purpose="form" width={440}>
        <DialogHeader title="Delete your Harbor account?" subtitle="Your keys stop working right away and your report data is erased." onOpenChange={setDeleteOpen} />
        <form
          onSubmit={e => {
            e.preventDefault();
            void deleteAccount();
          }}>
          <VStack gap={3} padding={4}>
            {deleteError && <Banner status="error" title={deleteError} />}
            <TextInput label="Type your password to confirm" type="password" value={deletePw} onChange={setDeletePw} />
            <HStack gap={2} hAlign="end">
              <Button label="Cancel" variant="ghost" onClick={() => setDeleteOpen(false)} />
              <Button label="Delete my account" variant="primary" type="submit" />
            </HStack>
          </VStack>
        </form>
      </Dialog>
    </Card>
  );
}

export default function Dashboard({session}: {session: Session}) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [error, setError] = useState('');
  const me = session.me;

  const loadStats = useCallback(() => {
    api<Stats>('/v1/account/stats?days=14').then(setStats).catch(e => setError(errorText(e)));
  }, []);
  useEffect(() => {
    if (me) loadStats();
  }, [me, loadStats]);

  if (session.config.signup_mode === 'off') {
    window.location.replace('/quickstart');
    return null;
  }
  if (!me) {
    window.location.replace('/login');
    return null;
  }

  const cap = session.config.monthly_cap;
  const days: DayRow[] = (stats?.daily ?? []).map(d => ({...d, id: d.date})).reverse();
  const maxDay = Math.max(1, ...days.map(d => d.assessments));
  const dayColumns: TableColumn<DayRow & Record<string, unknown>>[] = [
    {key: 'date', header: 'Day (UTC)', width: pixel(130)},
    {
      key: 'assessments',
      header: 'Messages checked',
      width: proportional(1),
      renderCell: (d: DayRow) => (
        <VStack gap={1}>
          <ProgressBar value={d.assessments} max={maxDay} label={`${d.date} checks`} isLabelHidden />
          <Text type="supporting">{d.assessments.toLocaleString()}</Text>
        </VStack>
      ),
    },
    {key: 'referrals', header: 'Referrals', width: pixel(110)},
  ];

  return (
    <Layout
      height="auto"
      contentWidth={1100}
      content={
        <LayoutContent role="main" padding={6}>
          <VStack gap={6}>
            <HStack hAlign="between" vAlign="center" wrap="wrap" gap={2}>
              <VStack gap={1}>
                <Heading level={1} accessibilityLevel={1}>Dashboard</Heading>
                <Text type="supporting" color="secondary">Last 14 days, your account only</Text>
              </VStack>
              <Button
                label="Reload"
                variant="secondary"
                icon={<Icon icon={RefreshIcon} size="sm" />}
                onClick={() => {
                  loadStats();
                  session.reload();
                }}
              />
            </HStack>

            {session.config.signup_mode === 'invite' && (
              <Banner status="info" title="Harbor is in an invite-only beta" description="It is free, with no uptime promise. Keep your own fallback for crisis resources in case Harbor is unreachable." />
            )}
            {error && <Banner status="error" title={error} />}

            <Grid columns={{minWidth: 220, max: 4, repeat: 'fit'}} gap={4}>
              <MetricCard label="Messages checked" value={(stats?.total_assessments ?? 0).toLocaleString()} detail="Last 14 days" />
              <MetricCard label="Referrals issued" value={(stats?.referrals_issued ?? 0).toLocaleString()} detail="Crisis resources returned" />
              <MetricCard label="Average time" value={`${stats?.avg_latency_ms ?? 0} ms`} detail="Per check, inside Harbor" />
              <Card>
                <VStack gap={2}>
                  <Heading level={4} accessibilityLevel={3}>This month</Heading>
                  <Heading level={2} accessibilityLevel={4}>{me.monthly_used.toLocaleString()}</Heading>
                  <ProgressBar value={Math.min(me.monthly_used, cap)} max={cap} label="Monthly checks used" isLabelHidden />
                  <Text type="supporting" color="secondary">of {cap.toLocaleString()} free checks</Text>
                </VStack>
              </Card>
            </Grid>

            <KeysCard onChange={loadStats} />

            <Grid columns={{minWidth: 360, max: 2, repeat: 'fit'}} gap={4}>
              <Card>
                <VStack gap={4}>
                  <Heading level={3} accessibilityLevel={2}>By day</Heading>
                  {days.length ? (
                    <Table<DayRow & Record<string, unknown>> data={days} columns={dayColumns} idKey="id" density="compact" dividers="rows" hasHover />
                  ) : (
                    <Text type="body" color="secondary">No checks yet in the last 14 days.</Text>
                  )}
                </VStack>
              </Card>
              <ReportCard />
            </Grid>

            <AccountCard email={me.email} />
          </VStack>
        </LayoutContent>
      }
    />
  );
}
