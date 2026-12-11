import React, { useCallback, useEffect, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { ScreenHeader } from '@/components/ui/ScreenHeader';
import { Button, Divider, Screen, Spinner, Text } from '@/components/ui';
import { useToast } from '@/components/ui/kit';
import { getSession } from '@/api/session';
import type { OperatorItem } from '@/api/types';
import { canPause, canResume, operatorStatus } from '@/utils/operators';
import { theme } from '@/theme/tokens';

export default function OperatorsScreen() {
  const toast = useToast((s) => s.show);
  const [items, setItems] = useState<OperatorItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    const session = getSession();
    if (!session) return;
    setLoading(true);
    try {
      setItems((await session.client.getOperators(session.creds)).operators);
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

  const act = async (id: string, action: 'pause' | 'resume' | 'run') => {
    const session = getSession();
    if (!session) return;
    setBusy(id);
    try {
      await session.client.operatorAction(id, action, session.creds);
      if (action === 'run') toast('Ran it');
      await load();
    } catch {
      toast('That did not work. Try again.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <Screen>
      <View style={styles.header}>
        <ScreenHeader title="Scheduled helpers" />
      </View>
      {loading && !items ? (
        <View style={styles.center}>
          <Spinner />
        </View>
      ) : (
        <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void load()} tintColor={theme.colors.muted} />}>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {items && items.length === 0 ? <Text variant="muted">No helpers defined. They live as small files in config/operators on your PC.</Text> : null}
          {(items ?? []).map((o, i) => (
            <View key={o.id}>
              {i > 0 ? <Divider /> : null}
              <View style={styles.row}>
                <Text style={styles.title}>{o.name}</Text>
                {o.schedule ? <Text variant="muted">{o.schedule}</Text> : null}
                <Text variant="muted">{operatorStatus(o)}</Text>
                {!o.error ? (
                  <View style={styles.actions}>
                    {canPause(o) ? <Button title="Pause" variant="secondary" loading={busy === o.id} onPress={() => void act(o.id, 'pause')} /> : null}
                    {canResume(o) ? <Button title="Resume" variant="secondary" loading={busy === o.id} onPress={() => void act(o.id, 'resume')} /> : null}
                    {o.enabled ? <Button title="Run now" variant="secondary" loading={busy === o.id} onPress={() => void act(o.id, 'run')} /> : null}
                  </View>
                ) : null}
              </View>
            </View>
          ))}
        </ScrollView>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { paddingHorizontal: 16, paddingTop: 8 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  body: { padding: 16, paddingBottom: 48, gap: 8 },
  error: { color: theme.colors.danger },
  row: { paddingVertical: 12, gap: 4 },
  title: { fontWeight: '600' },
  actions: { flexDirection: 'row', gap: 12, marginTop: 8 },
});
