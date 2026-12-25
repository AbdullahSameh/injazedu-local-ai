<?php

namespace Tests\Feature;

use App\Filament\Pages\SystemAuditHistory;
use App\Models\AuditEvent;
use App\Models\TenantRole;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use Tests\Feature\Concerns\SeedsAuditEvents;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.2 T1021 (FR-1001, FR-1003, FR-1005–FR-1009, SC-1001, SC-1004; contracts/audit-history.md G1, G3, G5, W1, F1, F2,
 * F4–F6). Who may open the page, by address and by update, is in `PermissionMatrixTest`; an owner is refused here too.
 */
class SystemAuditHistoryTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsAuditEvents;
    use SignsIn;

    private const ADDRESS = '/admin/injazedu/system-audit-history';

    private User $superAdmin;

    protected function setUp(): void
    {
        parent::setUp();
        $this->superAdmin = $this->signInAsSuperAdmin();
    }

    private function page(): Testable
    {
        return Livewire::test(SystemAuditHistory::class);
    }

    public function test_every_organisations_events_and_those_of_none_are_listed_newest_first(): void
    {
        $second = $this->tenant('leakage-two');
        $first = $this->event('tenant.opened', $this->tenant(), $this->superAdmin);
        $other = $this->event('tenant.opened', $second, $this->superAdmin);
        $none = $this->event('mail_test.sent', null, $this->superAdmin);

        $this->page()
            ->assertCanSeeTableRecords([$none, $other, $first], inOrder: true)
            ->assertTableColumnStateSet('organisation', "\u{2068}{$second->name}\u{2069}", $other)
            ->assertTableColumnStateSet('organisation', '—', $none)
            ->assertTableColumnStateSet('what', 'Sent a test email', $none);
    }

    public function test_a_role_of_an_organisation_that_is_not_open_is_named(): void
    {
        $second = $this->tenant('leakage-two');
        $role = TenantRole::withoutEvents(fn () => TenantRole::forceCreate(['tenant_id' => $second->id, 'name' => 'Night desk']));
        $event = $this->event('role.created', $second, $this->superAdmin, ['added' => ['alerts.view']], 'role', $role->id);

        $this->page()
            ->assertTableColumnStateSet('what', "Created the role \u{2068}Night desk\u{2069}", $event)
            ->assertSee('Added: See alerts');
    }

    public function test_who_is_a_person_a_server_command_or_nobody(): void
    {
        $person = $this->person('Leila Haddad');
        $byPerson = $this->event('mail_test.sent', null, $person);
        $byCommand = $this->event('mfa.reset', null, null, [], 'user', $person->id, 'system');
        $byNobody = $this->event('sign_in.failed', null, null, ['panel' => 'admin']);

        $this->page()
            ->assertTableColumnStateSet('who', "\u{2068}Leila Haddad\u{2069}", $byPerson)
            ->assertTableColumnStateSet('who', 'Server command', $byCommand)
            ->assertTableColumnStateSet('who', '—', $byNobody);
    }

    public function test_the_organisation_filter(): void
    {
        $second = $this->tenant('leakage-two');
        $first = $this->event('tenant.opened', $this->tenant(), $this->superAdmin);
        $other = $this->event('tenant.opened', $second, $this->superAdmin);
        $none = $this->event('mail_test.sent', null, $this->superAdmin);

        $this->page()->filterTable('organisation', $second->id)->assertCanSeeTableRecords([$other])->assertCanNotSeeTableRecords([$first, $none]);
        $this->page()->filterTable('organisation', 'none')->assertCanSeeTableRecords([$none])->assertCanNotSeeTableRecords([$first, $other]);
    }

    public function test_the_person_filter_finds_what_they_did_and_what_was_done_to_them(): void
    {
        $person = $this->person('Leila Haddad');
        $other = $this->person('Someone Else');
        $org = $this->tenant();
        $theirs = [
            $this->event('mail_test.sent', null, $person),
            $this->event('user.created', null, $other, [], 'user', $person->id),
            $this->event('ownership.named', $org, $other, ['user_id' => $person->id]),
            $this->event('ownership.transferred', $org, $other, ['from_user_id' => $person->id, 'to_user_id' => $other->id]),
            $this->event('ownership.transferred', $org, $other, ['from_user_id' => $other->id, 'to_user_id' => $person->id]),
        ];
        $not = [
            $this->event('mail_test.sent', null, $other),
            // The same number, but it is an organisation's, a membership's or a role's.
            $this->event('tenant.opened', $org, $other, [], 'tenant', $person->id),
            $this->event('membership.ended', $org, $other, ['user_id' => $other->id, 'role_id' => $person->id], 'membership', $person->id),
        ];

        $this->page()->filterTable('person', $person->id)
            ->assertCanSeeTableRecords($theirs)->assertCanNotSeeTableRecords($not)->assertCountTableRecords(count($theirs));
    }

    public function test_people_are_searched_by_name_and_told_apart_by_number(): void
    {
        $one = $this->person('Mona Twin');
        $two = $this->person('Mona Twin');
        $field = $this->page()->instance()->getTable()->getFilter('person')->getFormField();

        $this->assertSame([
            $one->id => "\u{2068}Mona Twin\u{2069} (#{$one->id})",
            $two->id => "\u{2068}Mona Twin\u{2069} (#{$two->id})",
        ], $field->getSearchResults('mona tw'));
        $this->assertSame([], $field->getSearchResults(explode('@', $one->email)[0]), 'an address finds nobody');
        $this->assertSame([], $field->getSearchResults('%twin%x'), 'a wildcard is an ordinary character');
    }

    public function test_the_kind_filter_and_all_filters_together(): void
    {
        $person = $this->person('Leila Haddad');
        $org = $this->tenant();
        $wanted = $this->event('tenant.opened', $org, $person, at: '2026-11-10 09:00:00+03');
        $others = [
            $this->event('tenant.opened', $org, $person, at: '2026-11-12 09:00:00+03'),
            $this->event('tenant.opened', $org, $this->superAdmin, at: '2026-11-10 09:00:00+03'),
            $this->event('tenant.opened', $this->tenant('leakage-two'), $person, at: '2026-11-10 09:00:00+03'),
            $this->event('sign_in.succeeded', null, $person, at: '2026-11-10 09:00:00+03'),
        ];

        $this->page()->filterTable('kind', 'sign_in')->assertCanSeeTableRecords([$others[3]])->assertCanNotSeeTableRecords([$wanted]);
        $this->page()->filterTable('kind', 'made_up')->assertCountTableRecords(0);
        $this->page()
            ->filterTable('organisation', $org->id)->filterTable('person', $person->id)->filterTable('kind', 'organisations')
            ->filterTable('days', ['from' => '2026-11-10', 'until' => '2026-11-10'])
            ->assertCanSeeTableRecords([$wanted])->assertCanNotSeeTableRecords($others)->assertCountTableRecords(1);
    }

    public function test_the_days_are_riyadh_days_and_both_are_included(): void
    {
        $at = fn (string $time) => $this->event('mail_test.sent', null, $this->superAdmin, at: $time);
        $before = $at('2026-11-09 23:59:59+03');
        $first = $at('2026-11-10 00:00:00+03');
        $last = $at('2026-11-11 23:59:59+03');
        $after = $at('2026-11-12 00:00:00+03');

        $this->page()->filterTable('days', ['from' => '2026-11-10', 'until' => '2026-11-11'])
            ->assertCanSeeTableRecords([$last, $first], inOrder: true)->assertCanNotSeeTableRecords([$before, $after]);
        $this->page()->filterTable('days', ['from' => '2026-11-12'])->assertCanSeeTableRecords([$after])->assertCanNotSeeTableRecords([$last]);
    }

    public function test_no_address_and_no_raw_metadata_is_on_the_page(): void
    {
        $person = $this->person('Leila Haddad');
        $this->event('user.updated', null, $person, ['email' => true, 'name' => false], 'user', $person->id);
        $this->event('sign_in.failed', null, null, ['panel' => 'admin'], 'user', $person->id);
        AuditEvent::forceCreate(['actor_kind' => 'system', 'action' => 'probe.planted', 'metadata' => (object) ['note' => 'planted-note@example.test']]);

        $html = $this->get(self::ADDRESS)->assertOk()->getContent();
        $text = $this->textOf($html);
        $this->assertStringContainsString("Changed the email address of \u{2068}Leila Haddad\u{2069}", $text);
        $this->assertStringContainsString('probe.planted', $text);
        foreach ([$person->email, 'planted-note', 'hidden-'] as $hidden) {
            $this->assertStringNotContainsString($hidden, $html, $hidden);
        }
        // The keys of the metadata are not shown either.
        $this->assertDoesNotMatchRegularExpression('~\b(note|panel|email)\b *[:=]~', $text);
    }

    public function test_the_page_shows_25_events_and_says_when_there_is_none(): void
    {
        for ($i = 0; $i < 30; $i++) {
            $this->event('mail_test.sent', null, $this->superAdmin);
        }
        $page = $this->page();
        $this->assertCount(25, $page->instance()->getTableRecords()->items());
        $page->filterTable('days', ['from' => '2999-01-01'])->assertCountTableRecords(0)->assertSee('Nothing recorded yet');
    }

    public function test_there_is_no_action_on_the_page_and_reading_it_writes_nothing(): void
    {
        $this->event('mail_test.sent', null, $this->superAdmin);
        $last = AuditEvent::max('id');
        $page = $this->page()->instance();

        $this->assertSame([], $page->getCachedHeaderActions());
        $this->assertSame([], $page->getTable()->getFlatActions());
        $this->assertSame([], $page->getTable()->getFlatBulkActions());
        $this->assertSame($last, AuditEvent::max('id'));
    }

    public function test_an_owner_is_refused_and_does_not_see_the_menu_item(): void
    {
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $this->openPanel($owner, $this->tenant());

        $this->get(self::ADDRESS)->assertForbidden();
        $this->page()->assertForbidden();
        $this->get('/admin/injazedu')->assertOk()->assertDontSee('system-audit-history');
    }
}
