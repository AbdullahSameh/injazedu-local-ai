<?php

namespace Tests\Feature;

use App\Filament\Resources\Organisations\Pages\CreateOrganisation;
use App\Filament\Resources\Organisations\Pages\EditOrganisation;
use App\Filament\Resources\Organisations\Pages\ListOrganisations;
use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use App\Services\OrganisationRefused;
use App\Services\OrganisationService;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Livewire;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T937 (FR-913, FR-914, P4, P5): the Organisations screen, as the super admin and as nobody else.
 */
class OrganisationsScreenTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    private int $lastEvent;

    protected function setUp(): void
    {
        parent::setUp();
        $this->lastEvent = AuditEvent::max('id') ?? 0;
    }

    private function slug(): string
    {
        return 'test-'.bin2hex(random_bytes(5));
    }

    /** @return list<AuditEvent> */
    private function events(string $action): array
    {
        return AuditEvent::where('id', '>', $this->lastEvent)->where('action', $action)->orderBy('id')->get()->all();
    }

    private function createOrganisation(array $form = []): Tenant
    {
        $slug = $this->slug();
        Livewire::test(CreateOrganisation::class)
            ->fillForm([...['name' => 'Test school', 'slug' => $slug, 'default_locale' => 'en', 'timezone' => 'Europe/London'], ...$form])
            ->call('create')->assertHasNoFormErrors();

        return Tenant::where('slug', $slug)->sole();
    }

    public function test_a_test_organisation_starts_with_its_roles_and_no_members(): void
    {
        $me = $this->signInAsSuperAdmin();

        $tenant = $this->createOrganisation();

        $this->assertTrue($tenant->is_synthetic);
        $this->assertSame('active', $tenant->status);
        $this->assertSame('en', $tenant->default_locale);
        $this->assertSame('Europe/London', $tenant->timezone);
        $this->assertEqualsCanonicalizing(['owner', 'admin', 'agent', 'telegram_moderator'], $tenant->roles()->pluck('template')->all());
        $this->assertSame(0, TenantMembership::where('tenant_id', $tenant->id)->count());
        $this->assertSame(2, (int) $tenant->securitySettings()->value('platform_min_level'));
        $event = $this->events('tenant.created')[0] ?? $this->fail('No event.');
        $this->assertCount(1, $this->events('tenant.created'));
        $this->assertSame($tenant->id, $event->tenant_id);
        $this->assertSame($me->id, $event->actor_user_id);
        $this->assertSame('tenant', $event->subject_type);
        $this->assertSame($tenant->id, $event->subject_id);
        $this->assertEquals(['synthetic' => true], $event->metadata);
    }

    public function test_a_real_organisation_is_refused_with_a_clear_message_by_the_form_and_the_service(): void
    {
        $me = $this->signInAsSuperAdmin();
        $slug = $this->slug();
        $before = Tenant::count();

        Livewire::test(CreateOrganisation::class)
            ->fillForm(['name' => 'Real school', 'slug' => $slug, 'default_locale' => 'ar', 'timezone' => 'Asia/Riyadh', 'is_synthetic' => false])
            ->call('create')
            ->assertHasFormErrors(['is_synthetic'])
            ->assertSee('row-level security');

        try {
            app(OrganisationService::class)->create($me, $slug, 'Real school', 'ar', 'Asia/Riyadh', false);
            $this->fail('A real organisation was created.');
        } catch (OrganisationRefused $e) {
            $this->assertStringContainsString('row-level security', $e->getMessage());
            $this->assertSame('is_synthetic', $e->field);
        }
        $this->assertSame($before, Tenant::count());
        $this->assertSame([], $this->events('tenant.created'));
    }

    public function test_a_reserved_or_used_address_and_a_bad_shape_are_refused_with_a_message(): void
    {
        $this->signInAsSuperAdmin();
        $before = Tenant::count();

        foreach (['settings', 'admin', 'roles', 'injazedu'] as $slug) {
            Livewire::test(CreateOrganisation::class)
                ->fillForm(['name' => 'X school', 'slug' => $slug, 'default_locale' => 'ar', 'timezone' => 'Asia/Riyadh'])
                ->call('create')->assertHasFormErrors(['slug']);
        }
        foreach (['Bad Slug', 'ab', 'a--b', '-ab'] as $slug) {
            Livewire::test(CreateOrganisation::class)
                ->fillForm(['name' => 'X school', 'slug' => $slug, 'default_locale' => 'ar', 'timezone' => 'Asia/Riyadh'])
                ->call('create')->assertHasFormErrors(['slug']);
        }
        $this->assertSame($before, Tenant::count());
    }

    public function test_the_service_turns_each_database_refusal_into_a_message(): void
    {
        $me = $this->signInAsSuperAdmin();
        $service = app(OrganisationService::class);

        foreach (['settings' => 'reserved', 'injazedu' => 'already used', 'Bad Slug' => 'lowercase'] as $slug => $word) {
            try {
                $service->create($me, $slug, 'X school', 'ar', 'Asia/Riyadh', true);
                $this->fail("{$slug} was accepted.");
            } catch (OrganisationRefused $e) {
                $this->assertStringContainsString($word, $e->getMessage());
                $this->assertSame('slug', $e->field);
            }
        }
        try {
            $service->create($me, $this->slug(), 'X school', 'ar', 'Not/AZone', true);
            $this->fail('An unknown time zone was accepted.');
        } catch (OrganisationRefused $e) {
            $this->assertSame('timezone', $e->field);
        }
        $this->assertSame([], $this->events('tenant.created'));
    }

    public function test_rename_language_and_time_zone_are_audited_as_what_changed_and_the_address_never_does(): void
    {
        $me = $this->signInAsSuperAdmin();
        $tenant = $this->createOrganisation();
        $this->lastEvent = AuditEvent::max('id');

        Livewire::test(EditOrganisation::class, ['record' => $tenant->getRouteKey()])
            ->fillForm(['name' => 'Renamed school', 'default_locale' => 'ar'])
            ->set('data.slug', 'forged-address')
            ->call('save')->assertHasNoFormErrors();

        $fresh = $tenant->fresh();
        $this->assertSame('Renamed school', $fresh->name);
        $this->assertSame('ar', $fresh->default_locale);
        $this->assertSame('Europe/London', $fresh->timezone);
        $this->assertSame($tenant->slug, $fresh->slug);
        $event = $this->events('tenant.updated')[0] ?? $this->fail('No event.');
        $this->assertEquals(['name' => true, 'default_locale' => true], $event->metadata);
        $this->assertSame($me->id, $event->actor_user_id);

        // Saving without a change writes nothing.
        Livewire::test(EditOrganisation::class, ['record' => $tenant->getRouteKey()])->call('save')->assertHasNoFormErrors();
        $this->assertCount(1, $this->events('tenant.updated'));
    }

    public function test_suspending_refuses_the_members_on_their_next_request_and_reactivating_readmits_them(): void
    {
        $this->signInAsSuperAdmin();
        $tenant = $this->tenant('leakage-two');
        $member = User::factory()->create();
        $this->addMember($tenant, $member, 'admin');

        $this->actingAs($member)->get('/admin/leakage-two')->assertOk();

        $this->actingAs($this->signInAsSuperAdmin());
        Livewire::test(ListOrganisations::class)
            ->callTableAction('suspend', $tenant)
            ->assertHasNoTableActionErrors();
        $this->assertSame('suspended', $tenant->fresh()->status);

        $this->actingAs($member)->get('/admin/leakage-two')->assertNotFound();
        $this->get('/admin')->assertForbidden();

        $this->actingAs($this->signInAsSuperAdmin());
        Livewire::test(ListOrganisations::class)->callTableAction('reactivate', $tenant->fresh());
        $this->assertSame('active', $tenant->fresh()->status);
        $this->actingAs($member)->get('/admin/leakage-two')->assertOk();

        $events = $this->events('tenant.status_changed');
        $this->assertCount(2, $events);
        $this->assertEquals(['from' => 'active', 'to' => 'suspended'], $events[0]->metadata);
        $this->assertEquals(['from' => 'suspended', 'to' => 'active'], $events[1]->metadata);
        $this->assertSame($tenant->id, $events[0]->tenant_id);
    }

    public function test_suspending_asks_first_and_shows_the_number_of_members(): void
    {
        $this->signInAsSuperAdmin();
        $injazedu = $this->tenant();
        $this->addMember($injazedu, User::factory()->create(), 'agent');
        $this->addMember($injazedu, User::factory()->create(), 'admin');
        $count = TenantMembership::where('tenant_id', $injazedu->id)->where('status', 'active')->count();
        $this->assertGreaterThanOrEqual(2, $count);

        $list = Livewire::test(ListOrganisations::class)->mountTableAction('suspend', $injazedu);

        $action = $list->instance()->getMountedAction();
        $this->assertNotNull($action, 'The confirmation did not open.');
        $this->assertTrue($action->isConfirmationRequired());
        $this->assertStringContainsString("{$count} active members", (string) $action->getModalDescription());
        $this->assertSame('active', $injazedu->fresh()->status, 'Opening the confirmation changes nothing.');
        $this->assertSame([], $this->events('tenant.status_changed'));
    }

    public function test_the_list_shows_the_owner_and_the_members_of_every_organisation(): void
    {
        $this->signInAsSuperAdmin();
        $tenant = $this->createOrganisation();
        $owner = User::factory()->create(['name' => 'Owner Person']);
        $this->addMember($tenant, $owner, 'owner');
        $this->addMember($tenant, User::factory()->create(), 'agent');
        $ended = $this->addMember($tenant, User::factory()->create(), 'agent');
        $ended->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();

        Livewire::test(ListOrganisations::class)
            ->assertCanSeeTableRecords(Tenant::whereIn('id', [$tenant->id, $this->tenant()->id])->get())
            ->assertTableColumnStateSet('active_members', 2, $tenant)
            ->assertTableColumnStateSet('owner_name', 'Owner Person', $tenant)
            ->assertTableColumnStateSet('is_synthetic', true, $tenant);
    }

    public function test_there_is_no_delete_and_nobody_else_may_open_the_screen_or_use_the_service(): void
    {
        $me = $this->signInAsSuperAdmin();
        $tenant = $this->createOrganisation();

        Livewire::test(ListOrganisations::class)
            ->assertTableActionDoesNotExist('delete', record: $tenant)
            ->assertTableBulkActionDoesNotExist('delete');
        Livewire::test(EditOrganisation::class, ['record' => $tenant->getRouteKey()])->assertActionDoesNotExist('delete');

        $admin = $this->signInAsModerator();
        Livewire::test(ListOrganisations::class)->assertForbidden();
        Livewire::test(CreateOrganisation::class)->assertForbidden();
        $this->get('/admin/injazedu/organisations')->assertForbidden();
        foreach ([fn () => app(OrganisationService::class)->suspend($admin, $tenant),
            fn () => app(OrganisationService::class)->create($admin, $this->slug(), 'X', 'ar', 'Asia/Riyadh', true)] as $call) {
            try {
                $call();
                $this->fail('A non super admin changed an organisation.');
            } catch (OrganisationRefused) {
                $this->addToAssertionCount(1);
            }
        }
        $this->assertSame('active', $tenant->fresh()->status);
        $this->assertNotNull($me);
    }
}
