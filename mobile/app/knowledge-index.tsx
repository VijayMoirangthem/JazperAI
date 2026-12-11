import React, { useCallback, useEffect, useState } from 'react';
import { Alert, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { ScreenHeader } from '@/components/ui/ScreenHeader';
import { Button, Divider, Screen, Spinner, Switch, Text } from '@/components/ui';
import { useToast } from '@/components/ui/kit';
import { getSession } from '@/api/session';
import type { IndexStatus } from '@/api/types';
import { indexSummary, sourceLine } from '@/utils/indexStatus';
import { theme } from '@/theme/tokens';

export default function KnowledgeIndexScreen() {
  const toast = useToast((s) => s.show);
  const [status, setStatus] = useState<IndexStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const session = getSession();
    if (!session) return;
    setLoading(true);
    try {
      setStatus(await session.client.getIndexStatus(session.creds));
      setError(null);
    } catch {
      setError("Can't reach your PC right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (fn: (s: NonNullable<ReturnType<typeof getSession>>) => Promise<unknown>, done: string) => {
    const session = getSession();
    if (!session) return;
    setBusy(true);
    try {
      await fn(session);
      toast(done);
      await load();
    } catch {
      toast('That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const toggle = (on: boolean) =>
    void act((s) => s.client.setIndexEnabled(on, s.creds), on ? 'Index on. The first copy starts within 10 minutes.' : 'Index off');

  const wipe = () =>
    Alert.alert('Delete the copy on your PC?', 'Your mail and files in Google are not touched. Jasper goes back to asking Google directly until you rebuild the copy.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Delete my copy', style: 'destructive', onPress: () => void act((s) => s.client.wipeIndex(s.creds), 'Copy deleted') },
    ]);

  return (
    <Screen>
      <View style={styles.header}>
        <ScreenHeader title="Mail & Drive index" />
      </View>
      {loading && !status ? (
        <View style={styles.center}>
          <Spinner />
        </View>
      ) : (
        <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void load()} tintColor={theme.colors.muted} />}>
          <Text variant="muted">
            A private searchable copy of your mail, Drive documents and calendar, kept on this PC only. It makes questions like "what did Kunal say about the offer" answer instantly, even if Google is slow.
          </Text>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {status ? (
            <>
              <View style={styles.row}>
                <View style={styles.rowText}>
                  <Text style={styles.title}>Keep a local copy</Text>
                  <Text variant="muted">{indexSummary(status)}</Text>
                </View>
                <Switch value={status.enabled} onValueChange={toggle} disabled={busy} accessibilityLabel="Keep a local copy of mail and Drive" />
              </View>
              <Divider />
              {Object.entries(status.sources).map(([name, src]) => (
                <Text key={name} variant="muted">
                  {sourceLine(name, src)}
                </Text>
              ))}
              <Text variant="muted">Keeps mail for {status.retention_days} days. Promotions, spam and trash are left out.</Text>
              <Text variant="muted">Not encrypted by Jazper: it relies on your PC's disk encryption (BitLocker).</Text>
              <View style={styles.actions}>
                <Button title="Update now" variant="secondary" onPress={() => void act((s) => s.client.syncIndexNow(s.creds), 'Update started')} disabled={busy || !status.enabled} />
                <Button title="Delete my copy" variant="secondary" onPress={wipe} disabled={busy} />
              </View>
            </>
          ) : null}
        </ScrollView>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { paddingHorizontal: 16, paddingTop: 8 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  body: { padding: 16, paddingBottom: 48, gap: 12 },
  error: { color: theme.colors.danger },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12 },
  rowText: { flex: 1, gap: 2 },
  title: { fontWeight: '600' },
  actions: { flexDirection: 'row', gap: 12, marginTop: 8 },
});
