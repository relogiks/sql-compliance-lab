"""Generate controlled SQL alternatives from the same versioned report for the experiment."""
from run import CHECKED, CONVENTIONAL

def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one occurrence of {old!r}. Check the reference SQL.")
    return text.replace(old, new)

# These hints apply only to two cheap input projections over pinned local tables.
# Avoid imposing them on expensive external scans without re-profiling.
INLINE = swap(swap(CHECKED, "expected AS (", "expected AS NOT MATERIALIZED ("),
              "observed AS (", "observed AS NOT MATERIALIZED (")
TUNED = INLINE.replace("nullif(trim(parcel_id), '') IS NULL",
                       "parcel_id IS NULL OR trim(parcel_id) = ''")
START, REST = TUNED.split("-- Count each side")
_, VALUE_CHECKS = REST.split("UNION ALL SELECT 'BAD_MANIFEST_ROW'")
VALUE_CHECKS = "UNION ALL SELECT 'BAD_MANIFEST_ROW'" + VALUE_CHECKS.split("-- The deadline rule")[0]
_, AFTER_LATE = REST.split("report AS (")
AFTER_LATE = "report AS (" + AFTER_LATE

# Each variant supplies a bad_keys CTE with (reason, parcel_id). Only the key comparison varies.
SIDE_COUNTS = """-- Count each source separately. Both sides can contain duplicate IDs.
m_keys AS (SELECT parcel_id, count(*) AS n FROM expected GROUP BY parcel_id),
r_keys AS (SELECT parcel_id, count(*) AS n FROM observed GROUP BY parcel_id),
"""

def difference(method, left, right):
    if method in ("EXCEPT", "EXCEPT ALL"):
        # NULL in a source is invalid. Exclude right-hand NULLs so left NULLs remain unmatched.
        return f"""SELECT parcel_id FROM {left}
    {method}
    SELECT parcel_id FROM {right} WHERE parcel_id IS NOT NULL"""
    if method == "NOT EXISTS":
        return f"""SELECT a.parcel_id FROM {left} a
    WHERE NOT EXISTS (SELECT 1 FROM {right} b WHERE b.parcel_id = a.parcel_id)"""
    if method == "ANTI JOIN":
        return f"SELECT a.parcel_id FROM {left} a ANTI JOIN {right} b USING (parcel_id)"
    raise ValueError(method)

def separate(method):
    return SIDE_COUNTS + f"""missing AS (
    {difference(method, 'm_keys', 'r_keys')}
),
unexpected AS (
    {difference(method, 'r_keys', 'm_keys')}
),
bad_keys AS (
    SELECT 'MISSING_RECEIPT' AS reason, parcel_id FROM missing
    UNION ALL SELECT 'DUPLICATE_RECEIPT', parcel_id FROM r_keys WHERE n > 1
    UNION ALL SELECT 'UNEXPECTED_RECEIPT', parcel_id FROM unexpected
    UNION ALL SELECT 'DUPLICATE_MANIFEST_KEY', parcel_id FROM m_keys WHERE n > 1
),
"""

BOTH_COUNTS = """-- One row per source occurrence. UNION ALL preserves duplicate evidence.
-- Independent markers count rows even when an event time or amount is NULL.
exceptions AS (
    SELECT parcel_id, count(m) AS manifest_n, count(r) AS receipt_n
    FROM (
        SELECT parcel_id, 1 AS m, NULL AS r FROM expected
        UNION ALL
        SELECT parcel_id, NULL AS m, 1 AS r FROM observed
    ) occurrences
    -- Keep NULL keys from opposite sources apart, as in the original full join.
    GROUP BY parcel_id, (parcel_id IS NULL AND m IS NULL)
    HAVING count(m) <> 1 OR count(r) <> 1
),
bad_keys AS (
    SELECT 'MISSING_RECEIPT' AS reason, parcel_id FROM exceptions WHERE receipt_n = 0
    UNION ALL SELECT 'DUPLICATE_RECEIPT', parcel_id FROM exceptions WHERE receipt_n > 1
    UNION ALL SELECT 'UNEXPECTED_RECEIPT', parcel_id FROM exceptions WHERE manifest_n = 0
    UNION ALL SELECT 'DUPLICATE_MANIFEST_KEY', parcel_id FROM exceptions WHERE manifest_n > 1
),
"""

def report(key_sql):
    return START + key_sql + """input_issues AS (
    SELECT * FROM bad_keys
    """ + VALUE_CHECKS + """-- The deadline rule occurs once. Exclude invalid keys from calculation
-- while retaining their violations as reasons to withhold the entire report.
late AS (
    SELECT m.parcel_id, m.depot_id, m.declared_cents
    FROM expected m
    ANTI JOIN bad_keys b USING (parcel_id)
    JOIN observed r USING (parcel_id)
    WHERE r.accepted_at > m.cutoff_at
),
""" + AFTER_LATE

METHODS = {"except": "EXCEPT", "except_all": "EXCEPT ALL",
           "not_exists": "NOT EXISTS", "anti_join": "ANTI JOIN"}
VARIANTS = {"unchecked": CONVENTIONAL.removesuffix("ORDER BY m.parcel_id"),
            "original": CHECKED, "hints": INLINE, "hints_and_trim": TUNED,
            **{name: report(separate(method)) for name, method in METHODS.items()},
            "one_group": report(BOTH_COUNTS)}
