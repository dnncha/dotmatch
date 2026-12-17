export const POLICY_KEYS = ["exact", "radius_k1", "best_k1"] as const;
export type PolicyKey = (typeof POLICY_KEYS)[number];

export const STATE_KEYS = ["unique", "ambiguous", "none", "invalid"] as const;
export type StateKey = (typeof STATE_KEYS)[number];

export const POLICY_LABELS: Readonly<Record<PolicyKey, string>> = Object.freeze({
  exact: "Exact",
  radius_k1: "Radius k=1",
  best_k1: "Best k=1",
});

export const STATE_LABELS: Readonly<Record<StateKey, string>> = Object.freeze({
  unique: "Unique",
  ambiguous: "Ambiguous",
  none: "Unmatched",
  invalid: "Invalid window",
});
