import { createContext, useContext, useEffect, useRef, useState, useCallback } from "react";
import { toast } from "sonner";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";

const PrivacyModeContext = createContext(null);

const UNLOCK_DURATION_MS = 15 * 60 * 1000; // auto-relock after 15 minutes

export function PrivacyModeProvider({ children }) {
  const [isOtherHidden, setIsCashHidden] = useState(true);
  const [showPinModal, setShowPinModal] = useState(false);
  const relockTimer = useRef(null);

  const relock = useCallback(() => {
    setIsCashHidden(true);
    clearTimeout(relockTimer.current);
  }, []);

  useEffect(() => () => clearTimeout(relockTimer.current), []);

  // Cash amounts are for administrators and whoever holds view_cash through a permission set; the server keeps them
  // masked for anyone else whatever is asked (server.cash_masked), so the PIN dialog isn't offered to them.
  const auth = useAuth();
  const canUnlock = !!auth?.hasSpecial?.("view_cash");
  const requestUnlock = () => {
    if (!canUnlock) { toast.info("Cash amounts are for administrators and promoters only."); return; }
    setShowPinModal(true);
  };

  const unlockWithPin = async (pin) => {
    await api.post("/finance/verify-privacy-pin", { pin }); // throws on wrong/unset PIN — modal surfaces the error
    setIsCashHidden(false);
    setShowPinModal(false);
    clearTimeout(relockTimer.current);
    relockTimer.current = setTimeout(relock, UNLOCK_DURATION_MS);
  };

  return (
    <PrivacyModeContext.Provider value={{ isOtherHidden, canUnlock, requestUnlock, relock, showPinModal, setShowPinModal, unlockWithPin }}>
      {children}
    </PrivacyModeContext.Provider>
  );
}

export function usePrivacyMode() {
  return useContext(PrivacyModeContext) || {
    isOtherHidden: true, requestUnlock: () => {}, relock: () => {},
    showPinModal: false, setShowPinModal: () => {}, unlockWithPin: async () => {},
  };
}
