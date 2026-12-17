export type InternshipStatus = "ongoing" | "ending_soon" | "overdue" | "converted" | "ended"

/** One intern whose internship is overdue or ending soon and still needs HR's decision. */
export interface InternAttentionRow {
  id: string
  employee_id: string
  full_name: string
  status: InternshipStatus
  end_date: string
}

export interface InternAttentionPage {
  count: number
  results: InternAttentionRow[]
}

export interface InternshipLetter {
  template: string
  is_sent: boolean
  error: string
}

export interface InternshipOutcome {
  isOk: boolean
  message: string
}
