-- Durable permission invariants for the Supabase-backed permission tables.
-- Apply after 20261228_stage3_permissions.sql in staging and validate there
-- before any production change. Additive: it preserves existing rows/history.

create or replace function public.pa_guard_restriction_config_update()
returns trigger language plpgsql as $$
begin
  if (to_jsonb(new) - 'is_current') is distinct from
     (to_jsonb(old) - 'is_current') then
    raise exception 'restriction config history is immutable';
  end if;
  return new;
end;
$$;

drop trigger if exists pa_restriction_config_immutable on public.restriction_configs;
create trigger pa_restriction_config_immutable
before update on public.restriction_configs
for each row execute function public.pa_guard_restriction_config_update();

create or replace function public.pa_guard_approval_transition()
returns trigger language plpgsql as $$
begin
  if (to_jsonb(new) - array['status','decided_by','decided_at','reason','expires_at'])
     is distinct from
     (to_jsonb(old) - array['status','decided_by','decided_at','reason','expires_at']) then
    raise exception 'approval identity and request are immutable';
  end if;

  if old.status = 'pending' and new.status in ('approved','denied') then
    if old.expires_at is not null and old.expires_at <= now() then
      raise exception 'approval has expired';
    end if;
    if new.decided_by is distinct from auth.uid() or new.decided_at is null then
      raise exception 'approval decision must name the authenticated owner';
    end if;
    return new;
  elsif old.status = 'approved' and new.status = 'used' then
    if old.expires_at is not null and old.expires_at <= now() then
      raise exception 'approval has expired';
    end if;
    if new.status = old.status then
      raise exception 'approval cannot be reused';
    end if;
    return new;
  elsif old.status in ('pending','approved') and new.status = 'expired' then
    if old.expires_at is null or old.expires_at > now() then
      raise exception 'approval is not expired';
    end if;
    return new;
  end if;
  raise exception 'invalid approval status transition: % to %', old.status, new.status;
end;
$$;

drop trigger if exists pa_approval_transition_guard on public.approval_requests;
create trigger pa_approval_transition_guard
before update on public.approval_requests
for each row execute function public.pa_guard_approval_transition();

create or replace function public.pa_reject_audit_mutation()
returns trigger language plpgsql as $$
begin
  raise exception 'permission audit log is append-only';
end;
$$;

drop trigger if exists pa_audit_no_update on public.permission_audit_log;
create trigger pa_audit_no_update
before update on public.permission_audit_log
for each row execute function public.pa_reject_audit_mutation();
drop trigger if exists pa_audit_no_delete on public.permission_audit_log;
create trigger pa_audit_no_delete
before delete on public.permission_audit_log
for each row execute function public.pa_reject_audit_mutation();
