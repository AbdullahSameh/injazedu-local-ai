<?php

namespace Tests\Feature;

use App\Filament\Resources\Permissions\Pages\ListPermissions;
use App\Models\Capability;
use App\Support\Permission;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use LogicException;
use Livewire\Livewire;
use Tests\Support\SignsIn;
use Tests\TestCase;

/** PF-M3.1 T938 (FR-917, P7, D9): the catalogue, read-only, with both languages and the starting roles. */
class PermissionsScreenTest extends TestCase
{
    use DatabaseTransactions;
    use SignsIn;

    private function catalogue()
    {
        return Capability::where('registered_by', '!=', 'test-seed')->orderBy('sort_order')->get();
    }

    public function test_the_screen_lists_all_31_permissions_with_both_labels_in_either_language(): void
    {
        $this->signInAsSuperAdmin();
        $arabic = json_decode(file_get_contents(lang_path('ar.json')), true, flags: JSON_THROW_ON_ERROR);
        // Amended by PF-M3.2 (2026-12-24), FR-1023: `audit.view` is the 22nd.
        // Amended by DE-M1a (2026-12-25), FR-1126: labelling adds two.
        // Amended by PF-M4b (2026-12-28), FR-1437: `channels.manage` is the 25th.
        // Amended by CM-M3 (2027-01-01), FR-1650: the inbox adds six.
        $this->assertCount(31, $this->catalogue());

        foreach (['en', 'ar'] as $locale) {
            app()->setLocale($locale);
            $list = Livewire::test(ListPermissions::class)->assertCanSeeTableRecords($this->catalogue());
            foreach ($this->catalogue() as $capability) {
                $list->assertTableColumnStateSet('key', $capability->key, $capability)
                    ->assertTableColumnStateSet('label_en', $capability->label, $capability)
                    ->assertTableColumnStateSet('label_ar', $arabic[$capability->label], $capability);
            }
        }
    }

    public function test_each_row_shows_which_starting_roles_hold_it(): void
    {
        $this->signInAsSuperAdmin();
        $list = Livewire::test(ListPermissions::class);
        $row = fn (string $key) => Capability::findOrFail($key);

        foreach ($this->catalogue() as $capability) {
            $list->assertTableColumnStateSet('owner_granted', true, $capability);
        }
        $list->assertTableColumnStateSet('admin_granted', true, $row('members.manage'))
            ->assertTableColumnStateSet('telegram_moderator_granted', false, $row('members.manage'))
            ->assertTableColumnStateSet('telegram_moderator_granted', true, $row('attention.view'))
            ->assertTableColumnStateSet('telegram_moderator_granted', false, $row('alert_rules.manage'))
            ->assertTableColumnStateSet('agent_granted', false, $row('attention.view'))
            // DE-M1a FR-1126: only the Admin role starts with labelling, and an admin may hand it on.
            ->assertTableColumnStateSet('admin_granted', true, $row('labels.create'))
            ->assertTableColumnStateSet('telegram_moderator_granted', false, $row('labels.create'))
            ->assertTableColumnStateSet('agent_granted', false, $row('label_rounds.manage'))
            ->assertTableColumnStateSet('is_governance', false, $row('label_rounds.manage'))
            ->assertTableColumnStateSet('is_governance', true, $row('security.manage'))
            ->assertTableColumnStateSet('is_governance', false, $row('alerts.view'));
    }

    public function test_there_is_no_action_on_the_screen_and_a_row_cannot_be_changed(): void
    {
        $this->signInAsSuperAdmin();
        $first = $this->catalogue()->first();

        $list = Livewire::test(ListPermissions::class);
        $this->assertSame([], $list->instance()->getCachedHeaderActions());
        $table = $list->instance()->getTable();
        $this->assertSame([], $table->getFlatActions());
        $this->assertSame([], $table->getFlatBulkActions());
        $this->assertFalse(class_exists(\App\Filament\Resources\Permissions\Pages\CreatePermission::class));
        $this->assertFalse(class_exists(\App\Filament\Resources\Permissions\Pages\EditPermission::class));

        $this->expectException(LogicException::class);
        $first->forceFill(['label' => 'Renamed'])->save();
    }

    public function test_only_the_super_admin_opens_it_and_no_permission_can(): void
    {
        $this->signInWith(Permission::keys());
        Livewire::test(ListPermissions::class)->assertForbidden();
        $this->get('/admin/injazedu/permissions')->assertForbidden();

        $this->signInAsModerator();
        Livewire::test(ListPermissions::class)->assertForbidden();

        $this->signInAsSuperAdmin();
        $this->get('/admin/injazedu/permissions')->assertOk();
    }
}
