<?php

namespace App\Support;

use App\Models\AuditEvent;
use App\Models\User;
use Illuminate\Support\Facades\DB;
use InvalidArgumentException;

/**
 * The only PHP writer of `audit_events`. Each action has its own list of keys and the kind of value each may hold
 * (PF-M3.1 T939, D-PF-80, data-model §15). A key outside the list, a value of another kind, or an action not on the
 * list is refused, so a name, an email, a free text or a role's name cannot reach the table by accident (N5).
 * Roles are recorded by id.
 */
final class Audit
{
    private const PANEL = ['panel' => 'panel'];

    private const MEMBERSHIP = ['user_id' => 'id', 'role_id' => 'id'];

    private const CONNECTION = ['account_id' => 'id', 'app_id' => 'id'];

    private const SECRET = ['kind' => 'secret_kind', 'app_id' => 'id', 'fingerprint' => 'fingerprint'];

    /**
     * Kinds: bool, id (a positive integer), level (0–3), status, panel, feature, method, scope, keys (a list of
     * registered permission keys), number (a positive whole number that is not an id), fingerprint (8 hex digits of a
     * secret's hash), secret_kind, reader, reason (why Meta blocks an account), message_kind, document_kind (what a marked file is), stop (how much a
     * customer stopped). A key may be left out.
     */
    private const SCHEMAS = [
        'sign_in.succeeded' => self::PANEL,
        'sign_in.failed' => self::PANEL,
        'sign_in.locked' => self::PANEL,
        'sign_in.unlocked' => [],
        'mfa.enrolled' => self::PANEL,
        'mfa.disabled' => self::PANEL,
        'mfa.reset' => [],
        'password.changed' => [],
        // PF-M3.2 (E1, E2): which of the two changed, never the value.
        'user.created' => [],
        'user.updated' => ['name' => 'bool', 'email' => 'bool'],
        'tenant.created' => ['synthetic' => 'bool'],
        'tenant.updated' => ['name' => 'bool', 'default_locale' => 'bool', 'timezone' => 'bool'],
        'tenant.status_changed' => ['from' => 'status', 'to' => 'status'],
        'tenant.opened' => [],
        'super_admin.given' => [],
        'super_admin.removed' => [],
        'role.created' => ['added' => 'keys'],
        'role.changed' => ['added' => 'keys', 'removed' => 'keys', 'renamed' => 'bool'],
        'role.reset' => ['added' => 'keys', 'removed' => 'keys'],
        'role.archived' => [],
        'membership.created' => self::MEMBERSHIP,
        'membership.ended' => self::MEMBERSHIP,
        'membership.role_changed' => [
            'user_id' => 'id', 'from_role_id' => 'id', 'to_role_id' => 'id', 'ended_membership_id' => 'id',
        ],
        'ownership.named' => ['user_id' => 'id'],
        'ownership.transferred' => ['from_user_id' => 'id', 'to_user_id' => 'id'],
        'feature.switched' => ['feature' => 'feature', 'enabled' => 'bool'],
        'sign_in_method.switched' => ['method' => 'method', 'enabled' => 'bool'],
        'sign_in_minimum.changed' => ['scope' => 'scope', 'from' => 'level', 'to' => 'level'],
        'mail_test.sent' => [],
        'mail_test.confirmed' => [],
        // DE-M1a (FR-1128): the round's number, and nothing about its group or its messages.
        'label_round.started' => ['number' => 'number'],
        'label_round.closed' => ['number' => 'number'],
        // PF-M4b (022 contracts/channels-panel.md H): our own ids and yes or no. Never an ID of Meta, a name or an address.
        'meta_app.added' => ['fingerprint' => 'fingerprint'],
        'meta_app.renamed' => [],
        'meta_app.switched' => ['enabled' => 'bool'],
        'meta_app.given' => [],
        'meta_app.withdrawn' => [],
        'whatsapp_account.added' => ['app_id' => 'id', 'confirmed' => 'bool'],
        'whatsapp_account.changed' => ['renamed' => 'bool', 'waba_id' => 'bool'],
        'whatsapp_account.confirmed' => [],
        'whatsapp_account.suspended' => [],
        'whatsapp_account.resumed' => [],
        'whatsapp_connection.added' => self::CONNECTION,
        'whatsapp_connection.token_changed' => [...self::CONNECTION, 'fingerprint' => 'fingerprint'],
        'whatsapp_connection.sending_chosen' => self::CONNECTION,
        'whatsapp_connection.ended' => self::CONNECTION,
        'channel_number.added' => ['account_id' => 'id'],
        'channel_number.changed' => ['renamed' => 'bool', 'external_id' => 'bool', 'account_id' => 'id', 'timezone' => 'bool'],
        'channel_number.paused' => [],
        'channel_number.resumed' => [],
        'channel_number.disconnected' => [],
        'channel_number.connected' => [],
        'webhook_address.switched' => ['app_id' => 'id', 'enabled' => 'bool'],
        'webhook_address.rechecked' => ['app_id' => 'id'],
        'secret.set' => self::SECRET,
        'secret.replaced' => [...self::SECRET, 'former' => 'fingerprint', 'leaked' => 'bool'],
        'secret.former_ended' => self::SECRET,
        'secret.revoked' => self::SECRET,
        // CM-M2 (023 contracts/channels-panel.md H). `blocked`, `released`, `registered` and `renewed` are the worker's. To
        // whom a test message went is not here: it is in the conversation. `whatsapp_account.confirmed` and the key `confirmed`
        // are of before, and are only read (H4).
        'whatsapp_account.tested' => ['app_id' => 'id'],
        'whatsapp_account.connected' => [],
        'whatsapp_account.subscribed' => [],
        'whatsapp_account.blocked' => ['reason' => 'reason'],
        'whatsapp_account.released' => [],
        'channel_number.blocked' => [],
        'channel_number.released' => [],
        'channel_number.registration_asked' => [],
        'channel_number.registered' => [],
        'channel_number.sending_switched' => ['enabled' => 'bool'],
        'webhook_address.receiving_switched' => ['app_id' => 'id', 'enabled' => 'bool'],
        'message_templates.asked' => [],
        'access_token.renewed' => ['app_id' => 'id', 'fingerprint' => 'fingerprint', 'former' => 'fingerprint'],
        'test_message.sent' => ['message_kind' => 'message_kind'],
        // CM-M3 (024 contracts/inbox-page.md H2): a file and a customer are our own numbers, the subject of the event. What a label is
        // called is looked up when it is shown.
        'document.marked' => ['document_kind' => 'document_kind'],
        'document.mark_cleared' => [],
        'document.opened' => [],
        'stop.recorded' => ['stop' => 'stop'],
        'stop.taken_back' => ['mistake' => 'bool'],
        'agreement.recorded' => [],
        'label.added' => [],
        'label.changed' => [],
        'label.archived' => [],
        'label.restored' => [],
        'quick_reply.added' => [],
        'quick_reply.changed' => [],
        'quick_reply.archived' => [],
        'quick_reply.restored' => [],
        // Written by the key script (contracts/vault.md K3), never by the panel.
        'vault_key.created' => ['reader' => 'reader'],
        'vault_key.rotated' => ['reader' => 'reader'],
        'vault_key.renewed' => ['reader' => 'reader'],
    ];

