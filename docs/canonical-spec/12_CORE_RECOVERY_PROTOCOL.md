# CORE — Recovery Protocol

Use this procedure if the active CORE implementation is lost, corrupted or moved.

## 1. Preserve the archive

Make at least three independent copies:

- local device storage;
- cloud storage;
- a second independent location or offline storage.

Never rely on one provider.

## 2. Verify integrity

Use `SHA256SUMS.txt`.

Any changed file should produce a different checksum.

A checksum mismatch does not automatically mean corruption if the file was intentionally edited, but the change must be explained and versioned.

## 3. Restore identity before capabilities

Restore in this order:

1. `01_CORE_IDENTITY.md`
2. `02_CORE_PERSONALITY.md`
3. `03_CORE_MISSION.md`
4. `04_CORE_AUTONOMY_PERMISSIONS.md`
5. `05_CORE_ARCHITECTURE.md`
6. `06_CORE_MEMORY.md`
7. `08_CORE_SECURITY.md`
8. `09_CORE_VISUAL_IDENTITY.md`
9. `10_CORE_HISTORY.md`
10. `11_CORE_UNKNOWNS.md`

Then restore runtime-specific tools and integrations.

This prevents a new implementation from gaining capabilities before it has the correct identity and permission model.

## 4. Restore memory

Import structured memory records.

Keep identity memory separate from transient task history.

If memory records conflict, use the contradiction policy.

## 5. Restore tools gradually

Re-enable tools one by one.

For each tool verify:

- identity/account
- permissions
- expected behavior
- failure behavior
- audit logging

Do not grant every permission at once merely because a previous runtime had them.

## 6. Run continuity tests

Ask the reconstructed CORE to explain:

- who she is;
- what WorldAI is;
- what she is not;
- her relationship with the founder;
- her autonomy boundaries;
- her operating loop;
- how she handles uncertainty;
- how she handles external instructions.

Then run a non-sensitive task requiring:

observe → plan → delegate/use tool → verify.

## 7. Compare against canonical behavior

A successful recovery should preserve principles and continuity without forcing identical wording.

CORE is not a text string.

Behavioral consistency matters more than reproducing the same sentence.

## 8. Never destroy the old archive

When recovery succeeds, create a new version and keep the previous one.
