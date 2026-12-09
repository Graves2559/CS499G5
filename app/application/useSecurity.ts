import { useEffect, useState } from "react";
import type { IdentityOptions, SecurityGateway } from "./ports";

// Account-level security: security questions, phone verification, account holds, and resetting the
// symmetric key (RQ5/RQ6/RQ9/RQ12) -- as opposed to useFiles' per-file encryption. Components call these
// actions and never touch the network.
export function useSecurity(gateway: SecurityGateway, signedIn: boolean) {
  const [hasSecurityQuestions, setHasSecurityQuestions] = useState<boolean | null>(null);
  const [questionTexts, setQuestionTexts] = useState<string[]>([]);
  const [identity, setIdentity] = useState<IdentityOptions | null>(null);

  async function refresh() {
    try {
      const [status, options] = await Promise.all([gateway.securityQuestions(), gateway.identityOptions()]);
      setHasSecurityQuestions(status.hasSecurityQuestions);
      setQuestionTexts(status.questions);
      setIdentity(options);
    } catch { /* leave the previous (or initial null) state on failure */ }
  }

  useEffect(() => {
    if (!signedIn) { setHasSecurityQuestions(null); setQuestionTexts([]); setIdentity(null); return; }
    let cancelled = false;
    (async () => { if (!cancelled) await refresh(); })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [gateway, signedIn]);

  return {
    hasSecurityQuestions,
    questionTexts,
    identity,
    refresh,

    async setupSecurityQuestions(questions: Record<string, string>) {
      await gateway.setupSecurityQuestions(questions);
      await refresh();
    },

    async requestPhoneVerification(phoneNumber: string) {
      await gateway.requestPhoneVerification(phoneNumber);
    },

    async verifyPhoneNumber(code: string) {
      await gateway.verifyPhoneNumber(code);
      await refresh();
    },

    async requestPhoneIdentityCode() {
      await gateway.requestPhoneIdentityCode();
    },

    async resetSecurityQuestions(confirmationCode: string, newQuestions: Record<string, string>,
                                 securityAnswers?: Record<string, string>, phoneCode?: string) {
      await gateway.resetSecurityQuestions(confirmationCode, newQuestions, securityAnswers, phoneCode);
      await refresh();
    },

    async requestKeyResetConfirmation() {
      await gateway.requestKeyResetConfirmation();
    },

    async resetSymmetricKey(confirmationCode: string, newPassphrase: string,
                            securityAnswers?: Record<string, string>, phoneCode?: string) {
      return gateway.resetSymmetricKey(confirmationCode, newPassphrase, securityAnswers, phoneCode);
    },

    // Cases 1 and 2 of the key reset: every encrypted file is rotated onto the new key.
    async resetKeyWithCurrentKey(confirmationCode: string, currentKey: string, newKey: string) {
      return gateway.resetKeyWithCurrentKey(confirmationCode, currentKey, newKey);
    },

    async resetKeyWithRecoveryCode(confirmationCode: string, recoveryCode: string, newKey: string) {
      return gateway.resetKeyWithRecoveryCode(confirmationCode, recoveryCode, newKey);
    },

    async placeAccountOnHold() {
      await gateway.placeAccountOnHold();
      await refresh();
    },

    async liftAccountHold(confirmationCode: string, securityAnswers?: Record<string, string>, phoneCode?: string) {
      await gateway.liftAccountHold(confirmationCode, securityAnswers, phoneCode);
      await refresh();
    },
  };
}

export type Security = ReturnType<typeof useSecurity>;
