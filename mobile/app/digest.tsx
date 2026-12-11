import React, { useCallback, useEffect, useState } from 'react';
import { RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { ScreenHeader } from '@/components/ui/ScreenHeader';
import { Button, Chip, Divider, Screen, Spinner, Switch, Text } from '@/components/ui';
import { useToast } from '@/components/ui/kit';
import { getSession } from '@/api/session';
import type { DigestResponse, DigestSettings } from '@/api/types';
import { useSpeech } from '@/store/speech';
import { LANGUAGES, asSpokenMessage, kindLabel, stepTime, whenText } from '@/utils/digest';
import { theme } from '@/theme/tokens';

export default function DigestScreen() {
  const toast = useToast((s) => s.show);
  const speak = useSpeech((s) => s.speak);
  const stopSpeaking = useSpeech((s) => s.stop);
  const speakingId = useSpeech((s) => s.messageId);
  const [data, setData] = useState<DigestResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const session = getSession();
    if (!session) return;
    setLoading(true);
    try {
      const d = await session.client.getDigest(session.creds);
      setData(d);
      setError(null);
      if (d.latest && !d.latest.read_at) void session.client.markDigestRead(d.latest.id, session.creds).catch(() => undefined);
    } catch {
      setError("Can't reach your PC right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => void stopSpeaking();
  }, [load, stopSpeaking]);

  const save = async (patch: Partial<DigestSettings>) => {
    const session = getSession();
    if (!session || !data) return;
    setData({ ...data, settings: { ...data.settings, ...patch } });
    try {
      const saved = await session.client.saveDigestSettings(patch, session.creds);
      setData((cur) => (cur ? { ...cur, settings: saved } : cur));
    } catch {
      toast('Could not save that. Try again.');
      void load();
    }
  };

  const sendNow = async () => {
    const session = getSession();
    if (!session) return;
    setBusy(true);
    try {
      const hour = new Date().getHours();
      await session.client.sendDigestNow(hour >= 15 ? 'evening' : 'morning', session.creds);
      await load();
    } catch {
      toast('Could not prepare it. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const latest = data?.latest ?? null;
  const playing = latest !== null && speakingId === -latest.id;

  return (
    <Screen>
      <View style={styles.header}>
        <ScreenHeader title="Daily briefing" />
      </View>
      {loading && !data ? (
        <View style={styles.center}>
          <Spinner />
        </View>
      ) : (
        <ScrollView contentContainerStyle={styles.body} refreshControl={<RefreshControl refreshing={loading} onRefresh={() => void load()} tintColor={theme.colors.muted} />}>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          {latest ? (
            <View style={styles.card}>
              <Text variant="muted">
                {kindLabel(latest.kind)} · {whenText(latest.created_at)}
              </Text>
              <Text style={styles.digestText}>{latest.text}</Text>
              <View style={styles.actions}>
                <Button title={playing ? 'Stop' : 'Listen'} variant="secondary" onPress={() => (playing ? void stopSpeaking() : void speak(asSpokenMessage(latest)))} />
                <Button title="Prepare a new one" variant="secondary" loading={busy} onPress={() => void sendNow()} />
              </View>
            </View>
          ) : (
            <View style={styles.card}>
              <Text style={styles.digestText}>No briefing yet.</Text>
              <Button title="Prepare one now" loading={busy} onPress={() => void sendNow()} />
            </View>
          )}

          {data ? (
            <>
              <Text style={styles.section}>Schedule</Text>
              <View style={styles.row}>
                <View style={styles.rowText}>
                  <Text style={styles.title}>Morning</Text>
                  <Text variant="muted">{data.settings.morning_time}</Text>
                </View>
                <Button title="−30" variant="secondary" onPress={() => void save({ morning_time: stepTime(data.settings.morning_time, -30) })} />
                <Button title="+30" variant="secondary" onPress={() => void save({ morning_time: stepTime(data.settings.morning_time, 30) })} />
                <Switch value={data.settings.morning_enabled} onValueChange={(v) => void save({ morning_enabled: v })} accessibilityLabel="Morning briefing" />
              </View>
              <Divider />
              <View style={styles.row}>
                <View style={styles.rowText}>
                  <Text style={styles.title}>Evening</Text>
                  <Text variant="muted">{data.settings.evening_time}</Text>
                </View>
                <Button title="−30" variant="secondary" onPress={() => void save({ evening_time: stepTime(data.settings.evening_time, -30) })} />
                <Button title="+30" variant="secondary" onPress={() => void save({ evening_time: stepTime(data.settings.evening_time, 30) })} />
                <Switch value={data.settings.evening_enabled} onValueChange={(v) => void save({ evening_enabled: v })} accessibilityLabel="Evening wrap-up" />
              </View>
              <Divider />
              <Text style={styles.section}>Language</Text>
              <View style={styles.chips}>
                {LANGUAGES.map((l) => (
                  <Chip key={l.id} onPress={() => void save({ language: l.id })} style={data.settings.language === l.id ? styles.chipOn : undefined}>
                    {l.label}
                  </Chip>
                ))}
              </View>
              <Text variant="muted">Times are your PC's local time. Your PC must be on to prepare it; if it was asleep, it is prepared when it wakes (within 30 minutes).</Text>

              {data.history.length > 1 ? <Text style={styles.section}>Earlier</Text> : null}
              {data.history.slice(1, 6).map((h) => (
                <View key={h.id} style={styles.hist}>
                  <Text variant="muted">
                    {kindLabel(h.kind)} · {whenText(h.created_at)}
                  </Text>
                  <Text numberOfLines={2}>{h.preview}</Text>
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
  error: { color: theme.colors.danger },
  card: { padding: 14, borderRadius: 14, backgroundColor: theme.colors.surface, gap: 10 },
  digestText: { fontSize: theme.fontSizes.base, lineHeight: 22 },
  actions: { flexDirection: 'row', gap: 12 },
  section: { fontSize: theme.fontSizes.lg, fontWeight: '600', marginTop: 12 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 8 },
  rowText: { flex: 1, gap: 2 },
  title: { fontWeight: '600' },
  chips: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  chipOn: { backgroundColor: theme.colors.accent },
  hist: { paddingVertical: 8, gap: 2 },
});
