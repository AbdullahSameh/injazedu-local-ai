<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Support\Audit;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use InvalidArgumentException;
use Tests\TestCase;

/**
 * PF-M3.1 T935 (FR-949, D-PF-80, data-model §15): each action accepts its own keys and nothing else. A name, an email,
 * a role's name, a free text or an unknown key never reaches the table.
 */
class AuditMetadataTest extends TestCase
{
    use DatabaseTransactions;

    /**
     * Data-model §15, as data: the whole vocabulary, so a new action must be added here on purpose.
     * Amended by PF-M3.2 (2026-12-24), FR-1021: `user.created` and `user.updated`.
     * Amended by DE-M1a (2026-12-25), FR-1128: `label_round.started` and `label_round.closed`, with the kind `number`.
     * Amended by PF-M4b (2026-12-28), FR-1439: 28 actions on channels, with the kinds `fingerprint`, `secret_kind` and `reader`.
     * Amended by CM-M2 (2026-12-30), 023 channels-panel.md H1, H3: 14 actions, with the kinds `reason` and `message_kind`.
     * Amended by CM-M3 (2027-01-01), 024 inbox-page.md H2, H3: 14 actions, with the kinds `document_kind` and `stop`.
     */
    private const VOCABULARY = [
        'sign_in.succeeded', 'sign_in.failed', 'sign_in.locked', 'sign_in.unlocked', 'mfa.enrolled', 'mfa.disabled',
        'mfa.reset', 'password.changed', 'tenant.created', 'tenant.updated', 'tenant.status_changed', 'tenant.opened',
        'super_admin.given', 'super_admin.removed', 'role.created', 'role.changed', 'role.reset', 'role.archived',
        'membership.created', 'membership.ended', 'membership.role_changed', 'ownership.named', 'ownership.transferred',
        'feature.switched', 'sign_in_method.switched', 'sign_in_minimum.changed', 'mail_test.sent', 'mail_test.confirmed',
        'user.created', 'user.updated', 'label_round.started', 'label_round.closed',
        'meta_app.added', 'meta_app.renamed', 'meta_app.switched', 'meta_app.given', 'meta_app.withdrawn',
        'whatsapp_account.added', 'whatsapp_account.changed', 'whatsapp_account.confirmed', 'whatsapp_account.suspended', 'whatsapp_account.resumed',
        'whatsapp_connection.added', 'whatsapp_connection.token_changed', 'whatsapp_connection.sending_chosen',
        'whatsapp_connection.ended', 'channel_number.added', 'channel_number.changed', 'channel_number.paused',
        'channel_number.resumed', 'channel_number.disconnected', 'channel_number.connected', 'webhook_address.switched',
        'webhook_address.rechecked', 'secret.set', 'secret.replaced', 'secret.former_ended', 'secret.revoked',
        'vault_key.created', 'vault_key.rotated', 'vault_key.renewed',
        'whatsapp_account.tested', 'whatsapp_account.connected', 'whatsapp_account.subscribed', 'whatsapp_account.blocked',
        'whatsapp_account.released', 'channel_number.blocked', 'channel_number.released', 'channel_number.registration_asked',
        'channel_number.registered', 'channel_number.sending_switched', 'webhook_address.receiving_switched',
        'message_templates.asked', 'access_token.renewed', 'test_message.sent',
        'document.marked', 'document.mark_cleared', 'document.opened', 'stop.recorded', 'stop.taken_back', 'agreement.recorded',
        'label.added', 'label.changed', 'label.archived', 'label.restored',
        'quick_reply.added', 'quick_reply.changed', 'quick_reply.archived', 'quick_reply.restored',
    ];

    private const GOOD = [
        'bool' => true,
        'id' => 7,
        'number' => 3,
        'level' => 2,
        'status' => 'suspended',
        'panel' => 'admin',
        'method' => 'email_code',
        'scope' => 'super_admins',
        'feature' => 'telegram_moderation',
        'keys' => ['members.manage', 'alerts.view'],
        'fingerprint' => '0a1b2c3d',
        'secret_kind' => 'app_secret',
        'reader' => 'ingress',
        'reason' => 'account_restricted',
        'message_kind' => 'template',
        'document_kind' => 'payment_receipt',
        'stop' => 'everything',
    ];

    private const BAD = [
        'person@example.test', 'First Last', 'owner', 'Admin', 'Support team', '127.0.0.1', '', 1.5, ['x'], null, 'free text',
        // PF-M4b: an ID of Meta, a webhook address, and something that could be a secret.
        '123456789012345', 'https://hooks.injazedu.co/webhooks/whatsapp', '0a1b2c3d4e5f60718293a4b5c6d7e8f9',
        // CM-M2: a phone number, and a code of Meta that blocks nothing.
        '+966500000001', 'no_answer', 'ok',
        // CM-M3: a file's name, a label's, and what a customer wrote.
        'passport-sara.jpg', 'إيصال.pdf', 'مهتم بالدورة', 'أرجو إيقاف الرسائل',
    ];

    public function test_the_vocabulary_is_exactly_data_model_15(): void
    {
        $this->assertEqualsCanonicalizing(self::VOCABULARY, Audit::actions());
    }

