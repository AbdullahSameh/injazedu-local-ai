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
     */
    private const VOCABULARY = [
        'sign_in.succeeded', 'sign_in.failed', 'sign_in.locked', 'sign_in.unlocked', 'mfa.enrolled', 'mfa.disabled',
        'mfa.reset', 'password.changed', 'tenant.created', 'tenant.updated', 'tenant.status_changed', 'tenant.opened',
        'super_admin.given', 'super_admin.removed', 'role.created', 'role.changed', 'role.reset', 'role.archived',
        'membership.created', 'membership.ended', 'membership.role_changed', 'ownership.named', 'ownership.transferred',
        'feature.switched', 'sign_in_method.switched', 'sign_in_minimum.changed', 'mail_test.sent', 'mail_test.confirmed',
        'user.created', 'user.updated', 'label_round.started', 'label_round.closed',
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
    ];

    private const BAD = [
        'person@example.test', 'First Last', 'owner', 'Admin', 'Support team', '127.0.0.1', '', 1.5, ['x'], null, 'free text',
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
