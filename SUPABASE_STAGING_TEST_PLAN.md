# Supabase Store staging test plan

This is an opt-in staging path. `PA_STORE_BACKEND=sqlite` remains the default.
Do not point this test at the live project until the owner has chosen the
legacy-data option below and approved that project for staging.

## Prepare an isolated staging project

1. Create two test accounts, Alice and Bob, in a separate Supabase project.
2. Apply both `supabase/migrations/202612290001_personal_ai_store_rls.sql`
   and `supabase/migrations/202612300002_personal_ai_permissions_rls.sql` there.
3. Use only the project's URL and anon key in the staging app environment.
   Do not configure a service-role key in the app.
4. Set `PA_STORE_BACKEND=supabase`, sign in as Alice, then sign in as Bob in a
   separate browser session.
5. Keep a copy of the initial database rows and the staging SQL migration.

## API backend evidence and restart persistence

`GET /health/backend-evidence` is public and reports backend selection only.
It does not return database paths, project URLs, keys, tokens, or credentials.
For browser users and the verified admin (Supabase Auth user with the admin
email), Store and Permissions report `supabase` when
`PA_STORE_BACKEND=supabase`. The separate Streamlit admin-password identity
has no Supabase JWT and fails explicitly in this mode; there is no SQLite
fallback. A Supabase request failure returns an error and never
silently retries on SQLite. The endpoint cannot prove that a host's SQLite
volume survives a restart.

For API staging, set `STAGING_API_URL` (HTTPS),
`STAGING_API_USER_EMAIL`, and `STAGING_API_USER_PASSWORD` in the staging
operator's environment. Run:

```sh
python scripts/staging_api_restart_persistence.py --write
```

Restart the staging API service using the staging host's normal controls,
then verify with the marker printed by the first command:

```sh
python scripts/staging_api_restart_persistence.py --verify staging-restart-<printed-id>
```

The harness requires Supabase backend evidence and checks the marker through
the authenticated API before and after restart. It does not restart services,
write credentials to disk, or print tokens/passwords. Use a dedicated staging
account because the test memory remains in that account until deleted.

## Two-user checks

For each row type below, create a unique marker as Alice and another as Bob:

| Check | Expected result |
| --- | --- |
| Alice creates and reads her memory | Alice sees her row and its fields. |
| Bob lists memories or requests Alice's known row id | Alice's row is absent; guessed id returns no row. |
| Bob updates or deletes Alice's known row id | No Alice row is changed or deleted. |
| Bob inserts a row with Alice's `user_id` | Supabase rejects the write through RLS. |
| Repeat for messages | Each user's chat history remains private. |
| Repeat for `app_learning_events` | Each user's learning events remain private. |
| Repeat for `app_settings` | A setting key/value is only visible to its owner. |
| Export while signed in as either user | The JSON export contains only that user's data. |
| Call without a JWT or with an expired/revoked JWT | No protected row is readable or writable. |
| Refresh an expired access token | The refresh token rotates in the in-memory session and the request succeeds. |
| Sign up with email confirmation still pending | The app creates no authenticated data session. |

Also run the table-policy checks with Supabase's local test workflow (`supabase
test db`) and confirm the RLS Advisor shows RLS enabled for all four app data
tables. Test all four operations with Alice and Bob, including attempts to
change `user_id` during update. No service-role request is part of the app test.

## Rollback during staging

Set `PA_STORE_BACKEND=sqlite` and restart the staging app to return to the
existing per-user SQLite files. Rows written to Supabase stay in Supabase and
are not copied into SQLite by this switch. Keep the staging database for
inspection or remove it only after the test owner decides.

## Legacy shared-data decision for Musk

The migration leaves old rows with `user_id IS NULL`; RLS hides these rows from
Alice and Bob and the migration does not modify or delete their content. Choose
one option before any production migration:

1. **Keep unassigned**: preserve the rows in the database and a protected
   backup, with no app account able to see them. This is the safest default.
2. **Owner-reviewed import**: inspect an export and explicitly map selected
   rows to a verified account, then import them with that account's JWT.
3. **Remove after archive**: retain a protected export, then delete the
   unassigned rows after an explicit owner decision.

No row is automatically assigned to an account based on email, row order, or
other guesses.

## Current implementation boundary

Memories, messages, learning events, and settings use the Supabase JWT/RLS
path. The Restrictions/Permissions manager still uses a separate local SQLite
file per authenticated user because it directly relies on SQLite. Voice
history and other app records are not moved by this migration.
