# Supabase Store staging test plan

This is an opt-in staging path. `PA_STORE_BACKEND=sqlite` remains the default.
Do not point this test at the live project until the owner has chosen the
legacy-data option below and approved that project for staging.

## Prepare an isolated staging project

1. Create two test accounts, Alice and Bob, in a separate Supabase project.
2. Apply `supabase/migrations/202612290001_personal_ai_store_rls.sql` there.
3. Use only the project's URL and anon key in the staging app environment.
   Do not configure a service-role key in the app.
4. Set `PA_STORE_BACKEND=supabase`, sign in as Alice, then sign in as Bob in a
   separate browser session.
5. Keep a copy of the initial database rows and the staging SQL migration.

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