    private const STATUSES = ['active', 'suspended'];

    private const METHODS = ['email_code', 'app'];

    private const SCOPES = ['platform', 'own', 'super_admins'];

    private const SECRET_KINDS = ['app_secret', 'verify_token', 'access_token'];

    private const READERS = ['ingress', 'worker'];

    private const MESSAGE_KINDS = ['text', 'file', 'template'];

    private const DOCUMENT_KINDS = ['identity_document', 'payment_receipt'];

    private const STOPS = ['offers', 'everything'];

    /** @return list<string> every action that may be written */
    public static function actions(): array
    {
        return array_keys(self::SCHEMAS);
    }

    /** @return array<string, string> the keys one action may carry, with the kind of value for each */
    public static function schemaOf(string $action): array
    {
        return self::SCHEMAS[$action] ?? throw new InvalidArgumentException('Unknown audit action.');
    }

    private static function validValue(string $kind, mixed $value): bool
    {
        return match ($kind) {
            'bool' => is_bool($value),
            'id', 'number' => is_int($value) && $value > 0,
            'level' => is_int($value) && $value >= 0 && $value <= 3,
            'status' => in_array($value, self::STATUSES, true),
            'panel' => $value === 'admin',
            'method' => in_array($value, self::METHODS, true),
            'scope' => in_array($value, self::SCOPES, true),
            'feature' => is_string($value) && in_array($value, self::registered('audit.feature_keys', 'features'), true),
            'keys' => self::validKeys($value),
            'fingerprint' => is_string($value) && preg_match('/\A[0-9a-f]{8}\z/', $value) === 1,
            'secret_kind' => in_array($value, self::SECRET_KINDS, true),
            'reader' => in_array($value, self::READERS, true),
            'reason' => in_array($value, MetaWords::BLOCKS, true),
            'message_kind' => in_array($value, self::MESSAGE_KINDS, true),
            'document_kind' => in_array($value, self::DOCUMENT_KINDS, true),
            'stop' => in_array($value, self::STOPS, true),
            default => false,
        };
    }

    private static function validKeys(mixed $value): bool
    {
        if (! is_array($value) || ! array_is_list($value)) {
            return false;
        }
        $known = self::registered('audit.capability_keys', 'capabilities');

        foreach ($value as $key) {
            if (! is_string($key) || ! in_array($key, $known, true)) {
                return false;
            }
        }

        return true;
    }

    /** @return list<string> the keys of a catalogue table, read once per request */
    private static function registered(string $memo, string $table): array
    {
        $attributes = request()->attributes;
        if (! $attributes->has($memo)) {
            $attributes->set($memo, DB::table($table)->pluck('key')->all());
        }

        return $attributes->get($memo);
    }

    public static function record(
        string $action,
        ?int $tenantId,
        ?User $actor,
        string $actorKind,
        ?string $subjectType,
        ?int $subjectId,
        array $metadata,
    ): AuditEvent {
        $schema = self::schemaOf($action);
        foreach ($metadata as $key => $value) {
            if (! is_string($key) || ! isset($schema[$key]) || ! self::validValue($schema[$key], $value)) {
                throw new InvalidArgumentException('Invalid audit metadata.');
            }
        }

        $event = new AuditEvent;
        $event->tenant_id = $tenantId;
        $event->actor_user_id = $actor?->getKey();
        $event->actor_kind = $actorKind;
        $event->action = $action;
        $event->subject_type = $subjectType;
        $event->subject_id = $subjectId;
        // Even empty metadata must encode as a JSON object.
        $event->metadata = (object) $metadata;
        $event->saveOrFail();

        return $event;
    }
}
