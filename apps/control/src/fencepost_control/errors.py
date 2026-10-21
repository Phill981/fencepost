"""Stable codes for the error texts the API sends, so the dashboard can translate them.

Every refusal keeps its English ``detail`` (API clients and logs read it);
the exception handler in main.py adds ``code`` and ``params`` next to it when
the text is one of :data:`MESSAGES`. ``{name}`` placeholders become params:
``"Unknown alert kind 'foo'"`` → ``{"code": "unknown_alert_kind", "params":
{"kind": "foo"}}``. The dashboard's catalogue has a German and an English
text per code (``apierr.<code>``; a test checks they stay in step).

A message that is not listed simply goes out without a code; the dashboard
then shows the English ``detail``. Only texts a person can meet in the
dashboard, the sign-in screens or the admin panel are listed; internal,
metrics and webhook refusals stay English on purpose.
"""

import re
from functools import lru_cache

MESSAGES: dict[str, str] = {
    # --- session, auth, MFA ---
    "not_authenticated": "Not authenticated",
    "rate_limited": "Too many requests. Try again later.",
    "org_suspended": "This organisation is suspended",
    "not_a_member": "Not a member of this org",
    "requires_role": "Requires {role} role",
    "token_other_org": "Token is scoped to another org",
    "humans_only": "Only a signed-in person can manage tokens, members and invites.",
    "mgmt_token_invalid": "Invalid management token",
    "mgmt_token_expired": "Management token expired",
    "sessions_users_only": "Sessions belong to users, not tokens",
    "mfa_users_only": "MFA belongs to users, not tokens",
    "consents_users_only": "Consents belong to users, not tokens",
    "account_users_only": "Account settings belong to users, not tokens",
    "unknown_timezone": "Unknown time zone",
    "unknown_notification_kind": "Unknown notification kind: {kinds}",
    "email_same": "That is already your email address.",
    "email_change_invalid": "This confirmation link is not valid.",
    "email_change_used": "This confirmation link has already been used.",
    "email_change_expired": "This confirmation link has expired.",
    "email_taken": "This address already belongs to another account.",
    "session_not_found": "Session not found",
    "github_not_configured": (
        "GitHub OAuth is not configured. Set FENCEPOST_GITHUB_CLIENT_ID and "
        "FENCEPOST_GITHUB_CLIENT_SECRET to enable it."
    ),
    "github_off": "GitHub OAuth is not configured.",
    "github_exchange_failed": "GitHub code exchange failed",
    "github_state": "This GitHub sign-in did not start in this browser or took too long.",
    "github_no_email": "No verified primary email on GitHub account",
    "github_email_unusable": "GitHub email is not usable",
    "email_failed": "We could not send the email just now. Try again in a minute.",
    "has_org": "This account already has an organisation.",
    "link_used": "This sign-in link has already been used.",
    "link_invalid": "This sign-in link is not valid.",
    "link_expired": "This sign-in link has expired.",
    "account_suspended": "This account is suspended. Contact support.",
    "unsubscribe_invalid": "This unsubscribe link is not valid.",
    "mfa_already_on": "Two-factor authentication is already on",
    "mfa_off": "Two-factor authentication is off",
    "mfa_start_first": "Start enrollment first",
    "mfa_invalid_code": "Invalid code",
    "mfa_signin_expired": "Sign-in expired, start again",
    "mfa_code_required": "Two-factor code required",
    "mfa_enrol_first": "Enrol two-factor authentication first",
    "org_mfa_required": (
        "Your organisation requires two-factor authentication. Set it up in Settings first."
    ),
    "org_mfa_self_first": "Turn on two-factor authentication for your own account first.",
    "org_mfa_owner_signed_in": "Only a signed-in owner can change this setting.",
    # --- sign-up fields (services/signup.py) ---
    "terms_required": "Accept the terms and privacy policy",
    "disposable_email": "Please use your work email; throwaway addresses are not accepted.",
    "invalid_email": "Enter a valid email address.",
    "invalid_country": "Choose your country.",
    "vat_unsupported": "A VAT ID is only collected for EU, UK, CH and NO.",
    "vat_format": "This is not a valid {country} VAT ID format.",
    "vat_country": "This VAT ID belongs to another country than {country}.",
    "invalid_website": "Enter your website's domain.",
    "choose_one_of": "Choose one of: {options}.",
    "field_required": "This field is required.",
    "field_too_long": "At most {max} characters.",
    # --- orgs, sites, members, invites, tokens ---
    "no_org": "No organization for this account",
    "no_org_billing": "No org for this account",
    "no_site": "No site for this account",
    "no_site_policy": "No site to save a policy for",
    "no_site_key": "No site to rotate a key for",
    "no_site_override": "No site to set an override for",
    "no_site_benchmarks": "No site for benchmarks",
    "site_not_found": "Site not found",
    "site_status_readonly": (
        "A site's status follows billing and cannot be changed through the API."
    ),
    "org_not_found": "Org not found",
    "user_not_found": "User not found",
    "key_not_found": "Key not found",
    "token_not_found": "Token not found",
    "member_not_found": "Member not found",
    "invite_not_found": "Invite not found",
    "entry_not_found": "Entry not found",
    "rule_not_found": "Rule not found",
    "destination_not_found": "Destination not found",
    "saved_view_not_found": "Saved view not found",
    "broadcast_not_found": "Broadcast not found",
    "not_found": "Not found",
    "unknown_family": "Unknown bot family",
    "org_needs_name": "The organization needs a name.",
    "site_needs_name": "The site needs a name.",
    "confirm_site_name": 'Type the site name "{name}" to confirm.',
    "only_owners": "Only owners can {what}.",
    "only_admins": "Only admins and owners can {what}.",
    "only_owner_add_owner": "Only owners can add an owner",
    "already_member": "Already a member",
    "unknown_role": "Unknown role '{role}' (use one of {roles}).",
    "only_owner": "This is the organization's only owner. Make someone else an owner first.",
    "only_owner_remove": (
        "This is the organization's only owner and cannot be removed. "
        "Make someone else an owner first."
    ),
    "email_is_member": "{email} is already a member.",
    "email_pending_invite": "{email} already has a pending invite. Resend it instead.",
    "invite_state_resend": "This invite was {state}; send a new one.",
    "invite_accepted_remove": "This invite was already accepted; remove the member instead.",
    "invite_link_invalid": "This invite link is not valid.",
    "invite_state_ask": "This invite was {state}. Ask an admin to send a new one.",
    "invite_other_email": (
        "This invite is for {invited}, but you are signed in as {current}. "
        "Sign in with the invited address to accept it."
    ),
    "invite_users_only": "Invites are accepted by a signed-in user, not a token.",
    "token_expiry_choice": "Expiry must be one of {allowed} days, or none.",
    "token_needs_name": "Give the token a name.",
    "token_name_long": "Token names are limited to 200 characters.",
    "token_name_taken": 'A token named "{name}" already exists.',
    "token_expiry_both": "Give expires_at or expires_in_days, not both",
    "token_expiry_past": "expires_at must be in the future",
    "mgmt_no_orgs": "Management tokens cannot create orgs",
    "unknown_region": "Unknown data region '{region}'",
    "unknown_region_choose": "Unknown data region '{region}'. Choose one of: {regions}.",
    "region_unavailable": (
        "The {region} region is not available on this deployment "
        "(no analytics store is configured for it)."
    ),
    "plan_site_limit": "Plan '{plan}' allows {max} site(s). Upgrade to add more.",
    "user_only_owner_of": (
        "The user is the only owner of: {names}. Transfer ownership or delete those orgs "
        "too (delete_owned_orgs)."
    ),
    "owner_needed_dataops": "Data deletion and export need a signed-in owner",
    "confirmation_invalid": "Confirmation token invalid or expired; request a new one",
    # data-subject requests by IP prefix (services/dsr.py)
    "ip_prefix_invalid": "Enter an IP address or network.",
    "ip_prefix_length": (
        "Only /24 (IPv4) and /48 (IPv6) networks are stored. Enter an address or one of those."
    ),
    "confirm_prefix": "Type the network to confirm.",
    "dsr_no_store": (
        "No analytics store is configured for these sites' region; there is nothing to delete."
    ),
    "analytics_unavailable": "Analytics store unavailable",
    "report_unavailable": "Report temporarily unavailable",
    "no_report_share": "No active report share",
    "statement_unavailable": "statement unavailable: {reason}",
    "no_statement": "no statement for this operator and month",
    # --- billing ---
    "owner_only_billing": "Only an org owner can change the plan, payment details or spend cap.",
    "already_subscribed": "This org already has a subscription; change plans in Manage billing.",
    "no_billing_account": "No billing account yet: choose a plan first.",
    "no_subscription": "No subscription to change: use Upgrade.",
    "stripe_failed": "Stripe request failed",
    "checkout_inactive": "This Checkout Session is no longer active.",
    "portal_expired": "This portal session has expired. Open Manage billing again.",
    "no_active_subscription": "This customer has no active subscription.",
    "card_email_invalid": "Your email address is invalid.",
    "card_vat_invalid": "Your VAT ID is not a valid {country} VAT number.",
    "subscription_locked": "This subscription can no longer be changed.",
    "subscription_canceled_already": "This subscription is already canceled.",
    "subscription_canceled": "This subscription is canceled.",
    "nothing_to_authenticate": "Nothing to authenticate.",
    "invoice_paid_already": "Invoice is already paid.",
    "unknown_plan": "Unknown plan '{plan}'",
    # --- alerts ---
    "unknown_alert_kind": "Unknown alert kind '{kind}'",
    "unknown_destination": "Unknown destination: {id}",
    "system_alert_once": "{label} exists once per site; edit it.",
    "system_alert_owner": (
        "{label} always emails the organization owner; it takes no destinations."
    ),
    "system_alert_no_delete": "System alerts can be paused, not deleted.",
    "destination_exists": "That destination already exists.",
    "destination_limit": "A site can have at most 20 destinations.",
    "store_refused": "The analytics store ({region}) refused the request. Try again later.",
    "store_refused_purge": (
        "The analytics store ({region}) refused the purge of {table}. Try again later."
    ),
    "rule_destination_limit": "A rule can have at most 20 destinations.",
    "destination_object": "Each destination must be an object.",
    "inline_destination_kind": (
        "Inline destinations are email or slack; add webhooks as a destination."
    ),
    "alert_email_members_only": "Alert emails go only to members of the organisation.",
    "delivery_failed": "Delivery failed: {reason}",
    "no_threshold": "{label} has no adjustable threshold.",
    "threshold_range": "{label} must be between {min} and {max}.",
    "threshold_whole": "{label} must be a whole number.",
    "slack_host": (
        "Slack destinations must be an incoming-webhook URL on {hosts} "
        "(https://hooks.slack.com/services/…)."
    ),
    "slack_not_webhook": "That is not an incoming-webhook URL (it should contain /services/…).",
    "url_too_long": "That URL is too long.",
    "unknown_destination_kind": (
        "Unknown destination kind '{kind}' (use email, slack or webhook)."
    ),
    "system_needs_destination": "{label} needs at least one destination; pause it to stop it.",
    "webhook_https": "Webhook URLs must start with https://.",
    "webhook_credentials": (
        "Webhook URLs must not contain a user name or password; Fencepost signs every "
        "request instead."
    ),
    "webhook_private": (
        "{host} is not a public address; webhooks only go to the public internet."
    ),
    "webhook_invalid": "That is not a valid webhook URL.",
    "webhook_no_secret": "Only webhook destinations have a signing secret.",
    "before_iso": "before must be an ISO timestamp",
    # --- saved views, white-label reports, radar ---
    "view_name_empty": "name must not be empty",
    "view_name_long": "name is limited to {max} characters",
    "view_limit": "a site can keep at most {max} saved views",
    "view_name_taken": "a saved view named {name} already exists",
    "view_delete_forbidden": "Only its creator or an admin can delete this view",
    "report_one_org": "All sites must belong to one organization",
    "report_pick_site": "Pick at least one site",
    "report_site_limit": "At most {max} sites",
    "domain_invalid": "That does not look like a domain name.",
    "domain_is_ip": "Enter a domain name, not an IP address.",
    "domain_not_public_name": "That does not look like a public domain name.",
    "domain_unresolvable": "{host} does not resolve to any address.",
    "domain_not_public": "{host} points at a non-public address.",
    "catalog_unavailable": "The bot catalog is not available.",
    # --- admin panel ---
    "admin_needs_user": "The admin panel needs a signed-in user",
    "not_admin": "Not an admin",
    "admin_mfa_enrol": "Enrol two-factor authentication in Settings first",
    "admin_mfa_confirm": "Confirm with your authenticator code",
    "admin_self": "You cannot {what} your own account here",
    "user_suspended": "The user is suspended",
    "confirmation_expired": "Confirmation expired or invalid; start again",
    "plan_one_of": "plan must be one of {plans}",
    "trial_has_subscription": "The org has a subscription; no trial to extend",
    "admin_env_listed": "This address is listed in FENCEPOST_ADMIN_EMAILS; remove it there",
    "last_admin": "The last admin cannot be removed",
    "broadcast_documents": "Only terms and privacy changes are broadcast",
    "broadcast_audience": "audience must be 'all' or 'owners'",
    "broadcast_unpublished": "That version is not published",
    "broadcast_queued": "A broadcast for this version is being queued already",
    "legal_unknown_document": "Unknown document",
    "legal_unknown_locale": "Unknown locale",
    "legal_not_published": "Not published",
    "legal_no_draft": "Nothing to publish: no draft",
    "legal_summary_required": "A summary of changes is required",
    "legal_summary_long": "The summary is longer than 4000 characters",
    "legal_consent_documents": "Only the terms and the privacy policy are accepted",
    "legal_consent_source": "Unknown consent source",
    "legal_not_current": "Version {version} is not the current one ({current})",
    "legal_company_field": "Unknown company field {key}",
    "legal_company_value": "{key}: text of at most 500 characters expected",
}

