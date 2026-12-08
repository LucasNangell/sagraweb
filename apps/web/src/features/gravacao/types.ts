export interface PrintqPath {
  name: string | null;
  status: string | null;
  colour: string | null;
  started_at?: string | null;
  printed_at: string | null;
  hold: string | null;
  print: string | null;
}

export interface PrintqTicket {
  name: string | null;
  status: string | null;
  priority: string | null;
  template: string | null;
  media: string | null;
  machine: string | null;
  created_at: string | null;
  nr_os: string | null;
  ano: string | null;
  paths: PrintqPath[];
  started_at?: string | null;
  finished_at?: string | null;
  time_source?: string | null;
}

export interface PrintqSnapshot {
  tickets: PrintqTicket[];
  history: PrintqTicket[];
  meta: { read_at: string | null; error: string | null };
}

export interface GravacaoLogEntry {
  id: string;
  at: string;
  level: "info" | "warn" | "error";
  message: string;
}
