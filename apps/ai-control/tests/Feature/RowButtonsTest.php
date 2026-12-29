<?php

namespace Tests\Feature;

use App\Filament\Pages\Channels;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Models\Tenant;
use App\Models\User;
use App\Services\ChannelService;
use App\Services\FeatureService;
use App\Services\MetaAppService;
use App\Services\SecretService;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Features\SupportTesting\Testable;
use Livewire\Livewire;
use ReflectionMethod;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\SeedsChannelStatus;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M4b, review of 2026-12-28 (specs/022 research.md §8.4, N-1): every button of the three pages is pressed as a browser does
 * it, with what the drawn page holds in `wire:click` and nothing else. The other tests give the arguments themselves, so they
 * stayed green while no button of a row carried its row.
 */
class RowButtonsTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsChannels;
    use SeedsChannelStatus;
    use SignsIn;

    private Tenant $tenant;

    private User $owner;

    private User $platform;

    protected function setUp(): void
    {
        parent::setUp();
        $this->tenant = $this->tenant('leakage-two');
        $this->emptyChannelStatus();
        $this->platform = $this->superAdmin();
        app(FeatureService::class)->switchOrganisation($this->platform, $this->tenant, 'channels', true);
        $this->owner = $this->managerOf($this->tenant);
    }

    private function draw(User $who, string $page, array $with = []): Testable
    {
        $this->openPanel($who, $this->tenant);
        $this->nextRequest();

        return Livewire::test($page, $with);
    }

    /** @return list<array{0: string, 1: array<string, mixed>}> what the buttons of the drawn page call */
    private function buttons(Testable $page): array
    {
        preg_match_all('/wire:click="(mountAction\([^"]*)"/', $page->html(), $found);

        return array_map(function (string $call): array {
            $this->assertSame(1, preg_match("/^mountAction\\('(\\w+)'(?:, JSON\\.parse\\('(.*)'\\))?\\)$/s", html_entity_decode($call, ENT_QUOTES), $parts), $call);

            return [$parts[1], isset($parts[2]) ? json_decode(json_decode('"'.$parts[2].'"'), true, flags: JSON_THROW_ON_ERROR) : []];
        }, array_values(array_unique($found[1])));
    }

    private function press(Testable $page, string $name, array $row): Testable
    {
        $drawn = array_values(array_filter($this->buttons($page), fn (array $button): bool => $button[0] === $name && array_intersect_assoc($row, $button[1]) === $row));
        $this->assertCount(1, $drawn, $name);
        $this->nextRequest();

        return $page->call('mountAction', ...$drawn[0]);
    }

    public function test_every_button_opens_the_question_of_its_own_row(): void
    {
        [$channels, $secrets, $apps] = [app(ChannelService::class), app(SecretService::class), app(MetaAppService::class)];
        $own = $this->app_($this->tenant, $this->owner);
        $secrets->set($this->owner, $this->tenant, $own, 'another-value', leaked: false);
        $this->app_($this->tenant, $this->owner, 'Never connected');
        $second = $this->app_($this->tenant, $this->owner, 'Second');
        $token = $channels->addToken($this->owner, $this->tenant, $own->id, 'token-value');
        $main = $this->account($this->owner, $this->tenant, $own, 'Main', $token->id);
        $channels->connect($this->owner, $this->tenant, $main->id, $second->id);
        $channels->confirmAccount($this->platform, $main, $main->waba_id);
        $this->account($this->owner, $this->tenant, $own, 'Not confirmed');
        $suspended = $this->account($this->owner, $this->tenant, $own, 'Suspended');
        $channels->confirmAccount($this->platform, $suspended, $suspended->waba_id);
        $channels->suspendAccount($this->platform, $suspended);
        [, $paused, $left] = [$this->number($this->owner, $this->tenant, $main), $this->number($this->owner, $this->tenant, $main), $this->number($this->owner, $this->tenant, $main)];
        $channels->pause($this->owner, $this->tenant, $paused->id);
        $channels->disconnect($this->owner, $this->tenant, $left->id);
        $shared = $this->app_(null, $this->platform, 'Shared');
        $apps->give($this->platform, $shared, $this->tenant);
        $this->addressStatus($own->mainAddress->id, more: ['unowned_kept' => 3]);

        $pages = [[$this->owner, Channels::class, []], [$this->platform, Channels::class, []], [$this->platform, MetaApps::class, []],
            [$this->platform, MetaAppDetails::class, ['app' => (string) $shared->id]]];
        $pressed = $defined = [];
        foreach ($pages as [$who, $class, $with]) {
            $drawn = $this->draw($who, $class, $with);
            $defined = [...$defined, ...array_map(fn ($action): string => $action->getName(), (new ReflectionMethod($class, 'rowActions'))->invoke($drawn->instance()))];
            foreach ($this->buttons($drawn) as [$name, $arguments]) {
                $what = class_basename($class).' '.$name.' '.json_encode($arguments);
                $page = $this->draw($who, $class, $with);
                $this->nextRequest();
                $page->call('mountAction', $name, $arguments);
                $this->assertNotNull($page->instance(), $what.' ends in an error');
                $open = $page->instance()->mountedActions;
                $this->assertSame([[$name, $arguments]], array_map(fn (array $action): array => [$action['name'], $action['arguments']], $open), $what);
                $pressed[] = $name;
            }
        }
        $this->assertSame([], array_values(array_diff(array_unique($defined), $pressed)), 'Never drawn, so never pressed.');
    }

    public function test_the_button_acts_on_its_own_row(): void
    {
        $app = $this->app_($this->tenant, $this->owner);
        [$first, $second] = [$this->account($this->owner, $this->tenant, $app, 'First'), $this->account($this->owner, $this->tenant, $app, 'Second')];
        $third = $this->account($this->owner, $this->tenant, $app, 'Third');
        foreach ([MetaApps::class => $second, Channels::class => $third] as $class => $account) {
            $this->press($this->draw($this->platform, $class), 'confirm_account', ['account' => $account->id])
                ->assertSee($account->waba_id)->call('callMountedAction')->assertNotified('Saved');
            $this->assertSame([false, true], [$first->refresh()->isConfirmed(), $account->refresh()->isConfirmed()]);
        }
        $this->press($this->draw($this->platform, Channels::class), 'suspend_account', ['account' => $third->id])->call('callMountedAction')->assertNotified('Saved');
        $this->assertSame([false, true], [$second->refresh()->isSuspended(), $third->refresh()->isSuspended()]);
        [$one, $two] = [$this->number($this->owner, $this->tenant, $first), $this->number($this->owner, $this->tenant, $first)];
        $this->press($this->draw($this->owner, Channels::class), 'pause_number', ['number' => $two->id])->call('callMountedAction')->assertNotified('Saved');
        $this->assertSame(['active', 'paused'], [$one->refresh()->status, $two->refresh()->status]);
    }
}