#: Codes the handler sets itself rather than by matching a text.
#: ``invalid_field``: FastAPI's request validation (main.py), English ``detail`` stays.
STRUCTURAL: dict[str, str] = {"invalid_field": "Check the {field} field."}

#: Placeholder values that are themselves English words: the dashboard
#: translates them too (``apiparam.<value>``). Listed so the catalogue test
#: can check each one has a German text.
PARAM_WORDS: tuple[str, ...] = (
    # roles and invite states
    "owner",
    "admin",
    "member",
    "expired",
    "revoked",
    "accepted",
    "pending",
    # what an admin-only action is (api/dashboard_org.py _require)
    "change alert rules",
    "change the policy",
    "rotate the SDK key",
    "delete sites",
    "send test alerts",
    "see management tokens",
    "see invites",
    "revoke management tokens",
    "rename the organization",
    "rename sites",
    "remove alert destinations",
    "read the audit log",
    "create management tokens",
    "change alert destinations",
    "add alert destinations",
    "change roles",
    "grant or change the owner role",
    "remove members",
    "remove an owner",
    "invite members",
    "invite an owner",
    "resend invites",
    "resend an owner invite",
    "revoke invites",
    "require two-factor authentication",
    # alert kind and threshold labels (services/alert_config.py)
    "New family seen",
    "Traffic spike",
    "Block-rate change",
    "Low-confidence traffic",
    "Weekly digest",
    "Traffic anomaly",
    "Fresh content scraped fast",
    "Multiplier",
    "Requests per hour",
    # admin self-actions (admin/api.py)
    "suspend",
    "delete",
)


