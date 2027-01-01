/** A field of a record that was filled in from a document. It is locked while the record still shows what the document showed. */
export interface DocumentReadingRow {
  field: string;
  document_type: string;
  read_by: string;
  read_at: string;
  corrected_by: string;
  corrected_at: string | null;
  correction_reason: string;
  is_locked: boolean;
}

export interface ConsentDecision {
  id: string;
  action: "given" | "withdrawn";
  recorded_by: string;
  created_at: string;
}

export interface DocumentReadingState {
  /** False until the database update with the consent and reading records is applied; `waiting_message` says so. */
  is_ready: boolean;
  waiting_message: string;
  /** Photos and scans can be read on this server, not only PDFs with real text. */
  can_read_pictures: boolean;
  has_consent: boolean;
  consent_text_version: string;
  consent_history: ConsentDecision[];
  readings: DocumentReadingRow[];
}

/** One detail found in a document. Numbers come in their hidden form. */
export interface FoundField {
  field: string;
  value: string;
  current: string;
  is_same: boolean;
}

export interface DocumentResult {
  token: string;
  document_type: string;
  fields: FoundField[];
}

/** What the server answers after the chosen details were written: the changed record and the new state. */
export interface AppliedReading<Record> {
  fields: string[];
  record: Record;
  reading: DocumentReadingState;
}
