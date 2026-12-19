import { ApprovalRequest, RespondRequest, RespondResponse } from '@/api/types';
import { needsBiometricConfirmation } from '@/utils/approvals';

export type RespondOutcome = 'approved' | 'denied' | 'cancelled' | 'no-biometrics';

export interface RespondDeps {
  hasBiometrics: () => Promise<boolean>;
  authenticate: () => Promise<boolean>;
  getDeviceSecret: () => Promise<string | null>;
  send: (body: RespondRequest) => Promise<RespondResponse>;
}

export async function respondToApproval(
  request: ApprovalRequest,
  approve: boolean,
  deps: RespondDeps,
  allowRule = false
): Promise<RespondOutcome> {
  if (!approve) {
    await deps.send({ approve: false });
    return 'denied';
  }

  if (needsBiometricConfirmation(request.tier, approve)) {
    // A phone with no fingerprint/face/lock set up has nothing to scan: the device secret (this paired phone) is the confirmation.
    if (await deps.hasBiometrics()) {
      const authenticated = await deps.authenticate();
      if (!authenticated) {
        return 'cancelled';
      }
    }
    const confirm = await deps.getDeviceSecret();
    if (!confirm) {
      throw new Error('The device secret is missing. Pair this phone again.');
    }
    await deps.send(allowRule && request.rule_offer ? { approve: true, confirm, allow_rule: true } : { approve: true, confirm });
    return 'approved';
  }

  await deps.send({ approve: true });
  return 'approved';
}