    public function test_each_action_accepts_its_own_keys_and_nothing_else(): void
    {
        foreach (Audit::actions() as $action) {
            $schema = Audit::schemaOf($action);
            $before = AuditEvent::count();

            $good = array_map(fn (string $kind) => self::GOOD[$kind], $schema);
            $event = Audit::record($action, null, null, 'system', null, null, $good);
            $this->assertEquals($good, $event->fresh()->metadata, $action);
            Audit::record($action, null, null, 'system', null, null, []); // every key may be left out
            $this->assertSame($before + 2, AuditEvent::count(), $action);

            foreach ([...array_keys($good), 'name', 'email', 'role', 'reason', 'ip'] as $key) {
                $this->assertRefused($action, [$key => self::BAD[1]], "{$action}: {$key} as text");
            }
            $this->assertRefused($action, [...$good, 'note' => true], "{$action}: an extra key");
            $this->assertRefused($action, [0 => true], "{$action}: a numbered key");
        }
    }

    public function test_every_key_refuses_an_email_a_name_a_role_name_and_free_text(): void
    {
        foreach (Audit::actions() as $action) {
            foreach (Audit::schemaOf($action) as $key => $kind) {
                foreach (self::BAD as $bad) {
                    $this->assertRefused($action, [$key => $bad], "{$action}.{$key} accepted ".json_encode($bad));
                }
            }
        }
    }

    public function test_each_kind_is_checked_for_its_own_range(): void
    {
        $this->assertRefused('membership.created', ['user_id' => 0], 'a zero id');
        $this->assertRefused('membership.created', ['user_id' => '7'], 'an id as text');
        $this->assertRefused('membership.created', ['user_id' => true], 'an id as a boolean');
        $this->assertRefused('label_round.started', ['number' => 0], 'round 0');
        $this->assertRefused('label_round.closed', ['number' => '3'], 'a number as text');
        $this->assertRefused('sign_in_minimum.changed', ['from' => 4], 'a level above 3');
        $this->assertRefused('sign_in_minimum.changed', ['to' => -1], 'a level below 0');
        $this->assertRefused('sign_in_minimum.changed', ['scope' => 'everyone'], 'an unknown scope');
        $this->assertRefused('tenant.status_changed', ['to' => 'deleted'], 'an unknown status');
        $this->assertRefused('feature.switched', ['feature' => 'telegram'], 'an unknown feature');
        $this->assertRefused('sign_in_method.switched', ['method' => 'sms'], 'an unknown method');
        $this->assertRefused('sign_in.failed', ['panel' => 'inbox'], 'a panel that is gone');
        $this->assertRefused('role.changed', ['added' => 'members.manage'], 'a key outside a list');
        $this->assertRefused('role.changed', ['added' => ['john.smith']], 'an unregistered key');
        $this->assertRefused('role.changed', ['added' => ['a' => 'members.manage']], 'a list with names');
        $this->assertRefused('role.changed', ['renamed' => 1], 'a boolean as a number');
        $this->assertRefused('tenant.opened', ['anything' => true], 'a key on an action that holds none');
        $this->assertRefused('secret.set', ['fingerprint' => '0A1B2C3D'], 'a fingerprint in capitals');
        $this->assertRefused('secret.set', ['fingerprint' => "0a1b2c3d\n"], 'a fingerprint with a line break');
        $this->assertRefused('secret.set', ['kind' => 'password'], 'an unknown kind of secret');
        $this->assertRefused('meta_app.added', ['app_id' => 7], 'the subject once more');
        $this->assertRefused('vault_key.created', ['reader' => 'panel'], 'a reader that does not exist');
        $this->assertRefused('whatsapp_account.blocked', ['reason' => 'because'], 'an unknown reason');
        $this->assertRefused('test_message.sent', ['message_kind' => 'image'], 'an unknown kind of message');
        $this->assertRefused('test_message.sent', ['contact_id' => 7], 'to whom it went');
        $this->assertRefused('document.marked', ['document_kind' => 'passport'], 'an unknown kind of document');
        $this->assertRefused('document.marked', ['document_kind' => 7], 'a number as the kind of document');
        $this->assertRefused('document.opened', ['file_name' => 'passport.jpg'], "a file's name");
        $this->assertRefused('stop.recorded', ['stop' => 'marketing'], 'an unknown stop');
        $this->assertRefused('stop.recorded', ['phone' => '+966500000001'], "a customer's number");
        $this->assertRefused('agreement.recorded', ['text' => 'Yes, please'], "a customer's words");
        $this->assertRefused('label.added', ['name' => 'VIP'], "a label's name");
    }

    public function test_an_unknown_action_and_the_retired_role_permission_actions_are_refused(): void
    {
        foreach (['role_permission.changed', 'role_permission.reset', 'made.up', 'tenant.deleted'] as $action) {
            try {
                Audit::record($action, null, null, 'system', null, null, []);
                $this->fail("{$action} was accepted.");
            } catch (InvalidArgumentException) {
                $this->addToAssertionCount(1);
            }
        }
    }

    private function assertRefused(string $action, array $metadata, string $message): void
    {
        $before = AuditEvent::count();
        try {
            Audit::record($action, null, null, 'system', null, null, $metadata);
            $this->fail("Accepted: {$message}");
        } catch (InvalidArgumentException) {
            $this->assertSame($before, AuditEvent::count(), $message);
        }
    }
}
