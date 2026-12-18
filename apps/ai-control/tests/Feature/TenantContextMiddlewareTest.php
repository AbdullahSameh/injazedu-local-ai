<?php

namespace Tests\Feature;

use App\Filament\Inbox\Pages\Home;
use App\Http\Middleware\AssertNoTenantDatabaseContext;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

use function Livewire\on;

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
        $user = User::factory()->nonOperator()->create();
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
        $this->get('/inbox/leakage-two')->assertOk();
        $this->assertSame((string) $other->id, end($observed));
        $this->assertContains($this->context(), [null, '']);
    }

    public function test_an_aborted_livewire_update_still_resets_the_context(): void
    {
        $user = User::factory()->nonOperator()->create();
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
        return [['/inbox'], ['/inbox/login'], ['/inbox/injazedu'], ['/admin'], ['/admin/login'], ['livewire']];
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
