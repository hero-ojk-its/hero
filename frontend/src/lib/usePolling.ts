import { useState, useEffect, useRef, useCallback } from 'react';

export interface UsePollingOptions<T> {
  /** Fungsi pemanggilan API yang menerima AbortSignal */
  fn: (signal: AbortSignal) => Promise<T>;
  /** Predikat penentu apakah data telah mencapai status terminal (selesai, gagal, dibatalkan) */
  isTerminal: (data: T) => boolean;
  /** Interval polling dalam milidetik (default: 2000 ms) */
  interval?: number;
  /** Batas durasi maksimum polling dalam milidetik (default: tanpa batas — proses tetap dipantau sampai selesai) */
  maxDuration?: number;
  /** Apakah polling sedang aktif (default: true) */
  enabled?: boolean;
  /** Key sesi/entitas agar polling di-reset bersih & tidak membocorkan cache lama saat berganti target */
  resetKey?: string | number | null;
  /** Callback saat data mencapai status terminal */
  onSuccess?: (data: T) => void;
  /** Callback saat polling gagal mencapai terminal atau galat fatal */
  onError?: (error: Error) => void;
  /** Batas galat beruntun sebelum menampilkan ErrorState (default: 3) */
  maxConsecutiveErrors?: number;
}

export interface UsePollingResult<T> {
  data: T | null;
  isLoading: boolean;
  isPolling: boolean;
  isTerminal: boolean;
  error: Error | null;
  consecutiveErrors: number;
  retry: () => void;
  stop: () => void;
}

export function usePolling<T>({
  fn,
  isTerminal,
  interval = 2000,
  maxDuration = Number.POSITIVE_INFINITY,
  enabled = true,
  resetKey,
  onSuccess,
  onError,
  maxConsecutiveErrors = 3,
}: UsePollingOptions<T>): UsePollingResult<T> {
  const [polledEntry, setPolledEntry] = useState<{
    key: string | number | null | undefined;
    value: T;
  } | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(enabled);
  const [isPolling, setIsPolling] = useState<boolean>(enabled);
  const [terminalState, setTerminalState] = useState<{
    key: string | number | null | undefined;
    done: boolean;
  }>({ key: undefined, done: false });
  const [errorEntry, setErrorEntry] = useState<{
    key: string | number | null | undefined;
    value: Error;
  } | null>(null);
  const [consecutiveErrors, setConsecutiveErrors] = useState<number>(0);

  const abortControllerRef = useRef<AbortController | null>(null);
  const timerIdRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const startTimeRef = useRef<number>(0);
  const consecutiveErrorsRef = useRef<number>(0);
  const isStoppedRef = useRef<boolean>(!enabled);

  // Keep latest function callbacks and resetKey in refs to avoid stale captures
  const fnRef = useRef(fn);
  const isTerminalRef = useRef(isTerminal);
  const onSuccessRef = useRef(onSuccess);
  const onErrorRef = useRef(onError);
  const resetKeyRef = useRef(resetKey);

  useEffect(() => {
    fnRef.current = fn;
    isTerminalRef.current = isTerminal;
    onSuccessRef.current = onSuccess;
    onErrorRef.current = onError;
    resetKeyRef.current = resetKey;
  });

  const cleanup = useCallback(() => {
    if (timerIdRef.current) {
      clearTimeout(timerIdRef.current);
      timerIdRef.current = null;
    }
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    isStoppedRef.current = true;
    cleanup();
    setIsPolling(false);
    setIsLoading(false);
  }, [cleanup]);

  const executePollRef = useRef<() => Promise<void>>(async () => {});

  const executePoll = useCallback(async () => {
    if (isStoppedRef.current) return;

    const activeKey = resetKeyRef.current;

    if (startTimeRef.current === 0) {
      startTimeRef.current = Date.now();
    }

    // Cek batas waktu maksimum
    if (Date.now() - startTimeRef.current > maxDuration) {
      const timeoutErr = new Error(`Proses pemindaian melebihi batas waktu maksimum (${Math.round(maxDuration / 1000)} detik).`);
      setErrorEntry({ key: activeKey, value: timeoutErr });
      setIsPolling(false);
      setIsLoading(false);
      onErrorRef.current?.(timeoutErr);
      return;
    }

    // Buat controller baru per pemanggilan
    cleanup();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const result = await fnRef.current(controller.signal);
      if (isStoppedRef.current || activeKey !== resetKeyRef.current) return;

      setPolledEntry({ key: activeKey, value: result });
      setErrorEntry(null);
      consecutiveErrorsRef.current = 0;
      setConsecutiveErrors(0);
      setIsLoading(false);

      if (isTerminalRef.current(result)) {
        setTerminalState({ key: activeKey, done: true });
        setIsPolling(false);
        onSuccessRef.current?.(result);
        return;
      }

      // Jadwalkan polling berikutnya lewat ref untuk menghindari capture saat inisialisasi
      timerIdRef.current = setTimeout(() => {
        void executePollRef.current();
      }, interval);
    } catch (err: unknown) {
      if (isStoppedRef.current || activeKey !== resetKeyRef.current) return;
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      if (err instanceof Error && err.name === 'AbortError') {
        return;
      }

      consecutiveErrorsRef.current += 1;
      const count = consecutiveErrorsRef.current;
      setConsecutiveErrors(count);

      if (count >= maxConsecutiveErrors) {
        const errorObj = err instanceof Error ? err : new Error(String(err));
        setErrorEntry({ key: activeKey, value: errorObj });
        setIsPolling(false);
        setIsLoading(false);
        onErrorRef.current?.(errorObj);
      } else {
        // Jeda bertahap (stepped backoff)
        const delay = Math.min(interval * Math.pow(1.5, count), 10000);
        timerIdRef.current = setTimeout(() => {
          void executePollRef.current();
        }, delay);
      }
    }
  }, [cleanup, interval, maxDuration, maxConsecutiveErrors]);

  useEffect(() => {
    executePollRef.current = executePoll;
  });

  const retry = useCallback(() => {
    isStoppedRef.current = false;
    consecutiveErrorsRef.current = 0;
    setConsecutiveErrors(0);
    setErrorEntry(null);
    setIsLoading(true);
    setIsPolling(true);
    setTerminalState({ key: resetKeyRef.current, done: false });
    startTimeRef.current = Date.now();
    void executePoll();
  }, [executePoll]);

  useEffect(() => {
    if (enabled) {
      isStoppedRef.current = false;
      consecutiveErrorsRef.current = 0;
      startTimeRef.current = Date.now();
      void Promise.resolve().then(() => {
        if (!isStoppedRef.current) {
          setConsecutiveErrors(0);
          setIsLoading(true);
          setIsPolling(true);
        }
      });
      void executePoll();
    } else {
      isStoppedRef.current = true;
      cleanup();
      void Promise.resolve().then(() => {
        setIsPolling(false);
        setIsLoading(false);
      });
    }

    return () => {
      cleanup();
    };
  }, [enabled, executePoll, cleanup, resetKey]);

  const data = polledEntry && polledEntry.key === resetKey ? polledEntry.value : null;
  const error = errorEntry && errorEntry.key === resetKey ? errorEntry.value : null;
  const isTerminalState = terminalState.done && terminalState.key === resetKey;

  return {
    data,
    isLoading,
    isPolling,
    isTerminal: isTerminalState,
    error,
    consecutiveErrors,
    retry,
    stop,
  };
}
