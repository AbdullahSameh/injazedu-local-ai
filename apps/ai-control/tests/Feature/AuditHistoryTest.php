<?php

namespace Tests\Feature;

use App\Filament\Pages\AuditHistory;
use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantFeature;
use App\Models\TenantRole;
use App\Models\User;
use App\Services\MetaAppService;
use App\Support\Audit;
use App\Support\AuditSentence;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsAuditEvents;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.2 T1024 (FR-1002, FR-1006, FR-1008, SC-1003–SC-1005; contracts/audit-history.md G2, G3, W2, W3, F3, N2, N3): an
 * organisation's own history, with nothing of anyone else's. `audit_events` has no scope, so what keeps it apart is
 * `AuditEvent::scopeForOrganisation()`, and this test.
 */
class AuditHistoryTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsAuditEvents;
    use SeedsChannels;
    use SignsIn;

    private const ADDRESS = '/admin/injazedu/audit-history';

    /** The names that an organisation's page must never carry. */
    private User $outsider;

    private User $superAdmin;

    protected function setUp(): void
    {
        parent::setUp();
        $this->outsider = $this->person('Outsider Name');
        $this->superAdmin = $this->person('Hidden Super Admin');
        $this->superAdmin->forceFill(['is_super_admin' => true])->saveOrFail();
    }

    private function member(string $name, string $role = 'agent', ?Tenant $tenant = null): User
    {
        $user = $this->person($name);
        $this->addMember($tenant ?? $this->tenant(), $user, $role);

        return $user;
    }

    private function owner(?Tenant $tenant = null): User
    {
        return $this->openPanel($this->member('Olfat Owner', 'owner', $tenant), $tenant ?? $this->tenant());
    }

    private function page(): Testable
    {
        return Livewire::test(AuditHistory::class);
    }

    /** One event of each kind in an organisation, with another organisation's people and a super admin in them. */
    private function oneOfEachKind(Tenant $tenant): void
    {
        foreach (Audit::actions() as $action) {
            $metadata = [];
            foreach (Audit::schemaOf($action) as $key => $kind) {
                $metadata[$key] = match (true) {
                    str_ends_with($key, 'user_id') => $this->outsider->id,
                    // Amended by DE-M1a (2026-12-25), FR-1128: the kind `number`.
                    in_array($kind, ['id', 'number'], true) => 1,
                    $kind === 'bool' => true,
                    $kind === 'level' => 2,
                    $kind === 'status' => 'active',
                    $kind === 'panel' => 'admin',
                    $kind === 'feature' => 'telegram_moderation',
                    $kind === 'method' => 'app',
                    $kind === 'scope' => 'own',
                    $kind === 'keys' => ['alerts.view'],
                    // Amended by PF-M4b (2026-12-28), FR-1439.
                    $kind === 'fingerprint' => '0a1b2c3d',
                    $kind === 'secret_kind' => 'access_token',
                    $kind === 'reader' => 'worker',
                    // Amended by CM-M2 (2026-12-30), FR-1558: 023 contracts/channels-panel.md H3.
                    $kind === 'reason' => 'token_invalid',
                    $kind === 'message_kind' => 'text',
                    // Amended by CM-M3 (2027-01-01), FR-1647: 024 contracts/inbox-page.md H3.
                    $kind === 'document_kind' => 'identity_document',
                    $kind === 'stop' => 'offers',
                };
            }
            $this->event($action, $tenant, $this->superAdmin, $metadata, 'user', $this->outsider->id);
        }
    }

    public function test_the_owner_an_admin_and_a_role_with_the_permission_read_it(): void
    {
        $this->owner();
        $this->get(self::ADDRESS)->assertOk()->assertSee('Audit history');
        $this->signInAsModerator();
        $this->get(self::ADDRESS)->assertOk();
        $this->signInWith(['audit.view']);
        $this->get(self::ADDRESS)->assertOk();
        $this->get('/admin/injazedu')->assertOk()->assertSee('/admin/injazedu/audit-history');
    }

    public function test_a_member_without_the_permission_is_refused_and_does_not_see_the_menu_item(): void
    {
        $this->signInWith(['alerts.view', 'members.manage']);
        $this->get(self::ADDRESS)->assertForbidden();
        $this->page()->assertForbidden();
        $this->get('/admin/injazedu')->assertOk()->assertDontSee('audit-history');
    }

    public function test_the_list_is_exactly_the_organisations_events(): void
    {
        $this->oneOfEachKind($this->tenant('leakage-two'));
        $this->event('sign_in.succeeded', null, $this->superAdmin);
        $this->event('feature.switched', null, $this->superAdmin, ['feature' => 'telegram_moderation', 'enabled' => false]);
        $before = AuditEvent::where('tenant_id', $this->tenant()->id)->count();
        $this->owner();
        $mine = [
            $this->event('tenant.updated', $this->tenant(), $this->superAdmin, ['name' => true], at: '2999-01-01 10:00:00+03'),
            $this->event('tenant.updated', $this->tenant(), $this->superAdmin, ['name' => true], at: '2999-01-01 11:00:00+03'),
        ];

        $this->page()->assertCountTableRecords($before + 2)->assertCanSeeTableRecords(array_reverse($mine), inOrder: true);
        $this->assertSame(
            AuditEvent::where('tenant_id', $this->tenant()->id)->pluck('id')->sort()->values()->all(),
            AuditEvent::query()->forOrganisation($this->tenant())->pluck('id')->sort()->values()->all(),
        );
    }

    /** SC-1003: whatever kind of event it is, no name of a person without a membership row is anywhere in the page. */
    public function test_people_without_a_membership_and_server_commands_are_the_platform(): void
    {
        $this->owner();
        $byAdmin = $this->event('tenant.updated', $this->tenant(), $this->superAdmin, ['name' => true]);
        $byCommand = $this->event('ownership.named', $this->tenant(), null, ['user_id' => $this->outsider->id], kind: 'system');
        $this->page()
            ->assertTableColumnStateSet('who', 'Platform', $byAdmin)
            ->assertTableColumnStateSet('who', 'Platform', $byCommand)
            ->assertTableColumnStateSet('what', 'Named Platform as the owner', $byCommand);

        $this->oneOfEachKind($this->tenant());
        foreach ([self::ADDRESS, self::ADDRESS.'?page=2'] as $address) {
            $html = $this->get($address)->assertOk()->getContent();
            foreach (['Outsider Name', 'Hidden Super Admin', $this->outsider->email, $this->superAdmin->email, 'Server command'] as $hidden) {
                $this->assertStringNotContainsString($hidden, $html, "{$hidden} at {$address}");
            }
        }
    }

    public function test_a_member_who_left_and_a_super_admin_who_is_a_member_are_named(): void
    {
        $left = $this->member('Rana Left');
        $left->memberships()->where('tenant_id', $this->tenant()->id)->update(['status' => 'ended', 'ended_at' => now()]);
        $this->addMember($this->tenant(), $this->superAdmin, 'agent');
        $this->owner();

        $byLeft = $this->event('tenant.updated', $this->tenant(), $left);
        $bySuperAdmin = $this->event('tenant.updated', $this->tenant(), $this->superAdmin);

        $this->page()
            ->assertTableColumnStateSet('who', "\u{2068}Rana Left\u{2069}", $byLeft)
            ->assertTableColumnStateSet('who', "\u{2068}Hidden Super Admin\u{2069}", $bySuperAdmin);
    }

    public function test_another_organisations_role_is_only_a_number(): void
    {
        $second = $this->tenant('leakage-two');
        $role = TenantRole::withoutEvents(fn () => TenantRole::forceCreate(['tenant_id' => $second->id, 'name' => 'Foreign Role']));
        $member = $this->member('Rana Member');
        $this->owner();
        $event = $this->event('membership.created', $this->tenant(), $member, ['user_id' => $member->id, 'role_id' => $role->id]);

        $this->page()->assertTableColumnStateSet('what', "Added \u{2068}Rana Member\u{2069} as #{$role->id}", $event)->assertDontSee('Foreign Role');
    }

    /** PF-M4b T1448 (H2, H5): a platform app has its name in the events of an organisation that got it, and in no other's. */
    public function test_the_name_of_a_platform_app_is_for_those_who_got_it(): void
    {
        $second = $this->tenant('leakage-two');
        $shared = $this->app_(null, $this->superAdmin, 'Shared app');
        $foreign = $this->app_($second, $this->superAdmin, 'Foreign app');
        $theirs = $this->account($this->superAdmin, $second, $foreign, 'Foreign account');
        app(MetaAppService::class)->give($this->superAdmin, $shared, $this->tenant());
        $given = AuditEvent::where('action', 'meta_app.given')->latest('id')->first();
        $this->owner();
        $this->page()->assertTableColumnStateSet('what', "Given the Meta app \u{2068}Shared app\u{2069}", $given)
            ->assertTableColumnStateSet('who', 'Platform', $given)->filterTable('kind', 'channels')->assertCanSeeTableRecords([$given]);
        // After it is withdrawn, the history still says which app it was.
        app(MetaAppService::class)->withdraw($this->superAdmin, $shared, $this->tenant());
        $withdrawn = AuditEvent::where('action', 'meta_app.withdrawn')->latest('id')->first();
        $this->page()->assertTableColumnStateSet('what', "Withdrew the Meta app \u{2068}Shared app\u{2069}", $withdrawn);
        // An id of something that is not this organisation's stays a number.
        $forged = $this->event('whatsapp_connection.added', $this->tenant(), $this->superAdmin, ['account_id' => $theirs->id, 'app_id' => $foreign->id]);
        $this->page()->assertTableColumnStateSet('what', "Connected the WhatsApp account #{$theirs->id} through #{$foreign->id}", $forged)
            ->assertDontSee('Foreign app')->assertDontSee('Foreign account');
        // The other organisation has never seen the shared one.
        $this->openPanel($this->member('Second Owner', 'owner', $second), $second);
        $this->page()->assertDontSee('Shared app')->assertSee('Foreign app');
    }

    public function test_the_person_filter_offers_the_organisations_people_and_a_forged_one_matches_nothing(): void
    {
        $member = $this->member('Rana Member');
        $foreign = $this->member('Foreign Member', 'agent', $this->tenant('leakage-two'));
        $owner = $this->owner();
        $theirs = $this->event('tenant.updated', $this->tenant(), $member, ['name' => true]);
        $bySuperAdmin = $this->event('tenant.updated', $this->tenant(), $this->superAdmin, ['name' => true]);

        $offered = $this->page()->instance()->getTable()->getFilter('person')->getFormField()->getOptions();
        $this->assertSame("\u{2068}Rana Member\u{2069} (#{$member->id})", $offered[$member->id]);
        $this->assertArrayHasKey($owner->id, $offered);
        foreach ([$foreign, $this->superAdmin, $this->outsider] as $other) {
            $this->assertArrayNotHasKey($other->id, $offered);
        }

        $this->page()->filterTable('person', $member->id)->assertCanSeeTableRecords([$theirs])->assertCanNotSeeTableRecords([$bySuperAdmin]);
        // F3, F45: a super admin's id would otherwise tell which of "Platform"'s events were theirs.
        foreach ([$foreign, $this->superAdmin, $this->outsider] as $other) {
            $page = $this->page()->set('tableFilters.person.value', $other->id)->assertCountTableRecords(0);
            $this->assertStringNotContainsString($other->name, $page->html());
        }
    }

    public function test_the_kinds_offered_are_those_an_organisation_can_have(): void
    {
        $this->owner();
        $offered = $this->page()->instance()->getTable()->getFilter('kind')->getFormField()->getOptions();
        // Amended by DE-M1a (2026-12-25), FR-1128: a label round belongs to its organisation.
        // Amended by PF-M4b (2026-12-28), FR-1439: and so do its channels.
        // Amended by CM-M3 (2027-01-01), FR-1647: and its inbox.
        $this->assertSame(['Organisations', 'Roles', 'Members', 'Features', 'Sign-in security', 'Labelling', 'Channels', 'Inbox'], array_values($offered));
        $this->assertSame(AuditSentence::ORGANISATION_GROUPS, array_keys($offered));
    }

    public function test_a_forged_organisation_filter_and_a_forged_page_show_nothing_of_another_organisation(): void
    {
        $second = $this->tenant('leakage-two');
        $foreign = $this->event('tenant.updated', $second, $this->superAdmin, ['name' => true]);
        $this->owner();

        $this->assertNull($this->page()->instance()->getTable()->getFilter('organisation', withHidden: true));
        $this->page()
            ->set('tableFilters.organisation.value', $second->id)->assertCanNotSeeTableRecords([$foreign])
            ->set('tableFilters.kind.value', 'accounts')->assertCanNotSeeTableRecords([$foreign])
            ->set('paginators.page', 9_999)->assertCanNotSeeTableRecords([$foreign])
            ->assertTableColumnDoesNotExist('organisation');
        $this->get('/admin/leakage-two/audit-history')->assertNotFound();
    }

    public function test_it_needs_no_feature_and_works_in_a_test_organisation(): void
    {
        TenantFeature::query()->where('tenant_id', $this->tenant()->id)->update(['enabled' => false]);
        $this->owner();
        $this->get(self::ADDRESS)->assertOk();

        $second = $this->tenant('leakage-two');
        $event = $this->event('tenant.updated', $second, $this->superAdmin, ['name' => true]);
        $this->owner($second);
        $this->get('/admin/leakage-two/audit-history')->assertOk();
        $this->page()->assertCanSeeTableRecords([$event]);
    }

    public function test_reading_it_writes_nothing_and_offers_no_action(): void
    {
        $this->owner();
        $this->event('tenant.updated', $this->tenant(), $this->superAdmin);
        $last = AuditEvent::max('id');
        $page = $this->page()->instance();

        $this->assertSame([], $page->getCachedHeaderActions());
        $this->assertSame([], $page->getTable()->getFlatActions());
        $this->assertSame([], $page->getTable()->getFlatBulkActions());
        $this->assertSame($last, AuditEvent::max('id'));
    }
}
