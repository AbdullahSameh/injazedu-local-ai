<?php

namespace Tests\Feature;

use App\Models\Capability;
use App\Support\Permission;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Tests\TestCase;

/** PF-M3.1 T925 (D-PF-69): the enum is the catalogue, and every action names the permission that shows its screen. */
class PermissionCatalogueTest extends TestCase
{
    use DatabaseTransactions;

    public function test_the_enum_equals_the_databases_keys_without_the_test_seed(): void
    {
        $database = Capability::where('registered_by', '!=', 'test-seed')->orderBy('sort_order')->pluck('key')->all();

        $this->assertSame($database, Permission::keys(), 'Permission and `capabilities` differ in keys or in order.');
        // Amended by PF-M3.2 (2026-12-24), FR-1023: `audit.view` is the 22nd.
        // Amended by DE-M1a (2026-12-25), FR-1126: labelling adds two.
        // Amended by PF-M4b (2026-12-28), FR-1437: `channels.manage` is the 25th.
        // Amended by CM-M3 (2027-01-01), FR-1650: the inbox adds six.
        $this->assertCount(31, Permission::cases());
    }

    public function test_every_action_names_the_permission_that_shows_its_screen(): void
    {
        $screens = [];
        foreach (Permission::cases() as $permission) {
            $screen = $permission->screenPermission();
            // A screen's own permission answers with itself, so asking twice changes nothing.
            $this->assertSame($screen, $screen->screenPermission(), $permission->value);
            $screens[$screen->value] = true;
        }

        // Every screen permission is a "view" one, or a management permission that is its own screen. Amended by DE-M1a
        // (2026-12-25), contract X: each of the two labelling permissions has its own screen as well.
        $this->assertSame(Permission::LabelsCreate, Permission::LabelsCreate->screenPermission());
        $this->assertSame(Permission::LabelRoundsManage, Permission::LabelRoundsManage->screenPermission());
        // Amended by CM-M3 (2027-01-01), contract C1: so has `inbox.manage`, for Labels and Quick replies.
        $this->assertSame(Permission::InboxManage, Permission::InboxManage->screenPermission());
        unset($screens['labels.create'], $screens['label_rounds.manage'], $screens['inbox.manage']);
        foreach (array_keys($screens) as $key) {
            $this->assertTrue(
                str_ends_with($key, '.view') || Permission::from($key)->isManagement(),
                "{$key} is not a screen permission.",
            );
        }
        $this->assertSame(Permission::IncidentsView, Permission::IncidentsResolve->screenPermission());
        $this->assertSame(Permission::TelegramGroupsView, Permission::GroupTeamsManage->screenPermission());
        $this->assertSame(Permission::AttentionView, Permission::AttentionManage->screenPermission());
        $this->assertSame(Permission::MembersManage, Permission::MembersManage->screenPermission());
        foreach ([Permission::InboxReply, Permission::InboxAssign, Permission::InboxAgreements, Permission::InboxMarkedDocuments] as $act) {
            $this->assertSame(Permission::InboxView, $act->screenPermission());
        }
    }

    // Amended by PF-M3.2 (2026-12-24), EC-3: `audit.view` makes them four. By PF-M4b (2026-12-28), A1: `channels.manage` makes them five.
    public function test_management_permissions_are_the_governance_ones(): void
    {
        $management = array_map(fn (Permission $p) => $p->value, array_filter(Permission::cases(), fn (Permission $p) => $p->isManagement()));
        $governance = Capability::where('is_governance', true)->pluck('key')->all();

        $this->assertEqualsCanonicalizing($governance, array_values($management));
    }
}
