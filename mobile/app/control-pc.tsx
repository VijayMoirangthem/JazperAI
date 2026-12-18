import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, RefreshControl, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { ScreenHeader } from '@/components/ui/ScreenHeader';
import { Button, Divider, Screen, Spinner, Text } from '@/components/ui';
import { useToast } from '@/components/ui/kit';
import { getSession } from '@/api/session';
import { HttpError } from '@/api/client';
import type { HandsStatus } from '@/api/types';
import { canStart, handsSummary, isActive, runLine } from '@/utils/handsStatus';
import { theme } from '@/theme/tokens';

export default function ControlPcScreen() {
  const toast = useToast((s) => s.show);
  const [status, setStatus] = useState<HandsStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [task, setTask] = useState('');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    const session = getSession();
    if (!session) return;
    try {
      const s = await session.client.getHands(session.creds);
      setStatus(s);
      setError(null);
      return s;
    } catch {
      setError("Can't reach your PC right now.");
    } finally {
      setLoading(false);
    }
  }, []);

  // While a task is waiting or running, look again every 1.5 s so the screen follows it; otherwise stay quiet.
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      const s = await load();
      if (alive) timer.current = setTimeout(() => void tick(), isActive(s ?? null) ? 1500 : 8000);
    };
    void tick();
    return () => {
      alive = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load]);

  const start = async () => {
    const session = getSession();
    if (!session || !canStart(status, task)) return;
    setBusy(true);
    try {
      await session.client.startHands(task.trim(), session.creds);
      toast('Asked. Approve it in the Approvals tab.');
      setTask('');
      await load();
    } catch (e) {
      toast(e instanceof HttpError && e.detail ? e.detail : 'That did not work. Try again.');
    } finally {
      setBusy(false);
    }
  };

  // Stop is never disabled while anything is waiting or running, and needs no confirmation: it is the safe direction.
  const stop = async () => {
    const session = getSession();
    if (!session) return;
    try {
      await session.client.stopHands(session.creds);
      toast('Stopped');
    } catch {
      Alert.alert('Could not reach your PC', 'Press Esc twice on the PC keyboard to stop it there.');
    }
    await load();
  };

  const active = isActive(status);
  const run = status?.run ?? status?.last ?? null;

  return (
    <Screen>
      <View style={styles.header}>
        <ScreenHeader title="Control my PC" />
      </View>
      {loading && !status ? (
        <View style={styles.center}>
          <Spinner />
        </View>
      ) : (
        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={false} onRefresh={() => void load()} tintColor={theme.colors.muted} />}>
          <Text variant="muted">
            Jasper can look at your PC screen and use the mouse and keyboard to do a task you ask for. It always asks you first, never touches password or banking windows, and stops at once on Stop or when you press Esc twice on the PC.
          </Text>
          {error ? <Text style={styles.error}>{error}</Text> : null}
          <Text style={styles.title}>{handsSummary(status)}</Text>

          {active ? (
            <Button title="STOP" onPress={() => void stop()} accessibilityLabel="Stop computer control now" />
          ) : null}

          {status && !active ? (
            <>
              <TextInput
                style={styles.input}
                value={task}
                onChangeText={setTask}
                placeholder="What should Jasper do on your PC?"
                placeholderTextColor={theme.colors.muted}
                multiline
                maxLength={1000}
                editable={status.ready_to_start && !busy}
                accessibilityLabel="Task for your PC"
              />
              <Button title="Ask to start" onPress={() => void start()} disabled={busy || !canStart(status, task)} />
            </>
          ) : null}

          {run ? (
            <>
              <Divider />
              <Text style={styles.title}>{run.task}</Text>
              <Text variant="muted">{runLine(run)}</Text>
              {(run.events ?? []).slice(-12).map((e, i) => (
                <Text key={`${e.t}-${i}`} variant="muted">
                  {e.text}
                </Text>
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
  title: { fontWeight: '600' },
  input: { borderWidth: 1, borderColor: theme.colors.border, borderRadius: 8, padding: 12, minHeight: 80, color: theme.colors.text, textAlignVertical: 'top' },
});
