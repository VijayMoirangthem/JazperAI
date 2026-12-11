export type NotificationToggles = {
  approvals: boolean;
  mail: boolean;
  feature: boolean;
  alert: boolean;
};

export type KnownNotificationType = 'approval' | 'mail' | 'feature' | 'alert';

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : null;
}

export function notificationType(data: unknown): string | null {
  const value = asRecord(data)?.type;
  return typeof value === 'string' ? value : null;
}

export function isKnownNotificationType(type: string): type is KnownNotificationType {
  return type === 'approval' || type === 'mail' || type === 'feature' || type === 'alert';
}

export function isNotificationEnabled(type: string | null, toggles: NotificationToggles): boolean {
  if (!type || !isKnownNotificationType(type)) return true;
  if (type === 'approval') return toggles.approvals;
  return toggles[type];
}

/** What tapping a notification button means. Reject always works from the notification; Approve only for Tier 2 (Tier 3 needs the fingerprint prompt in the app). */
export type NotificationAction = { kind: 'respond'; id: string; tier: number; approve: boolean } | { kind: 'open' };

export function actionForResponse(actionIdentifier: string, data: unknown): NotificationAction {
  const rec = asRecord(data);
  const id = rec?.id;
  if (notificationType(data) !== 'approval' || typeof id !== 'string' || !id) return { kind: 'open' };
  const tier = typeof rec?.tier === 'number' ? rec.tier : 3;
  if (actionIdentifier === 'reject') return { kind: 'respond', id, tier, approve: false };
  if (actionIdentifier === 'approve' && tier < 3) return { kind: 'respond', id, tier, approve: true };
  return { kind: 'open' };
}

export function routeForNotification(data: unknown): string {
  const type = notificationType(data);
  if (type === 'approval') return '/approvals';
  if (type === 'digest') return '/digest';
  if (type === 'standing_rule') return '/standing-rules';

  const slug = asRecord(data)?.slug;
  if (
    (type === 'mail' || type === 'feature' || type === 'alert') &&
    typeof slug === 'string' &&
    slug.length > 0
  ) {
    return `/chat/${encodeURIComponent(slug)}`;
  }

  return '/chats';
}
