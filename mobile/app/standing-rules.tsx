import React, { useCallback, useEffect, useState } from 'react';
import { Alert, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { ScreenHeader } from '@/components/ui/ScreenHeader';
import { Button, Divider, Screen, Spinner, Text } from '@/components/ui';
import { useToast } from '@/components/ui/kit';
import { getSession } from '@/api/session';
import type { StandingRule } from '@/api/types';
import { expiryText, usageText } from '@/utils/rules';
import { theme } from '@/theme/tokens';

export default function StandingRulesScreen() {
  const toast = useToast((s) => s.show);
  const [rules, setRules] = useState<StandingRule[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    const session = getSession();
    if (!session) return;
    setLoading(true);
    try {
      setRules((await session.client.getStandingRules(session.creds)).rules);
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

  const revoke = (r: StandingRule) => {
    Alert.alert('Stop this rule?', `Jasper will ask you again before ${r.description.toLowerCase()}.`, [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Stop it',
        style: 'destructive',
        onPress: async () => {
          const session = getSession();
          if (!session) return;
          setBusy(r.id);
          try {
            await session.client.revokeStandingRule(r.id, session.creds);
            toast('Rule stopped');
            await load();
          } catch {
            toast('Could not stop it. Try again.');
          } finally {
            setBusy(null);
          }
        },
      },
    ]);
  };

  return (
    <Screen>
      <View style={styles.header}>
        <ScreenHeader title="Standing rules" />
      </View>
      {loading && !rules ? (
        <View style={styles.center}>
          <Spinner />
        </View>
      ) : (
        <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void load()} tintColor={theme.colors.muted} />}>
          <Text variant="muted">
            Rules you allowed from an approval. Each covers one exact address, runs out on its own, has a daily limit, and never applies after Jasper has read an email or web page. You can stop any rule here instantly.
          </Text>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {rules && rules.length === 0 ? <Text style={styles.empty}>No standing rules. Jasper asks every time.</Text> : null}
          {(rules ?? []).map((r) => (
            <View key={r.id}>
              <View style={styles.row}>
                <View style={styles.rowText}>
                  <Text style={styles.title}>{r.description}</Text>
                  <Text variant="muted">{expiryText(r.expires_at)}</Text>
                  <Text variant="muted">{usageText(r)}</Text>
                </View>
                <Button title="Stop" variant="secondary" onPress={() => revoke(r)} loading={busy === r.id} accessibilityLabel={`Stop rule ${r.description}`} />
              </View>
              <Divider />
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
  body: { padding: 16, paddingBottom: 48, gap: 12 },
  error: { color: theme.colors.danger },
  empty: { fontSize: theme.fontSizes.lg, fontWeight: '600', marginTop: 8 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12 },
  rowText: { flex: 1, gap: 2 },
  title: { fontWeight: '600' },
});
