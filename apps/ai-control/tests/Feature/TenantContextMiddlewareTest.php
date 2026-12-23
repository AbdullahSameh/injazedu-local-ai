<?php

namespace Tests\Feature;

use App\Filament\Pages\Home;
use App\Http\Middleware\AssertNoTenantDatabaseContext;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

use function Livewire\on;

/** Amended by PF-M3.1 (2026-12-20), FR-908, A3, C5, N6. Tenant context now belongs to admin. */
class TenantContextMiddlewareTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    private function context(): ?string
    {
        return DB::scalar('SELECT current_setting(?, true)', [AssertNoTenantDatabaseContext::SETTING]);
    }

    public function test_home_and_livewire_render_inside_the_context_and_leave_it_empty(): void
    {
        $user = User::factory()->create();
        $tenant = $this->tenant();
        $this->addMember($tenant, $user);
        $this->actingAs($user);
        $observed = [];
        on('render', function ($component) use (&$observed): void {
            if ($component instanceof Home) {
                $observed[] = $this->context();
            }
        });

        $snapshot = $this->homeSnapshot();
        $this->assertSame([(string) $tenant->id], $observed);
        $this->assertContains($this->context(), [null, '']);

        $this->postUpdate($snapshot)->assertOk();
        $this->assertSame([(string) $tenant->id, (string) $tenant->id], $observed);
        $this->assertContains($this->context(), [null, '']);

        $other = $this->tenant('leakage-two');
        $this->addMember($other, $user);
        $this->get('/admin/leakage-two')->assertOk();
        $this->assertSame((string) $other->id, end($observed));
        $this->assertContains($this->context(), [null, '']);
    }

    public function test_an_aborted_livewire_update_still_resets_the_context(): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user);
        $this->actingAs($user);
        $snapshot = $this->homeSnapshot();
        on('hydrate', function ($component): void {
            if ($component instanceof Home) {
                abort(403);
            }
        });

        $this->postUpdate($snapshot)->assertForbidden();
        $this->assertContains($this->context(), [null, '']);
    }

    public static function panelRequests(): array
    {
        // The reserved profile address exercises the entry guard now and the profile route from T957.
        return [
            ['/inbox'], ['/inbox/login'], ['/inbox/injazedu'], ['/admin/incidents/42'],
            ['/admin/injazedu'], ['/admin'], ['/admin/login'], ['/admin/my-sign-in-security'], ['livewire'],
        ];
    }

    #[DataProvider('panelRequests')]
    public function test_inherited_context_fails_closed_and_logs_only_the_id(string $path): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user);
        $this->actingAs($user);
        $snapshot = $path === 'livewire' ? $this->homeSnapshot() : null;
        $staleId = $this->tenant('leakage-two')->id;
        DB::select('SELECT set_config(?, ?, false)', [AssertNoTenantDatabaseContext::SETTING, (string) $staleId]);
        Log::spy();

        $response = $snapshot === null ? $this->get($path) : $this->postUpdate($snapshot);

        $response->assertStatus(500);
        Log::shouldHaveReceived('error')->once()->with('Inherited tenant database context', ['tenant_id' => $staleId]);
    }
}
