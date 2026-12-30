import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { runEventsUrl } from "../services/api";
import type { AuditEvent } from "../types/api";

const STREAM_EVENTS = [
  "stage_started",
  "stage_completed",
  "stage_failed",
  "run_completed",
] as const;

type ConnectionState = "connecting" | "live" | "reconnecting" | "closed";

interface RunStreamState {
  events: AuditEvent[];
  connection: ConnectionState;
}

function isTerminalEvent(event: AuditEvent): boolean {
  return event.event_type === "run_completed" || event.event_type === "stage_failed";
}

export function useRunStream(runId: number | null, enabled = true): RunStreamState {
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [connection, setConnection] = useState<ConnectionState>("connecting");

  useEffect(() => {
    if (!runId || !enabled) {
      setConnection("closed");
      return;
    }
    if (typeof EventSource === "undefined") {
      setConnection("closed");
      return;
    }

    setEvents([]);
    setConnection("connecting");
    const source = new EventSource(runEventsUrl(runId), { withCredentials: false });
    const seen = new Set<number>();
    let closed = false;

    const handleEvent = (raw: Event) => {
      const message = raw as MessageEvent<string>;
      let event: AuditEvent;
      try {
        event = JSON.parse(message.data) as AuditEvent;
      } catch {
        return;
      }
      if (seen.has(event.id)) return;
      seen.add(event.id);
      setEvents((previous) =>
        [...previous.filter((item) => item.id !== event.id), event].sort((a, b) => a.id - b.id),
      );
      void queryClient.invalidateQueries({ queryKey: ["run", runId] });
      void queryClient.invalidateQueries({ queryKey: ["invoice"] });
      if (isTerminalEvent(event)) {
        closed = true;
        setConnection("closed");
        source.close();
        void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
        void queryClient.invalidateQueries({ queryKey: ["invoices"] });
        void queryClient.invalidateQueries({ queryKey: ["review-queue"] });
      }
    };

    source.onopen = () => {
      if (!closed) setConnection("live");
    };
    source.onerror = () => {
      if (!closed) setConnection("reconnecting");
    };
    for (const type of STREAM_EVENTS) {
      source.addEventListener(type, handleEvent);
    }

    return () => {
      closed = true;
      for (const type of STREAM_EVENTS) {
        source.removeEventListener(type, handleEvent);
      }
      source.close();
    };
  }, [enabled, queryClient, runId]);

  return useMemo(() => ({ events, connection }), [connection, events]);
}
