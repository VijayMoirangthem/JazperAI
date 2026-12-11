import React, { useCallback, useEffect, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { ScreenHeader } from '@/components/ui/ScreenHeader';
import { Button, Divider, Screen, Spinner, Text } from '@/components/ui';
import { getSession } from '@/api/session';
import type { BoundaryReport } from '@/api/types';
import { boundarySummary, sortFlows, statusLabel, toneOf } from '@/utils/boundaries';
import { theme } from '@/theme/tokens';

const TONE: Record<string, string> = {
  warn: theme.colors.danger,
  notice: '#d99a2b',
  ok: theme.colors.success,
  muted: theme.colors.muted,
};

export default function DataBoundariesScreen() {
  const [data, setData] = useState<BoundaryReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const session = getSession();
    if (!session) return;
    setLoading(true);
    try {
      setData(await session.client.getDataBoundaries(session.creds));
      setError(null);
    } catch {
      setError("Can't reach your PC right now. Check that it is on and Tailscale is connected.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <Screen>
      <View style={styles.header}>
        <ScreenHeader title="Where your data goes" />
      </View>
      {loading && !data ? (
        <View style={styles.center}>
          <Spinner />
        </View>
      ) : (
        <ScrollView
          contentContainerStyle={styles.body}
          refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void load()} tintColor={theme.colors.muted} />}
        >
          {error ? (
            <View style={styles.banner}>
              <Text style={styles.bannerText}>{error}</Text>
              <Button title="Try again" onPress={() => void load()} />
            </View>
          ) : null}
          {data ? (
            <>
              <Text style={styles.summary}>{boundarySummary(data)}</Text>
              <Text variant="muted">Built from this PC's real settings. It shows names and counts only, never keys or your content.</Text>
              {sortFlows(data.flows).map((f) => (
                <View key={f.id} accessibilityLabel={`${f.name}: ${statusLabel(f)}`}>
                  <View style={styles.row}>
                    <View style={[styles.dot, { backgroundColor: TONE[toneOf(f)] }]} />
                    <View style={styles.rowText}>
                      <View style={styles.top}>
                        <Text style={styles.title}>{f.name}</Text>
                        <Text variant="muted">{statusLabel(f)}</Text>
                      </View>
                      <Text variant="muted">To: {f.destination}</Text>
                      <Text>{f.data}</Text>
                      {f.detail ? <Text variant="muted">{f.detail}</Text> : null}
                      {f.status !== 'off' ? <Text variant="muted">To stop it: {f.how_to_disable}</Text> : null}
                    </View>
                  </View>
                  <Divider />
                </View>
              ))}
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
  banner: { padding: 14, borderRadius: 14, backgroundColor: theme.colors.surface, gap: 10 },
  bannerText: { color: theme.colors.danger },
  summary: { fontSize: theme.fontSizes.lg, fontWeight: '600' },
  row: { flexDirection: 'row', gap: 12, paddingVertical: 12 },
  rowText: { flex: 1, gap: 3 },
  top: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
  title: { fontWeight: '600', flexShrink: 1 },
  dot: { width: 10, height: 10, borderRadius: 5, marginTop: 6 },
});
