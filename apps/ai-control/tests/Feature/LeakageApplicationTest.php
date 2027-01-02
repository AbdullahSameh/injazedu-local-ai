<?php

namespace Tests\Feature;

use App\Filament\Pages\Alerts;
use App\Filament\Pages\AuditHistory;
use App\Filament\Pages\ChannelNumberDetails;
use App\Filament\Pages\WhatsappAccountDetails;
use App\Filament\Pages\Channels;
use App\Filament\Pages\ClassificationAccuracy;
use App\Filament\Pages\Home;
use App\Filament\Pages\Inbox;
use App\Filament\Pages\Labelling;
use App\Filament\Pages\LabelRoundDetails;
use App\Filament\Pages\LabelRounds;
use App\Filament\Pages\LiveAttentionQueue;
use App\Filament\Pages\PossibleViolations;
use App\Filament\Resources\AlertRules\Pages\ListAlertRules;
use App\Filament\Resources\Incidents\Pages\ListIncidents;
use App\Filament\Resources\Moderators\Pages\ListModerators;
use App\Filament\Resources\TelegramChats\Pages\ListTelegramChats;
use App\Filament\Resources\Members\Pages\ListMembers;
use App\Filament\Resources\Roles\Pages\ListRoles;
use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantRole;
use App\Models\MetaQuestion;
use App\Models\User;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Support\Audit;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Testing\TestResponse;
use Livewire\Livewire;
use Livewire\Mechanisms\HandleComponents\Checksum;
use Tests\Feature\Concerns\SeedsAttachments;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsLabelRounds;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * The leakage suite's application layer, PHP side (PF-M3 FR-831, SC-807; multi-tenant §13 item 3).
 * A member of tenant 1 never reaches the synthetic tenant `leakage-two` through an address, a Livewire
 * update, a forged record id or the tenant menu. Every request here is a real HTTP request, so the
 * panel's middleware runs. Items 2, 4, 6, 7 and 8 are in apps/ai-api/tests/platform/test_leakage_application.py.
 *
 * G3: each later /admin screen adds its address to PAGES and its forged-id case here.
 *
 * Amended by PF-M3.1 (2026-12-20), FR-953: the role permission screen is gone (T912). Its forged-key case returns
 * with the Roles screen (T944, T945).
 *
 * Amended by PF-M3.1 (2026-12-20), A1, A5, N6. Home and Members moved to the admin panel.
 *
 * Extended by PF-M3.1 (2026-12-20), T949, FR-954, R10: the Roles screen is in PAGES, and a reset or an archive that names
 * the other organisation's role mounts nothing and changes nothing. This is the forged-key case of the removed role
 * permission screen, for roles.
 *
 * Extended by PF-M3.2 (2026-12-24), T1026: the organisation's Audit history is in PAGES, and an update that names the other
 * organisation, its person or its events shows none of them.
 *
 * Extended by DE-M1a (2026-12-25), FR-1134: the labelling screens are in PAGES.
 *
 * Extended by PF-M4a (2026-12-27), FR-1320: the other organisation's file, by its number, in both addresses.
 *
 * Extended by PF-M4b (2026-12-28), FR-1437, SC-1409: the Channels page is in PAGES, and an act that names the other organisation's
 * app, address, account, number, connection or token finds nothing.
 *
 * Extended by CM-M2 (2026-12-30), T1571, FR-1557, SC-1514: the pages of one number and one account.
 */
class LeakageApplicationTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsAttachments;
    use SeedsChannels;
    use SeedsLabelRounds;
    use UsesTenancyFixtures;

    /** Every /admin screen: the address after the tenant, and its Livewire component. */
    private const PAGES = [
        'home' => ['', Home::class],
        'members' => ['/members', ListMembers::class],
        'roles' => ['/roles', ListRoles::class],
        // PF-M3.1 T934 (X2, FR-909): the eight moderation screens move under the organisation's address, so the second
        // organisation's address and updates are refused for each of them as well.
        'live attention queue' => ['/live-attention-queue', LiveAttentionQueue::class],
        'incidents' => ['/incidents', ListIncidents::class],
        'possible violations' => ['/possible-violations', PossibleViolations::class],
        'classification accuracy' => ['/classification-accuracy', ClassificationAccuracy::class],
        'alerts' => ['/alerts', Alerts::class],
        'alert rules' => ['/alert-rules', ListAlertRules::class],
        'groups' => ['/telegram-chats', ListTelegramChats::class],
        'moderators' => ['/moderators', ListModerators::class],
        'audit history' => ['/audit-history', AuditHistory::class],
        'labelling' => ['/labelling', Labelling::class],
        'label rounds' => ['/label-rounds', LabelRounds::class],
        'one label round' => ['/label-rounds/1', LabelRoundDetails::class],
        'channels' => ['/channels', Channels::class],
        'inbox' => ['/inbox', Inbox::class], // CM-M3 (2027-01-01), FR-1651; what stands in it is InboxListTest's and InboxConversationTest's
    ];

    private function ownerOfTenantOne(): User
    {
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $this->labelRound('closed'); // round 1, for its own page
        $this->actingAs($owner);

        return $owner;
    }

    /** Mount through Filament so Livewire records the real tenant route in the signed memo. */
    private function snapshotOf(string $suffix, string $component): array
    {
        $html = $this->get("/admin/injazedu{$suffix}")->assertOk()->getContent();
        preg_match_all('/wire:snapshot="([^"]+)"/', $html, $matches);
        foreach ($matches[1] as $encoded) {
            $snapshot = json_decode(htmlspecialchars_decode($encoded, ENT_QUOTES), true, flags: JSON_THROW_ON_ERROR);
            if (app('livewire.factory')->resolveComponentClass($snapshot['memo']['name']) === $component) {
                $this->assertSame("admin/injazedu{$suffix}", $snapshot['memo']['path']);

                return $snapshot;
            }
        }

        $this->fail("Missing {$component} snapshot.");
    }

    private function livewireCall(array $snapshot, string $method, array $params, array $updates = []): TestResponse
    {
        Livewire::flushState();

        return $this->postJson(Livewire::getUpdateUri(), [
            'components' => [[
                'snapshot' => json_encode($snapshot, JSON_THROW_ON_ERROR),
                'updates' => $updates,
                'calls' => $method === '' ? [] : [['path' => '', 'method' => $method, 'params' => $params]],
            ]],
        ], ['X-Livewire' => 'true']);
    }

    /** @return array{0: list<object>, 1: list<object>, 2: int, 3: list<object>} */
    private function tenancyRows(): array
    {
        return [
            DB::table('tenant_memberships')->orderBy('id')->get()->all(),
            DB::table('tenant_role_capabilities')->orderBy('id')->get()->all(),
            AuditEvent::count(),
            DB::table('tenant_roles')->orderBy('id')->get()->all(),
        ];
    }

    public function test_every_address_of_the_other_tenant_is_not_found(): void
    {
        $this->ownerOfTenantOne();
        $this->tenant('leakage-two');

        foreach (self::PAGES as [$suffix]) {
            $this->get("/admin/injazedu{$suffix}")->assertOk();
            $this->get("/admin/leakage-two{$suffix}")->assertNotFound();
            $this->get("/admin/no-such-tenant{$suffix}")->assertNotFound();
        }
    }

    public function test_every_update_naming_the_other_tenant_is_not_found(): void
    {
        $this->ownerOfTenantOne();
        $this->tenant('leakage-two');

        foreach (self::PAGES as $name => [$suffix, $component]) {
            $snapshot = $this->snapshotOf($suffix, $component);
            $this->livewireCall($snapshot, '', [])->assertOk();

            // Reach IdentifyTenant even though a real client cannot re-sign a changed memo.
            foreach (['leakage-two', 'no-such-tenant'] as $slug) {
                $snapshot['memo']['path'] = "admin/{$slug}{$suffix}";
                unset($snapshot['checksum']);
                $snapshot['checksum'] = Checksum::generate($snapshot);
                $this->assertSame(404, $this->livewireCall($snapshot, '', [])->status(), $name);
            }
        }
    }

    /** @return list<string> The action names the returned snapshot holds mounted. */
    private function mountedActions(TestResponse $response): array
    {
        $snapshot = json_decode($response->assertOk()->json('components.0.snapshot'), true, flags: JSON_THROW_ON_ERROR);

        // Livewire dehydrates each array as [value, metadata].
        return array_map(fn (array $action) => $action[0]['name'], $snapshot['data']['mountedActions'][0]);
    }

    public function test_a_members_action_on_the_other_tenants_record_mounts_nothing(): void
    {
        $this->ownerOfTenantOne();
        $local = $this->addMember($this->tenant(), User::factory()->create());
        $other = $this->addMember($this->tenant('leakage-two'), User::factory()->create(['name' => 'Leak Probe']));
        $before = $this->tenancyRows();
        $snapshot = $this->snapshotOf('/members', ListMembers::class);

        foreach (['changeRole', 'endMembership', 'makeOwner'] as $action) {
            // The same update mounts the action on the tenant's own record, so the call is well formed.
            $own = $this->livewireCall($snapshot, 'mountAction', [$action, [], ['table' => true, 'recordKey' => $local->id]]);
            $this->assertSame([$action], $this->mountedActions($own));

            $forged = $this->livewireCall($snapshot, 'mountAction', [$action, [], ['table' => true, 'recordKey' => $other->id]]);
            $this->assertSame([], $this->mountedActions($forged));
            $forged->assertDontSee('Leak Probe')->assertDontSee($other->user->email);
        }

        $this->assertEquals($before, $this->tenancyRows());
    }

    public function test_an_audit_history_update_that_names_the_other_tenant_shows_nothing_of_it(): void
    {
        $this->ownerOfTenantOne();
        $second = $this->tenant('leakage-two');
        $local = User::factory()->create(['name' => 'Local Person']);
        $this->addMember($this->tenant(), $local);
        $probe = User::factory()->create(['name' => 'Leak Probe']);
        $this->addMember($second, $probe);
        Audit::record('ownership.named', $this->tenant()->id, $local, 'user', null, null, ['user_id' => $local->id]);
        $foreign = Audit::record('ownership.named', $second->id, $probe, 'user', null, null, ['user_id' => $probe->id]);
        $snapshot = $this->snapshotOf('/audit-history', AuditHistory::class);
        $shown = fn (array $updates): string => $this->livewireCall($snapshot, '', [], $updates)->assertOk()->json('components.0.effects.html');

        // The same update finds the organisation's own person, so the call is well formed.
        $sentence = 'as the owner';
        $this->assertStringContainsString($sentence, $shown(['tableFilters.person.value' => $local->id]));

        foreach ([
            ['tableFilters.person.value' => $probe->id],
            ['tableFilters.person.value' => $probe->id, 'tableFilters.organisation.value' => $second->id],
        ] as $updates) {
            $html = $shown($updates);
            $this->assertStringNotContainsString($sentence, $html);
            $this->assertStringNotContainsString('Leak Probe', $html);
            $this->assertStringNotContainsString($probe->email, $html);
        }
        foreach ([['tableFilters.organisation.value' => $second->id], ['tenant' => $second->id], ['paginators.page' => 2]] as $updates) {
            $response = $this->livewireCall($snapshot, '', [], $updates);
            $response->assertDontSee('Leak Probe')->assertDontSee("table.records.{$foreign->id}");
        }
    }

    public function test_a_roles_action_on_the_other_tenants_role_mounts_nothing(): void
    {
        $this->ownerOfTenantOne();
        $local = TenantRole::forceCreate(['tenant_id' => $this->tenant()->id, 'name' => 'Local custom']);
        $other = TenantRole::forceCreate(['tenant_id' => $this->tenant('leakage-two')->id, 'name' => 'Leak Probe']);
        $theirs = $this->startingRole($this->tenant('leakage-two'), 'agent');
        $before = $this->tenancyRows();
        $snapshot = $this->snapshotOf('/roles', ListRoles::class);

        // The same update mounts each action on the tenant's own role, so the call is well formed.
        $own = [
            'reset_role' => $this->startingRole($this->tenant(), 'agent'),
            'archive_role' => $local,
        ];
        foreach ($own as $action => $role) {
            $mounted = $this->livewireCall($snapshot, 'mountAction', [$action, [], ['table' => true, 'recordKey' => $role->id]]);
            $this->assertSame([$action], $this->mountedActions($mounted));
        }
        foreach (['reset_role', 'archive_role'] as $action) {
            foreach ([$other, $theirs] as $role) {
                $forged = $this->livewireCall($snapshot, 'mountAction', [$action, [], ['table' => true, 'recordKey' => $role->id]]);
                $this->assertSame([], $this->mountedActions($forged));
                $forged->assertDontSee('Leak Probe');
            }
        }

        $this->assertEquals($before, $this->tenancyRows());
    }

    public function test_a_file_of_the_other_tenant_is_not_found(): void
    {
        $this->ownerOfTenantOne();
        $second = $this->tenant('leakage-two');
        // Amended by CM-M3 (2027-01-02), 024 contracts/files.md R2: the inbox's own rule, in place of a policy of the tests.
        foreach ([$this->tenant(), $second] as $organisation) {
            app(FeatureService::class)->switchOrganisation($this->superAdmin(), $organisation, 'inbox', true);
        }
        $this->emptyAttachments();
        $own = $this->attachment($this->tenant(), 'our own file');
        $other = $this->attachment($second, 'leak probe');

        // The same address gives the tenant's own file, so the absence below means something.
        $this->assertSame('our own file', $this->get("/admin/injazedu/attachments/{$own}")->assertOk()->streamedContent());
        $this->get("/admin/injazedu/attachments/{$other}")->assertNotFound()->assertDontSee('leak probe');
        $this->get("/admin/leakage-two/attachments/{$other}")->assertNotFound()->assertDontSee('leak probe');
        $this->get("/admin/leakage-two/attachments/{$own}")->assertNotFound();
    }

    public function test_a_channels_act_that_names_the_other_tenants_row_finds_nothing(): void
    {
        $this->ownerOfTenantOne();
        $superAdmin = $this->superAdmin();
        $rows = function (Tenant $tenant, string $name) use ($superAdmin): array {
            $app = $this->app_($tenant, $superAdmin, "{$name} app");
            $token = app(ChannelService::class)->addToken($superAdmin, $tenant, $app->id, "{$name}-token");
            $account = $this->account($superAdmin, $tenant, $app, "{$name} account", $token->id);

            return [
                'rename_meta_app' => ['app' => $app->id], 'set_app_secret' => ['app' => $app->id], 'make_verify_token' => ['address' => $app->mainAddress->id],
                'edit_whatsapp_account' => ['account' => $account->id], 'choose_token' => ['connection' => $account->connections()->sole()->id],
                'edit_number' => ['number' => $this->number($superAdmin, $tenant, $account, "{$name} number")->id], 'set_access_token' => ['token' => $token->id],
                // CM-M2 (2026-12-30), T1571.
                'switch_receiving' => ['address' => $app->mainAddress->id, 'on' => true],
            ];
        };
        $own = $rows($this->tenant(), 'Own');
        $theirs = $rows($this->tenant('leakage-two'), 'Leak-Probe');
        $before = [$this->lastEvent(), DB::table('vault_secrets')->max('id')];
        $snapshot = $this->snapshotOf('/channels', Channels::class);
        $page = $this->get('/admin/injazedu/channels')->assertSee('Own number')->assertDontSee('Leak-Probe');

        foreach ($own as $action => $arguments) {
            // The same update opens the form on the organisation's own row, so the call is well formed.
            $this->assertSame([$action], $this->mountedActions($this->livewireCall($snapshot, 'mountAction', [$action, $arguments])));
            $forged = $this->livewireCall($snapshot, 'mountAction', [$action, $theirs[$action]]);
            if ($forged->status() === 200) { // Its form needs nothing of the row, so the button is pressed as well.
                $mounted = json_decode($forged->json('components.0.snapshot'), true, flags: JSON_THROW_ON_ERROR);
                $forged->assertDontSee('Leak-Probe');
                $forged = $this->livewireCall($mounted, 'callMountedAction', [], ['mountedActions.0.data.value' => 'forged-value']);
            }
            $this->assertSame(404, $forged->status(), $action);
            $forged->assertDontSee('Leak-Probe');
        }
        $this->assertSame($before, [$this->lastEvent(), DB::table('vault_secrets')->max('id')]);
        $page->assertOk();
    }

    /** CM-M2 T1571 (P5): the two pages, and each act on them with the other organisation's row or person. */
    public function test_the_pages_of_a_number_and_an_account_find_nothing_of_the_other_tenant(): void
    {
        $this->ownerOfTenantOne();
        $superAdmin = $this->superAdmin();
        $rows = function (Tenant $tenant, string $name) use ($superAdmin): array {
            $account = $this->connectedAccount($superAdmin, $tenant, $this->app_($tenant, $superAdmin, "{$name} app"), "{$name} account");
            $number = $this->number($superAdmin, $tenant, $account, "{$name} number");
            $this->metaLists($account, $number->external_id, ['registered' => false]);
            $this->writeRow('message_templates', [
                'tenant_id' => $tenant->id, 'whatsapp_account_id' => $account->id, 'meta_template_id' => $this->metaId(), 'name' => strtolower(strtr($name, '-', '_')).'_template',
                'language' => 'ar', 'category' => 'utility', 'content_hash' => hash('sha256', $name), 'status' => 'APPROVED',
            ]);

            return ['account' => $account, 'number' => $number, 'connection' => $account->connections()->sole(), 'free' => $this->metaLists($account)];
        };
        $own = $rows($this->tenant(), 'Own');
        $theirs = $rows($this->tenant('leakage-two'), 'Leak-Probe');
        MetaQuestion::whereNull('answered_at')->get()->each(fn (MetaQuestion $question) => $this->metaAnswered($question->id, 'ok', ago: 60));
        $before = [$this->lastEvent(), MetaQuestion::max('id')];

        $of = fn (array $rows): array => [
            "/channels/numbers/{$rows['number']->id}" => [ChannelNumberDetails::class, [
                'test_connection' => ['connection' => $rows['connection']->id], 'pause_number' => ['number' => $rows['number']->id],
                'switch_sending' => ['number' => $rows['number']->id, 'on' => true], 'register_number' => ['number' => $rows['number']->id],
            ]],
            "/channels/accounts/{$rows['account']->id}" => [WhatsappAccountDetails::class, [
                'read_templates' => ['connection' => $rows['connection']->id], 'subscribe_again' => ['connection' => $rows['connection']->id],
                'connect_account' => ['account' => $rows['account']->id, 'waba_id' => $rows['account']->waba_id],
                'add_number' => ['account' => $rows['account']->id, 'external_id' => $rows['free']],
            ]],
        ];
        [$ours, $foreign] = [$of($own), $of($theirs)];
        foreach (array_keys($foreign) as $path) {
            $this->get("/admin/injazedu{$path}")->assertNotFound()->assertDontSee('Leak-Probe');
            $this->get("/admin/leakage-two{$path}")->assertNotFound()->assertDontSee('Leak-Probe');
        }
        foreach (array_map(null, array_keys($ours), array_values($ours), array_values($foreign)) as [$path, [$page], [, $acts]]) {
            $this->get("/admin/injazedu{$path}")->assertOk()->assertSee('Own')->assertDontSee('Leak-Probe')->assertDontSee('leak_probe');
            $snapshot = $this->snapshotOf($path, $page);
            foreach ($acts as $action => $arguments) {
                $forged = $this->livewireCall($snapshot, 'mountAction', [$action, $arguments]);
                if ($forged->status() === 200) { // The question is asked before the row is looked for.
                    $forged->assertDontSee('Leak-Probe')->assertDontSee($theirs['number']->external_id);
                    $mounted = json_decode($forged->json('components.0.snapshot'), true, flags: JSON_THROW_ON_ERROR);
                    $forged = $this->livewireCall($mounted, 'callMountedAction', []);
                }
                $forged->assertDontSee('Leak-Probe');
                $this->assertContains($forged->status(), [200, 404], $action);
            }
        }
        $this->assertSame($before, [$this->lastEvent(), MetaQuestion::max('id')], 'Something was done.');
    }

    public function test_the_tenant_menu_lists_only_the_members_active_tenants(): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user);
        $this->addMember($this->tenant('leakage-suspended'), $user);
        $panel = Filament::getPanel('admin');
        $two = $this->tenant('leakage-two');

        $this->assertSame(['injazedu'], $user->getTenants($panel)->pluck('slug')->all());
        $this->actingAs($user)->get('/admin/injazedu')->assertOk()
            ->assertDontSee($two->name)
            ->assertDontSee($this->tenant('leakage-suspended')->name);

        // The menu does list a tenant once the user is its member, so the absence above means something.
        $this->addMember($two, $user);
        // Amended by PF-M3.1 (2026-12-21), T963: the organisation list is read once per request, so the next request starts here.
        $this->app->instance('request', \Illuminate\Http\Request::create('/'));
        $this->assertSame(['injazedu', 'leakage-two'], $user->getTenants($panel)->pluck('slug')->all());
        $this->get('/admin/injazedu')->assertOk()->assertSee($two->name);
    }
}
