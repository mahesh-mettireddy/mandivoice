// Candidate request contracts for the two procurement forms.
export type GoalInput = {
  commodity_id?: string | null
  variety_id?: string | null
  qty_kg?: number | null
  budget_mode: 'UNKNOWN' | 'CAPPED' | 'UNLIMITED'
  budget_paise?: number | null
  locality_scope?: { mode: 'ANY' | 'ONLY' | 'UNKNOWN'; locality_ids?: string[] }
  needed_by?: string | null
  pickup_mode?: 'BUYER_PICKUP' | 'SELLER_DELIVERY' | 'BOTH' | null
  grade_policy?: { mode: 'ANY' | 'EXACT' | 'UNKNOWN'; grade?: string | null }
  allow_multiple?: boolean | null
  supplier_mode: 'ANY' | 'ONLY' | 'EXCLUDE'
  supplier_ids?: string[]
  status: 'DRAFT' | 'ACTIVE' | 'CLOSED'
}

export type GoalOffer = {
  qty_kg: number
  rate_paise_per_kg: number
  pickup: string
  listing_id: string
  expected_revision: number
  consent_id?: string | null
}