@lru_cache(maxsize=1)
def _patterns() -> tuple[dict[str, str], list[tuple[re.Pattern[str], str]]]:
    exact: dict[str, str] = {}
    patterns: list[tuple[re.Pattern[str], str]] = []
    # Most literal text first, so "Unknown data region 'x'. Choose one of: …"
    # is not taken for the shorter "Unknown data region '…'".
    by_literal = sorted(
        MESSAGES.items(), key=lambda kv: -len(re.sub(r"\{\w+\}", "", kv[1]))
    )
    for code, text in by_literal:
        if "{" not in text:
            exact[text] = code
            continue
        regex = re.escape(text)
        regex = re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", regex)
        patterns.append((re.compile(f"^{regex}$", re.DOTALL), code))
    return exact, patterns


def identify(message: object) -> tuple[str, dict[str, str]] | None:
    """``(code, params)`` for a known English text, else None."""
    if not isinstance(message, str):
        return None
    exact, patterns = _patterns()
    if message in exact:
        return exact[message], {}
    for pattern, code in patterns:
        m = pattern.match(message)
        if m:
            return code, {k: v for k, v in m.groupdict().items()}
    return None


def coded(detail: object) -> dict[str, object]:
    """The ``code``/``params`` to add next to ``detail`` (empty when unknown)."""
    text = detail
    if isinstance(detail, dict):
        text = detail.get("message")
    found = identify(text)
    if found is None:
        return {}
    code, params = found
    return {"code": code, "params": params} if params else {"code": code}
